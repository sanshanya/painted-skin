"use strict";
const $=id=>document.getElementById(id);
const say=(id,s)=>{$(id).textContent=s};
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const fmt=n=>n.toLocaleString("en-US");
const pressed=(el,b)=>el.setAttribute("aria-pressed",String(!!b));
const tabs=[...document.querySelectorAll("[data-tab]")];
const model={meta:null,base:null,active:null,version:0,open:null,point:null,group:new Map(),
             cut:Infinity,follow:false,pick:0,omit:0,hold:false,ready:false,failed:false};
let ticket=0, busy=false;

async function fingerprint(bytes){
  const digest=await crypto.subtle.digest("SHA-256",bytes);
  return Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,"0")).join("");
}
function download(name,blob){
  const a=document.createElement("a");
  a.download=name;a.href=URL.createObjectURL(blob);
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
}

// Each candidate starts with the very same baseline. Index changes by
// stroke, not byte offset: moving a curve can change its number of dabs.
async function branch(base,meta,view,enabled){
  const patches=new Map(view.plan.map(p=>[p.id,p.values]));
  const changes=new Map(view.changes.map(([i,...values])=>[i,values]));
  const extra=new Uint32Array(await inflate(view.extra));
  const plan=[], events=[];
  const src=base.scene;
  let bytes=0, n=0;
  for(const e of meta.events){
    if(e.op!=="stroke"){events.push(e);continue}
    const mod=enabled.has(e.layer), change=changes.get(n++), values=mod&&patches.get(e.id);
    const count=mod&&change?.length===1?change[0]:e.count;
    if(values)plan.push({op:"patch",id:e.id,values});
    events.push({...e,...values,count});
    bytes+=count*48;
  }
  if(bytes>128*1024*1024)throw Error("组合落点超过 128 MiB");
  const dest=new Uint32Array(Math.max(12,bytes/4));
  let offset=0, read=0;
  src.strokes.forEach((s,i)=>{
    const change=changes.get(i), active=enabled.has(s.layer);
    let words=src.words.subarray(s.first*12,s.end*12);
    if(change?.length===1){
      const len=change[0]*12;
      if(active)words=extra.subarray(read,read+len);
      read+=len;
    }
    dest.set(words,offset);
    if(active&&change?.length===3){
      for(let j=offset+4;j<offset+words.length;j+=12)dest.set(change,j);
    }
    offset+=words.length;
  });
  if(read!==extra.length||offset*4!==bytes)throw Error("落点缺失");
  const whole=enabled.size===src.nLayers;
  if(whole&&await fingerprint(dest)!==view.sha256)throw Error("笔尖落点与原生记录不一致");
  const scene=new Footprints({size:meta.size,events},dest.buffer);
  return {scene,plan,whole,gpu:new WebPaint(scene,base.gpu.device,base.gpu.pipelines)};
}

function resize(){
  const {clientWidth:w,clientHeight:h}=$("stage");
  const [W,H]=model.meta.size;
  const scale=Math.min(w/W,h/H);
  Object.assign($("surface").style,{width:Math.round(W*scale)+"px",height:Math.round(H*scale)+"px"});
}
function status(){
  const {version:v,meta,cut,hold,omit,active:a,open}=model;
  const view=meta.views[v];
  const light=meta.reflection?lightView(meta.reflection):view;
  say("label",view.label);
  say("visibility",Number.isFinite(light.visible)?"日面可见 "+Math.round(light.visible*100)+"%":
      (v+1)+" / "+meta.views.length);
  say("description",a.whole?(view.note||""):"部分联动 · 其余笔画取自底稿");
  say("health","WebGPU　·　"+(a.plan.length?fmt(a.plan.length)+" 笔有改动":"底稿"));
  $("plan").disabled=!a.plan.length;
  $("compare").disabled=!a.plan.length&&!hold&&cut===Infinity&&!omit;
  $("png").disabled=false;
  updateAim();
  $("back").disabled=v===0;$("forward").disabled=v===meta.views.length-1;
  for(const b of $("names").children)pressed(b,+b.dataset.n===v);
  const label=hold?"底稿对照":aim.revealing?"已隐藏上方图层":omit?"已试撤第 "+omit+" 笔":
    cut!==Infinity?"第 "+fmt(cut)+" 笔":!a.whole?"部分联动":"";
  $("notice").hidden=!label;say("notice",label);
  say("linked",v===0?"当前是底稿。拖动滑杆，查看联动效果。":
      "采用 "+fmt(a.plan.length)+" 笔修改，保留 "+fmt(a.scene.all-a.plan.length)+" 笔。");
  if(open==="timeline"){
    const count=Math.min(a.scene.all,cut);
    $("progress").value=count;
    say("stroke",fmt(count)+" / "+fmt(a.scene.all));
    const s=a.scene.strokes[count-1];
    say("action",s?((s.stage||s.layer)+"　"+(s.intent||s.id)):"空白画布");
    for(const el of $("layers").children)pressed(el,s?.layer===el.dataset.layer);
  }
}
function swatch(c){
  const i=document.createElement("i");
  i.className="swatch";i.style.backgroundColor=c;return i;
}
function sample(id,rgba){
  const hex="#"+rgba.slice(0,3).map(v=>v.toString(16).padStart(2,"0")).join("").toUpperCase();
  $(id).replaceChildren(swatch(hex),document.createTextNode(hex));
  $(id).title="RGBA "+rgba.join(", ");
}
function selectHit(n){
  const {active:a,base}=model;
  model.pick=n;
  pressed($("follow"),model.follow);
  say("follow",model.follow?"结束追踪":"追踪这笔");
  $("motion").hidden=$("trail").hidden=true;
  $("detail").hidden=!n;
  if(!n)return;
  for(const b of $("hits").children)pressed(b,+b.dataset.n===n);
  const s=a.scene.strokes[n-1], old=base.scene.strokes[n-1];
  const v=a.plan.find(p=>p.id===s.id)?.values;
  const note=[];
  if(v?.control_points){
    const [x,y]=s.control_points[0], [ox,oy]=old.control_points[0];
    const dx=+(x-ox).toFixed(1),dy=+(y-oy).toFixed(1);
    note.push(dx||dy?"起点位移 ("+dx+", "+dy+") px":"调整轨迹或压感");
  }
  if(v?.color)note.push(old.color+" → "+v.color);
  if(v?.opacity!==undefined)note.push("不透明度 "+old.opacity+" → "+s.opacity);
  if(v?.diameter_px)note.push("笔径 "+old.diameter_px+" → "+s.diameter_px+" px");
  say("edits",note.join(" · ")||(v?"笔刷参数有改动":"沿用底稿的笔画参数"));
  say("intent",s.intent||"");
  say("brush",s.stage||s.layer);say("id",s.id);
  say("omit",model.omit?"恢复这一笔":"试撤这一笔");
  pressed($("omit"),model.omit);
}
async function trace(serial){
  const {point:[x,y],active:a,base}=model;
  const old=await base.gpu.contributors(x,y);
  const now=a===base?old:await a.gpu.contributors(x,y);
  if(serial!==ticket)return;
  const ids=new Map();
  for(const [src,key] of [[old,"old"],[now,"now"]]){
    for(const {e,peak} of src.effects){
      if(!ids.has(e.number))ids.set(e.number,{n:e.number,old:0,now:0});
      ids.get(e.number)[key]=peak;
    }
  }
  say("position",x+" , "+y);sample("was",old.rgba);sample("now",now.rgba);
  Object.assign($("pin").style,{left:(x+.5)*100/a.scene.w+"%",top:(y+.5)*100/a.scene.h+"%"});
  if(model.follow&&model.pick&&!ids.has(model.pick)){
    ids.set(model.pick,{n:model.pick,old:0,now:0});
  }
  const hits=$("hits");hits.replaceChildren();
  const ordered=[...ids.values()].sort((u,v)=>Math.max(v.old,v.now)-Math.max(u.old,u.now)||v.n-u.n);
  for(const hit of ordered){
    const s=a.scene.strokes[hit.n-1];
    const b=document.createElement("button"), label=document.createElement("span"), value=document.createElement("code");
    b.dataset.n=hit.n;
    const name=a.scene.layers[s.slot][0].name||s.layer;
    label.append(swatch(s.color||"transparent"),"#"+hit.n+" "+name);
    value.textContent=hit.old+" → "+hit.now;
    b.title=s.id;
    b.append(label,value);
    b.onclick=()=>{
      if(model.omit||model.follow){model.omit=0;model.pick=hit.n;refresh()}
      else selectHit(hit.n);
    };
    hits.append(b);
  }
  if(!ordered.length)say("hits","此处没有单笔撤回能改变颜色。");
  selectHit(ids.has(model.pick)?model.pick:(ordered[0]?.n||0));
  if(model.follow&&model.pick)await follow(serial);
}


async function follow(serial){
  const {active:a,base,pick:n}=model;
  const old=await footprint(base,n);
  const cur=a===base?old:await footprint(a,n);
  if(serial!==ticket)return;
  const c=$("trail"), ctx=c.getContext("2d"), scale=c.width/Math.max(1,$("picture").clientWidth);
  const pad=ctx.createImageData(c.width,c.height);
  const first=[111,239,255], last=[255,213,94];
  function area(f,color){
    if(!f.count)return;
    for(let y=0;y<f.h;y++){
      for(let x=0;x<f.w;x++){
        const v=f.change[y*f.w+x];
        if(!v)continue;
        const k=4*(f.x+x+(f.y+y)*c.width);
        pad.data[k]=color[0];pad.data[k+1]=color[1];pad.data[k+2]=color[2];
        pad.data[k+3]=Math.min(228,95+v*3);
      }
    }
  }
  function ring(f,r,color){
    if(!f.count)return;
    ctx.beginPath();ctx.arc(f.cx,f.cy,r*scale,0,2*Math.PI);
    ctx.strokeStyle="#0B1424";ctx.lineWidth=4*scale;ctx.stroke();
    ctx.strokeStyle="rgb("+color.join(",")+")";ctx.lineWidth=2.2*scale;ctx.stroke();
  }
  if(cur.count+old.count<c.width*c.height*.25){
    area(old,first);area(cur,last);
  }
  ctx.putImageData(pad,0,0);
  if(cur.count&&old.count&&Math.hypot(cur.cx-old.cx,cur.cy-old.cy)>24*scale){
    ctx.save();ctx.setLineDash([6*scale,6*scale]);
    ctx.beginPath();ctx.moveTo(old.cx,old.cy);ctx.lineTo(cur.cx,cur.cy);
    ctx.strokeStyle="#091624aa";ctx.lineWidth=3*scale;ctx.stroke();
    ctx.strokeStyle="#fffbe4";ctx.lineWidth=1.2*scale;ctx.stroke();ctx.restore();
  }
  ring(old,10,first);ring(cur,7,last);
  c.hidden=false;$("pin").hidden=true;
  let detail="可见像素 "+fmt(old.count)+" → "+fmt(cur.count)+"，最大变化 "+old.peak+" → "+cur.peak+" 级。";
  if(old.count&&cur.count){
    const dx=cur.cx-old.cx,dy=cur.cy-old.cy;
    detail+="影响重心位移 ("+(+dx.toFixed(1))+", "+(+dy.toFixed(1))+") px。";
  }
  say("motion","青圈指底稿，金圈指当前。"+detail);
  $("motion").hidden=false;
}


// Paired replays isolate the light layer. Measuring before and after the
// foreground separates a misplaced reflection from a physically hidden one.
async function measureReflection(edition,config){
  if(edition.measurement)return edition.measurement;
  const {scene:s,gpu}=edition, {layer,from_y:y}=config;
  const slot=s.layers.findIndex(track=>track[0].layer===layer);
  const cut=s.layers[slot+1]?.[0].position??Infinity;
  const rect={x:0,y,w:s.w,h:s.h-y};
  const omit=new Set([slot]);
  const before=await gpu.frame(rect,{cut});
  const beforeOmitted=await gpu.frame(rect,{cut,hide:omit});
  const afterOmitted=await gpu.frame(rect,{hide:omit});
  function profile(a,b,offset=0){
    const weights=new Float64Array(s.w);
    for(let p=0;p<b.length;p+=4){
      const q=offset+p;
      const delta=.299*(a[q]-b[p])+.587*(a[q+1]-b[p+1])+.114*(a[q+2]-b[p+2]);
      if(delta>0)weights[(p/4)%s.w]+=delta;
    }
    const gain=weights.reduce((a,b)=>a+b,0);
    const x=gain?weights.reduce((n,v,i)=>n+(i+.5)*v,0)/gain:null;
    return {x,weights,gain};
  }
  const measurement={exposed:profile(before.data,beforeOmitted.data),
                     final:profile(edition.final.data,afterOmitted.data,y*s.w*4)};
  edition.measurement=measurement;
  return measurement;
}

function lightView(config){
  const {meta,group,version}=model;
  const slot=meta.groups.findIndex(([,list])=>list.includes(config.light_layer));
  return meta.views[group.get(slot)?version:0];
}
async function showMeasure(serial){
  const {meta,base,active}=model;
  const config=meta.reflection;
  if(!config)return;
  const ref=await measureReflection(base,config);
  const result=await measureReflection(active,config);
  if(serial!==ticket)return;
  const x=lightView(config).sun[0];
  const fmt=v=>v===null?"—":v.toFixed(1);
  say("lightX",fmt(x));
  say("bareX",fmt(result.exposed.x));
  say("finalX",fmt(result.final.x));
  say("relative",ref.final.gain?(100*result.final.gain/ref.final.gain).toFixed(1)+"%":"—");
  const c=$("profile"),g=c.getContext("2d");
  g.clearRect(0,0,c.width,c.height);
  const spread=arr=>arr.reduce((max,v)=>Math.max(max,v),0);
  const max=Math.max(1,spread(ref.exposed.weights),spread(result.exposed.weights),spread(result.final.weights));
  for(const [p,color] of [[result.exposed,"#72d8e4"],[result.final,"#ffcb65"]]){
    g.beginPath();
    for(let i=0;i<p.weights.length;i++){
      const u=(i+.5)*c.width/active.scene.w, delta=p.weights[i]/max;
      g.lineTo(u,c.height-3-delta*(c.height-10));
    }
    g.strokeStyle=color;g.lineWidth=2;g.stroke();
    g.lineTo(c.width,c.height);g.lineTo(0,c.height);g.closePath();
    g.fillStyle=color+"35";g.fill();
  }
  g.fillStyle="#fffce4";g.fillRect(c.width*x/active.scene.w-1,0,2,c.height);
  $("measure").hidden=false;
}

async function draw(serial){
  const {meta,base,version,cut,hold,omit,open}=model, view=meta.views[version];
  const layers=new Set();
  model.group.forEach((checked,i)=>{
    if(checked)for(const l of meta.groups[i][1])layers.add(l);
  });
  const key=version+"/"+[...layers].join("/");
  if(model.key!==key){
    const a=version===0?base:await branch(base,meta,view,layers);
    if(model.active&&model.active!==base)model.active.gpu.dabs.destroy();
    model.key=key;model.active=a;
  }
  if(serial!==ticket)return;
  const a=hold?base:model.active;
  const hide=!hold&&aim.revealing?upperLayers(a.scene,$("sourceLayer").value):null;
  const all=hold||(cut===Infinity&&!omit&&!hide);
  const rect={x:0,y:0,w:a.scene.w,h:a.scene.h};
  let frame=all&&a.final;
  if(!frame){
    frame=await a.gpu.frame(rect,all?{}:{cut,omit,hide});
    if(all)a.final=frame;
  }
  if(serial!==ticket)return;
  $("picture").getContext("2d").putImageData(frame,0,0);
  $("poster").hidden=true;$("picture").hidden=false;
  $("trail").hidden=true;
  $("pin").hidden=open!=="trace"||hold;
  if(open==="trace"&&!hold)await trace(serial);
  if(open==="links"&&!hold)await showMeasure(serial);
  if(serial===ticket)status();
}

function fail(err){
  cancelAim();
  model.failed=true;model.ready=false;
  say("health","静态底稿");
  console.warn(err);
  $("error").hidden=false;
  say("error","当前仅显示 CPU 底稿。请在支持 WebGPU 的浏览器中打开。 "+err.message);
  $("trail").hidden=true;$("picture").hidden=true;$("poster").hidden=false;$("pin").hidden=$("notice").hidden=true;
  $("sights").hidden=true;
  $("drawer").hidden=true;
  for(const el of document.querySelectorAll("button,input"))if(!el.closest("dialog")&&el.id!=="helpButton")el.disabled=true;
  if(model.meta)resize();
}

// Serialize uploads and traces. Obsolete requests never replace a more
// recent frame, even when the user scrubs the slider during a GPU readback.
async function refresh(){
  ticket++;
  if(busy||model.failed)return;
  busy=true;
  try{
    $("plan").disabled=$("png").disabled=true;
    for(;;){
      const serial=ticket;
      await draw(serial);
      if(serial===ticket)break;
    }
  }catch(err){fail(err)}
  finally{busy=false}
}

function setView(n){
  model.version=clamp(n,0,model.meta.views.length-1);
  $("step").value=model.version;
  $("step").setAttribute("aria-valuetext",model.meta.views[model.version].label);
  model.omit=0;
  if(!model.follow)model.pick=0;
  refresh();
}
function setCut(n){
  model.cut=n;
  refresh();
}
function show(tab){
  if(tab!=="aim")cancelAim();
  model.omit=0;model.cut=Infinity;model.open=tab;model.follow=false;
  for(const b of tabs){
    const selected=tab===b.dataset.tab;
    pressed(b,selected);$(b.dataset.tab).hidden=!selected;
    if(selected)say("heading",b.textContent);
  }
  $("drawer").hidden=!tab;$("drawer").scrollTop=0;
  $("pin").hidden=true;
  resize();refresh();
}
function target(x,y){
  const [w,h]=model.meta.size;
  if(model.open==="aim"){
    placeDisk([clamp(Math.floor(x),0,w-1),clamp(Math.floor(y),0,h-1)]);
    return;
  }
  model.point=[clamp(Math.floor(x),0,w-1),clamp(Math.floor(y),0,h-1)];
  model.pick=0;model.omit=0;model.follow=false;
  if(model.open!=="trace")show("trace");
  else refresh();
}
function hold(b){
  if(b!==model.hold){model.hold=b;pressed($("compare"),b);refresh()}
}
function bind(){
  const {meta,base}=model, max=meta.views.length-1;
  const drawControl=(parent,title,method)=>{
    const b=document.createElement("button");
    b.textContent=title;b.onclick=method;$(parent).append(b);
    return b;
  };
  for(const tab of tabs){
    tab.disabled=false;
    tab.onclick=()=>show(model.open===tab.dataset.tab?null:tab.dataset.tab);
  }
  $("close").onclick=()=>show(null);
  const input=$("step");
  input.max=max;input.disabled=false;input.oninput=()=>setView(+input.value);
  input.setAttribute("aria-valuetext",meta.views[0].label);
  const major=new Set([0,Math.round(max/2),max]);
  if(max>=8){major.add(Math.round(max/4));major.add(Math.round(max*3/4))}
  meta.views.forEach((v,i)=>{
    const mark=document.createElement("i");
    mark.style.left=(100*i/max)+"%";
    $("ticks").append(mark);
    if(major.has(i)){
      mark.className="major";
      const b=drawControl("names",v.label,()=>setView(i));
      b.dataset.n=i;b.style.left=mark.style.left;
    }
  });
  $("back").onclick=()=>setView(model.version-1);
  $("forward").onclick=()=>setView(model.version+1);
  $("compare").onpointerdown=e=>{
    e.preventDefault();$("compare").setPointerCapture(e.pointerId);hold(true);
  };
  $("compare").onlostpointercapture=$("compare").onpointerup=$("compare").onpointercancel=()=>hold(false);
  window.addEventListener("blur",()=>hold(false));
  const pad=$("picture");
  pad.onclick=e=>{
    const b=pad.getBoundingClientRect();
    target((e.clientX-b.left)*pad.width/b.width,(e.clientY-b.top)*pad.height/b.height);
  };
  window.onkeydown=e=>{
    if(!model.ready||$("help").open||e.altKey||e.ctrlKey||e.metaKey)return;
    if(e.code==="Escape"&&model.open){show(null);return}
    if(e.code==="Space"&&e.target===$("reveal")){e.preventDefault();revealLayers(true);return}
    if(e.code==="Space"&&!["INPUT","SELECT"].includes(e.target.tagName)){
      e.preventDefault();hold(true);return;
    }
    if(e.target===pad&&(model.open==="trace"||model.open==="aim")){
      const shift={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowDown:[0,1],ArrowUp:[0,-1]}[e.code];
      if(shift){
        const p=model.open==="aim"?(aim[aim.handle]||aim.target):model.point;
        e.preventDefault();target(p[0]+shift[0],p[1]+shift[1]);return;
      }
    }
    if(!["INPUT","SELECT"].includes(e.target.tagName)&&(e.code==="ArrowLeft"||e.code==="ArrowRight")){
      e.preventDefault();setView(model.version+(e.code==="ArrowLeft"?-1:1));
    }
  };
  window.onkeyup=e=>{if(e.code==="Space"){hold(false);revealLayers(false)}};
  for(const [label,x,y] of meta.landmarks||[]){
    drawControl("landmarks",label,()=>{target(x,y);pad.focus({preventScroll:true})});
  }
  $("locate").onclick=()=>{show("timeline");setCut(model.pick)};
  $("follow").onclick=()=>{model.omit=0;model.follow=!model.follow;refresh()};
  $("omit").onclick=()=>{model.follow=false;model.omit=model.omit?0:model.pick;refresh()};
  const checks=[];
  meta.groups.forEach(([name],i)=>{
    const label=document.createElement("label"), box=document.createElement("input");
    box.type="checkbox";box.checked=true;checks.push(box);
    box.onchange=()=>{model.group.set(i,box.checked);refresh()};
    label.append(name,box);$("groups").append(label);
  });
  const lightGroup=meta.reflection?meta.groups.findIndex(([,ls])=>ls.includes(meta.reflection.light_layer)):0;
  const activate=solo=>{
    checks.forEach((b,i)=>{b.checked=!solo||i===lightGroup;model.group.set(i,b.checked)});
    refresh();
  };
  say("solo","只动"+meta.groups[lightGroup][0]);
  bindAim(checks);
  $("solo").onclick=()=>activate(true);
  $("every").onclick=()=>activate(false);
  const ends=new Map();
  for(const s of base.scene.strokes)ends.set(s.layer,s);
  for(const [id,s] of ends){
    const el=drawControl("layers",base.scene.layers[s.slot][0].name||id,()=>setCut(s.number));
    const end=document.createElement("code");
    end.textContent=fmt(s.number);el.dataset.layer=id;el.append(end);
  }
  $("finish").onclick=()=>setCut(Infinity);
  $("progress").max=base.scene.all;
  $("progress").oninput=e=>setCut(+e.target.value);
  $("png").onclick=()=>{
    const name=meta.title+"-"+(model.hold?meta.views[0].label:meta.views[model.version].label);
    pad.toBlob(blob=>download(name+".png",blob));
  };
  $("plan").onclick=()=>{
    if(busy||!model.active.plan.length)return;
    const name=meta.title+"-"+meta.views[model.version].label+(model.active.whole?"":"-部分联动");
    download(name+".json",new Blob([JSON.stringify(model.active.plan,null,2)+"\n"],{type:"application/json"}));
  };
}

async function boot(){
  $("helpButton").onclick=()=>$("help").showModal();
  const meta=model.meta=JSON.parse(new TextDecoder().decode(await unpack("meta")));
  $("picture").width=meta.size[0];$("picture").height=meta.size[1];
  $("trail").width=meta.size[0];$("trail").height=meta.size[1];
  say("title",meta.title);document.title="画皮 · "+meta.title;
  const layers=meta.events.filter(e=>e.op==="layer.create");
  if(!meta.groups?.length)meta.groups=layers.map(e=>[e.name||e.layer,[e.layer]]);
  meta.groups.forEach((g,i)=>model.group.set(i,true));
  model.point=meta.focus;
  new ResizeObserver(resize).observe($("stage"));resize();
  const count=meta.events.filter(e=>e.op==="stroke").length;
  const kind=meta.reflection?"光位":"版本";
  if(!meta.reflection){
    say("helpHeading","同一份画稿的不同版本");
    $("lightHelp").hidden=true;
    say("linkHint","选择随版本切换的部分，关掉的组沿用底稿。");
    $("step").setAttribute("aria-label","切换版本");
    $("back").setAttribute("aria-label","上一个版本");
    $("forward").setAttribute("aria-label","下一个版本");
    say("linkButton","分组联动");
  }
  say("counts",meta.views.length+" 个"+kind+"　/　"+layers.length+" 层　/　"+fmt(count)+" 笔");
  say("tech",meta.size.join(" × ")+"。画布由 WebGPU 从笔尖落点重放，只有载入和故障时显示 CPU 底稿。部分联动组合为实时预览。");
  if(!navigator.gpu)throw Error("未找到 WebGPU。");
  const adapter=await navigator.gpu.requestAdapter();
  if(!adapter)throw Error("无可用图形适配器。");
  const device=await adapter.requestDevice();
  device.lost.then(()=>fail(Error("设备断开，请刷新。")));
  const raw=await unpack("brushes");
  if(await fingerprint(raw)!==meta.views[0].sha256)throw Error("底稿落点校验失败。");
  const scene=new Footprints(meta,raw);
  model.base={scene,plan:[],whole:true,gpu:await WebPaint.open(scene,device)};
  model.active=model.base;
  bind();
  await refresh();
  if(model.failed)return;
  const params=new URLSearchParams(location.hash.slice(1));
  const n=Number(params.get("view")), tab=params.get("tab");
  if(Number.isInteger(n)&&n>0&&n<meta.views.length){
    model.version=n;$("step").value=n;
    $("step").setAttribute("aria-valuetext",meta.views[n].label);
    await refresh();
  }
  if(tabs.some(t=>t.dataset.tab===tab)){
    show(tab);
    if(tab==="trace"&&params.get("track")==="1"){
      model.follow=true;
      refresh();
    }
    if(tab==="links"&&params.get("solo")==="1")$("solo").click();
    if(tab==="aim"&&params.get("scan")==="1")$("find").click();
  }
  model.ready=!model.failed;
}
boot().catch(fail);
