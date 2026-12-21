// Same dab layout and shader as the Rust worker. No network access or image inputs.
"use strict";
async function unpack(id) {
  const el = document.getElementById(id);
  const b64 = el.textContent.trim();
  el.remove();
  return inflate(b64);
}
async function inflate(b64){
  const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(b64) :
      Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(stream).arrayBuffer();
}

class Footprints {
  constructor(meta, buffer) {
    [this.w, this.h] = meta.size;
    this.cols = Math.ceil(this.w/16);
    this.words = new Uint32Array(buffer);
    this.f32 = new Float32Array(buffer);
    this.layers = [];
    this.strokes = [];
    const layers = new Map();
    let first = 0;
    for (const e of meta.events) {
      if (e.op === "stroke") {
        this.strokes.push({...e, first, end:first+e.count, number:this.strokes.length+1,
                           slot:layers.get(e.layer)});
        first += e.count;
      } else {
        if (e.op === "layer.create") {
          layers.set(e.layer,this.layers.length);
          this.layers.push([]);
        }
        // Updates at a boundary apply from the next stroke onward. Keep a
        // separate event order to distinguish immediate before/after states.
        const track = this.layers[layers.get(e.layer)];
        track.push({...track.at(-1), ...e, position:this.strokes.length});
      }
    }
    this.all = this.strokes.length;
    this.nLayers = this.layers.length;
    this.count = this.cols * Math.ceil(this.h/16);
    if (12*Math.max(1,first)!==this.words.length || this.count*this.nLayers>32000000)
      throw Error("画稿大小超过浏览器索引限制");
    this.owner = new Uint32Array(first);
    // A CSR table per tile and layer, including layers hidden in the final
    // image. This permits the user to go back to a visible rough sketch.
    const ends = new Uint32Array(this.count*this.nLayers+1);
    let hits=0;
    for (let pass=0;pass<2;pass++) {
      if (pass) {
        this.ids = new Uint32Array(hits);
        for(let j=1;j<ends.length;j++) ends[j]+=ends[j-1];
      }
      for(const s of this.strokes) {
        if (!pass) this.owner.fill(s.number,s.first,s.end);
        for(let i=s.first;i<s.end;i++){
          const a=i*12, x=this.f32[a], y=this.f32[a+1], r=this.f32[a+2]+1;
          const x0=Math.max(0,Math.floor((x-r)/16)), x1=Math.min(this.cols-1,Math.floor((x+r)/16));
          const y0=Math.max(0,Math.floor((y-r)/16)), y1=Math.min(Math.ceil(this.h/16)-1,Math.floor((y+r)/16));
          for(let row=y0;row<=y1;row++) {
            for(let col=x0;col<=x1;col++) {
              const bucket=(row*this.cols+col)*this.nLayers+s.slot;
              if(pass) this.ids[ends[bucket]++]=i;
              else {ends[bucket+1]++;hits++;}
            }
          }
        }
      }
      if(hits>64000000) throw Error("落点与图块交点过多");
    }
    this.ends = ends;
  }

  stack(cut, before) {
    const visible=[];
    this.layers.forEach((states,slot)=>{
      // At the end of stroke N, do not apply layer events occurring later.
      let layer;
      for (const e of states) {
        if(e.position>cut || (!before && e.position===cut)) break;
        layer=e;
      }
      if(layer && layer.visible!==false)visible.push({slot,opacity:layer.opacity??1,clip:!!layer.clip_to_below});
    });
    return visible;
  }

  tileCount(t){
    const start=t*this.nLayers;
    return this.ends[start+this.nLayers-1]-(this.ends[start-1]||0);
  }

  batch(tiles,cut=Infinity,before=false,omit=0,hide=null){
    const stack=this.stack(cut,before).filter(l=>!hide?.has(l.slot));
    const layers=new Float32Array(stack.flatMap(l=>[l.opacity,+l.clip]));
    const stride=stack.length+3;
    const table=new Uint32Array(tiles.length*stride);
    const stop=cut===Infinity ? this.owner.length : (cut===0 ? 0 : this.strokes[cut-1].end);
    let capacity=1;
    for(const t of tiles)capacity+=this.tileCount(t);
    const ids=new Uint32Array(capacity);
    let dst=1;
    tiles.forEach((t,i)=>{
      let offset=i*stride;
      table[offset++]=(t%this.cols)*16;
      table[offset++]=Math.floor(t/this.cols)*16;
      table[offset++]=dst;
      for(const l of stack){
        const b=t*this.nLayers+l.slot, end=this.ends[b];
        for(let k=this.ends[b-1]||0;k<end;k++){
          const id=this.ids[k];
          if(id>=stop) break;
          if(this.owner[id]!==omit)ids[dst++]=id;
        }
        table[offset++]=dst;
      }
    });
    return {ids:ids.subarray(0,dst),table,layers,stride};
  }
}

class WebPaint {
  constructor(scene,device,pipelines) {
    this.scene=scene;
    this.device=device;
    this.pipelines=pipelines;
    this.dabs=this.upload(scene.words);
  }
  static async open(scene, device) {
    const shader=device.createShaderModule({code:document.getElementById("wgsl").textContent});
    const pipelines={};
    for(const entryPoint of ["trace","paint"]){
      pipelines[entryPoint]=await device.createComputePipelineAsync({
        layout:"auto", compute:{module:shader,entryPoint}
      });
    }
    return new WebPaint(scene,device,pipelines);
  }
  upload(data) {
    if(data.byteLength>this.device.limits.maxStorageBufferBindingSize)throw Error("显存缓冲区超过限制");
    const b=this.device.createBuffer({size:data.byteLength,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_DST});
    this.device.queue.writeBuffer(b,0,data);
    return b;
  }
  // Write only the selected brush spans and restore before returning. This
  // keeps evidence tied to the original, even when trying a different color.
  recolor(stroke,hex) {
    const a=stroke.first*12, b=stroke.end*12;
    if(a===b)return;
    let words=this.scene.words.subarray(a,b);
    if(hex){
      const rgb=[1,3,5].map(i=>Math.floor(parseInt(hex.slice(i,i+2),16)*32768/255));
      words=words.slice();
      for(let i=4;i<words.length;i+=12)words.set(rgb,i);
    }
    this.device.queue.writeBuffer(this.dabs,a*4,words);
  }
  async run(batch,queries,colors) {
    const {ids,layers,stride}=batch;
    const n=queries ? queries.length/5 : batch.table.length/stride*256;
    if(!layers.length)return new Uint8Array(n*4);
    const device=this.device,usage=GPUBufferUsage;
    const pipeline=this.pipelines[queries?"trace":"paint"];
    let table=batch.table;
    if(queries){
      table=new Uint32Array(batch.table.length+queries.length);
      table.set(batch.table);table.set(queries,batch.table.length);
    }
    const temps=[];
    try {
      const inputs=[ids,table,layers].map(arr=>{const b=this.upload(arr);temps.push(b);return b});
      const size=n*4;
      const out=device.createBuffer({size,usage:usage.STORAGE|usage.COPY_SRC});temps.push(out);
      const read=device.createBuffer({size,usage:usage.COPY_DST|usage.MAP_READ});temps.push(read);
      const bind=device.createBindGroup({layout:pipeline.getBindGroupLayout(0),
        entries:[this.dabs,...inputs,out].map((buffer,binding)=>({binding,resource:{buffer}}))});
      const cmd=device.createCommandEncoder(), pass=cmd.beginComputePass();
      pass.setPipeline(pipeline);pass.setBindGroup(0,bind);
      pass.dispatchWorkgroups(queries?Math.ceil(n/64):n/256);pass.end();
      cmd.copyBufferToBuffer(out,0,read,0,size);
      try {
        if(colors) for(const [stroke,color] of colors)this.recolor(stroke,color);
        device.queue.submit([cmd.finish()]);
      } finally {
        if(colors) for(const [stroke] of colors)this.recolor(stroke,null);
      }
      await read.mapAsync(GPUMapMode.READ);
      return new Uint8Array(read.getMappedRange().slice(0));
    } finally {for(const b of temps)b.destroy()}
  }

  async contributors(x,y){
    return (await this.sampleBatch([[x,y]]))[0];
  }

  // Reuse tile indexing and a single readback for adjacent sample sites.
  async sampleBatch(points){
    const s=this.scene, observations=[];
    for(let start=0;start<points.length;){
      const tiles=[], slots=new Map(), group=[];
      let cost=0;
      while(start<points.length && group.length<512){
        const [x,y]=points[start], t=Math.floor(y/16)*s.cols+Math.floor(x/16);
        const next=s.tileCount(t)+s.nLayers+4;
        if(group.length&&cost+next>250000)break;
        cost+=next;
        if(!slots.has(t)){slots.set(t,tiles.length);tiles.push(t)}
        group.push([x,y,slots.get(t)]);
        start++;
      }
      const batch=s.batch(tiles);
      const spans=tiles.map((_,i)=>{
        const left=i*batch.stride+2,end=batch.table[(i+1)*batch.stride-1];
        const strokes=[];
        let last=0;
        for(let k=batch.table[left];k<end;k++){
          const n=s.owner[batch.ids[k]];
          if(n!==last){strokes.push(s.strokes[n-1]);last=n}
        }
        return strokes;
      });
      const count=group.reduce((sum,[,,slot])=>sum+1+spans[slot].length,0);
      const probes=new Uint32Array(5*count);
      let p=0;
      for(const [x,y,slot] of group){
        const off=slot*batch.stride;
        probes.set([x,y,off,0,0],p);p+=5;
        for(const e of spans[slot]){
          probes.set([x,y,off,e.first,e.end],p);p+=5;
        }
      }
      const result=await this.run(batch,probes);
      p=0;
      for(const [x,y,slot] of group){
        const rgba=Array.from(result.subarray(p,p+4)), effects=[];
        p+=4;
        for(const e of spans[slot]){
          const delta=rgba.map((v,k)=>v-result[p+k]);
          p+=4;
          const peak=Math.max(...delta.map(Math.abs));
          if(peak)effects.push({e,delta,peak});
        }
        effects.sort((a,b)=>b.peak-a.peak||b.e.number-a.e.number);
        observations.push({x,y,rgba,effects,tested:spans[slot].length});
      }
    }
    return observations;
  }

  async frame(rect,{cut=Infinity,before=false,omit=0,colors,hide}={}) {
    const {x,y,w,h}=rect, s=this.scene;
    const tiles=[];
    for(let j=Math.floor(y/16);j<Math.ceil((y+h)/16);j++){
      for(let i=Math.floor(x/16);i<Math.ceil((x+w)/16);i++)tiles.push(j*s.cols+i);
    }
    const pixels=new Uint8ClampedArray(w*h*4);
    for(let k=0;k<tiles.length;){
      let end=k,cost=0;
      while(end<tiles.length&&end-k<4096){
        const next=s.tileCount(tiles[end])+s.nLayers+3;
        if(end>k&&cost+next>16000000)break;
        cost+=next;end++;
      }
      const group=tiles.slice(k,end);k=end;
      const data=await this.run(s.batch(group,cut,before,omit,hide),null,colors);
      group.forEach((t,i)=>{
        const left=(t%s.cols)*16-x,top=Math.floor(t/s.cols)*16-y;
        const lo=Math.max(0,-left),hi=Math.min(16,w-left);
        for(let j=Math.max(0,-top);j<Math.min(16,h-top);j++){
          const a=i*1024+j*64;
          pixels.set(data.subarray(a+lo*4,a+hi*4),((top+j)*w+left+lo)*4);
        }
      });
    }
    return new ImageData(pixels,w,h);
  }
}

const luminance=([r,g,b])=>.299*r+.587*g+.114*b;

function reflect(x,n){
    if(n===1)return 0;
    const period=2*n-2,i=((x%period)+period)%period;
    return Math.min(i,period-i);
}

// Sum signed luma differences across the entire prefilter footprint.
// A removal can switch the limiting shoulder. Evaluate the two sides only
// after subtracting that stroke's contribution at all supporting pixels.
async function traceRelief(gpu,c,site){
  const axes=site?.axis?[site.axis]:[[2,0],[0,2],[2,1],[2,-1],[1,2],[1,-2],[1,1],[1,-1],[1,0],[0,1]];
  const kernel=site?.kernel||[1], pad=kernel.length>>1, {w,h}=gpu.scene;
  const locations=new Map(), support=new Map(), plans=[];
  const key=(x,y)=>x+y*w;
  function neighborhood(x,y){
    const k=key(x,y);
    if(!support.has(k)){
      const samples=[];
      kernel.forEach((a,i)=>kernel.forEach((b,j)=>{
        const u=reflect(x+j-pad,w), v=reflect(y+i-pad,h);
        locations.set(key(u,v),[u,v]);
        samples.push([key(u,v),a*b]);
      }));
      support.set(k,samples);
    }
    return k;
  }
  const center=neighborhood(c.x,c.y);
  for(const [dx,dy] of axes){
    if(Math.abs(dx)>Math.min(c.x,w-1-c.x)||Math.abs(dy)>Math.min(c.y,h-1-c.y))continue;
    plans.push({axis:[dx,dy],sample:[center,neighborhood(c.x-dx,c.y-dy),neighborhood(c.x+dx,c.y+dy)]});
  }
  if(!plans.length)return null;
  locations.delete(center);
  const observations=new Map([[center,c]]);
  for(const row of await gpu.sampleBatch([...locations.values()]))observations.set(key(row.x,row.y),row);
  const profiles=new Map();
  for(const [k,weights] of support){
    const values=new Map();
    let total=0;
    for(const [index,weight] of weights){
      const row=observations.get(index);
      total+=weight*luminance(row.rgba);
      for(const hit of row.effects){
        const n=hit.e.number;
        values.set(n,(values.get(n)||0)+weight*luminance(hit.delta));
      }
    }
    profiles.set(k,{total,values,raw:observations.get(k)});
  }
  let best=null;
  for(const {axis,sample} of plans){
    const ps=sample.map(k=>profiles.get(k));
    const signs=site?.axis?[site.polarity==="shadow"?-1:1]:[1,-1];
    for(const sign of signs){
      const relief=([m,a,b])=>Math.min(sign*(m-a),sign*(m-b));
      const value=relief(ps.map(p=>p.total));
      if(best&&best.relief>=value)continue;
      const direct=ps.map(p=>new Map(p.raw.effects.map(hit=>[hit.e.number,hit])));
      const raw=ps.map(p=>luminance(p.raw.rgba)), rawRelief=relief(raw);
      const numbers=new Set(ps.flatMap(p=>[...p.values.keys()]));
      const effects=[...numbers].map(n=>{
        const hit=direct[0].get(n);
        return {e:gpu.scene.strokes[n-1],delta:hit?.delta||[0,0,0,0],peak:hit?.peak||0,
          contrast:value-relief(ps.map(p=>p.total-(p.values.get(n)||0))),
          rawContrast:rawRelief-relief(raw.map((l,i)=>l-luminance(direct[i].get(n)?.delta||[0,0,0])))};
      });
      const rank=h=>Math.round(Math.abs(h.contrast)*10000);
      const peak=h=>Math.max(...h.delta.slice(0,3).map(Math.abs));
      effects.sort((a,b)=>rank(b)-rank(a)||peak(b)-peak(a)||b.peak-a.peak||b.e.number-a.e.number);
      best={x:c.x,y:c.y,rgba:c.rgba,axis,sign,relief:value,rawRelief,radius:site?.radius||null,
        sampleCount:observations.size,effects};
    }
  }
  return best;
}

// Measure final, visible influence. The conservative brush bounds restrict
// work, but the pixels we report come from an actual single-stroke omission.
async function footprint(edition,n){
  if(edition.lastEffect?.n===n)return edition.lastEffect;
  const {scene:s,gpu}=edition, stroke=s.strokes[n-1];
  let x=s.w,y=s.h,r=0,b=0;
  for(let k=stroke.first*12;k<stroke.end*12;k+=12){
    const cx=s.f32[k], cy=s.f32[k+1], radius=s.f32[k+2]+2;
    x=Math.min(x,Math.floor(cx-radius));y=Math.min(y,Math.floor(cy-radius));
    r=Math.max(r,Math.ceil(cx+radius));b=Math.max(b,Math.ceil(cy+radius));
  }
  x=Math.max(0,x);y=Math.max(0,y);
  const w=Math.min(s.w,r)-x,h=Math.min(s.h,b)-y;
  const result={n,count:0,peak:0};
  if(w<=0||h<=0)return result;
  const omit=await gpu.frame({x,y,w,h},{omit:n});
  const change=new Uint8Array(w*h);
  let sx=0,sy=0,weight=0;
  for(let j=0;j<h;j++){
    for(let i=0;i<w;i++){
      let v=0;
      const u=(i+j*w)*4, p=(x+i+(y+j)*s.w)*4;
      for(let c=0;c<4;c++)v=Math.max(v,Math.abs(edition.final.data[p+c]-omit.data[u+c]));
      if(!v)continue;
      change[j*w+i]=v;
      result.count++;
      result.peak=Math.max(v,result.peak);
      sx+=v*(x+i+.5);sy+=v*(y+j+.5);weight+=v;
    }
  }
  if(weight)Object.assign(result,{x,y,w,h,change,cx:sx/weight,cy:sy/weight});
  return edition.lastEffect=result;
}

// Small, independent render of the selected profile. Reuse fixed sample
// coordinates and polarity so a color trial cannot choose an easier axis.
async function trialRelief(gpu,hits,site,colors){
  const {x,y,axis:[dx,dy],sign}=hits, {w,h}=gpu.scene;
  const kernel=site?.kernel||[1], pad=kernel.length>>1;
  const rx=Math.abs(dx)+pad,ry=Math.abs(dy)+pad;
  const x0=Math.max(0,x-rx),y0=Math.max(0,y-ry);
  const area={x:x0,y:y0,w:Math.min(w,x+rx+1)-x0,h:Math.min(h,y+ry+1)-y0};
  const {data}=await gpu.frame(area,{colors});
  const sample=(u,v)=>{
    let total=0;
    kernel.forEach((a,i)=>kernel.forEach((b,j)=>{
      const px=reflect(u+j-pad,w)-x0,py=reflect(v+i-pad,h)-y0;
      const off=4*(px+area.w*py);
      total+=a*b*luminance(data.subarray(off,off+3));
    }));
    return total;
  };
  const center=sample(x,y);
  return Math.min(sign*(center-sample(x-dx,y-dy)),sign*(center-sample(x+dx,y+dy)));
}
