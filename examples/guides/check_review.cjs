// Independent browser checks of geometry, local review files and the WebGPU player.
"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const {pathToFileURL}=require("node:url");
const {execFileSync}=require("node:child_process");
const {chromium}=require("playwright");
const folder=path.resolve(process.argv[2]||"work/brush-svg");
const url=rel=>pathToFileURL(path.join(folder,rel)).href;

async function geometry(browser){
  const prepared=JSON.parse(execFileSync("python3",["-c",`
from pathlib import Path
from painted_skin import svg,sketch
from painted_skin.arc import Arc
from examples.guides import eyes,koi,orbit
import json
cases=[]
for file,size in [(koi.SOURCE,(1080,675)),(eyes.REST,(1727,2428)),(orbit.GUIDES,(1280,800))]:
 root=svg.tree(file.read_bytes())
 if file==koi.SOURCE:root.remove(root.find(svg.NS+"metadata"))
 shapes=svg.geometry(root,size)
 for el in root:
  rail=Arc(shapes[el.get("id")])
  cases.append(dict(id=el.get("id"),kind=el.tag.split("}")[-1],attrs=el.attrib,
    length=rail.length,points=[rail.frame(i/64)[0].tolist() for i in range(65)]))
print(json.dumps(cases))
`],{encoding:"utf8"}));
  const page=await browser.newPage();
  const results=await page.evaluate(data=>{
    const ns="http://www.w3.org/2000/svg";
    const root=document.createElementNS(ns,"svg");
    document.body.append(root);
    return data.map(item=>{
      const el=document.createElementNS(ns,item.kind);
      for(const [k,v] of Object.entries(item.attrs))el.setAttribute(k,v);
      root.append(el);
      const length=el.getTotalLength();
      let peak=0;
      const matrix=el.transform.baseVal.consolidate()?.matrix;
      for(const [i,[x,y]] of item.points.entries()){
        let p=el.getPointAtLength(length*i/64);
        if(matrix)p=p.matrixTransform(matrix);
        peak=Math.max(peak,Math.hypot(p.x-x,p.y-y));
      }
      return {id:item.id,kind:item.kind,max_position_delta:peak,length_delta:Math.abs(item.length-length)};
    });
  },prepared);
  await page.close();
  return results;
}
async function gallery(browser,portable){
  const p=await browser.newPage({viewport:{width:1440,height:900}});
  const errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  p.on("requestfailed",r=>errors.push("request "+r.url()));
  let checks=0;
  await p.goto(portable?pathToFileURL(path.resolve(portable)).href:url("index.html"));
  const downloads=[];
  async function take(id){
    const file=await p.locator("#"+id).getAttribute("data-file");
    const [d]=await Promise.all([p.waitForEvent("download"),p.click("#"+id)]);
    assert(fs.readFileSync(await d.path()).equals(fs.readFileSync(path.join(folder,file))),file);
    downloads.push(file);
  }
  async function verify(){
    await p.waitForFunction(()=>document.querySelector("#loading").hidden && document.querySelector("#after").src.endsWith(png(current()[2])));
    const links=await p.evaluate(async()=>{
      await Promise.all([...document.images].map(img=>img.decode()));
      return [...document.querySelectorAll("a:not([hidden])")].map(a=>a.dataset.file||a.getAttribute("href").split("#")[0]);
    });
    for(const href of links)if(!href.startsWith("blob:"))assert(fs.existsSync(path.join(folder,href)),href);
    checks++;
  }
  await verify();
  for(const v of [144,171,198,225,252,279,306,333,360]){
    await p.locator("#bend").evaluate((input,val)=>{input.value=val;input.dispatchEvent(new Event("input"))},v);
    await verify();
  }
  for(const id of ["lines","svg","plan"])await take(id);
  if(portable)await take("png");
  for(const name of ["orbit","eyes"]){
    await p.click('[data-art="'+name+'"]');
    await p.waitForFunction(n=>focus===n,name);
    await verify();
    await take("plan");
    await take("svg");
    if(portable)await take("png");
    for(const btn of await p.locator("#picks button").all()){
      await btn.click();await verify();
      await p.locator("#wipe").fill("257");
      assert.equal(await p.locator("#divider").evaluate(d=>d.style.left),"25.7%");
    }
    for(const btn of await p.locator("#zooms button").all()){await btn.click();await verify()}
    await p.click("#line");assert(await p.isVisible("#overlay"));
    await p.click("#compare");assert(!await p.isVisible("#split"));
  }
  await p.click("#more");await p.click("#close");
  for(const width of [390,768,1280,1600]){
    await p.setViewportSize({width,height:844});
    for(const name of ["koi","orbit","eyes"]){
      await p.click('[data-art="'+name+'"]');
      await p.waitForFunction(n=>focus===n,name);
      await verify();
      const valid=await p.evaluate(()=>{
        const b=[...document.querySelectorAll(".controls button")].map(el=>el.getBoundingClientRect());
        return document.body.scrollWidth<=innerWidth && b.every((a,i)=>a.right<=innerWidth&&b.every((c,j)=>i===j||
          a.right<=c.left||c.right<=a.left||a.bottom<=c.top||c.bottom<=a.top));
      });
      assert(valid,name+" "+width+" layout");
    }
  }
  assert.deepEqual(errors,[]);
  if(portable)assert.equal(await p.evaluate(()=>performance.getEntriesByType("resource")
    .filter(r=>!r.name.startsWith("blob:")&&!r.name.startsWith("data:")).length),0);
  await p.close();
  return {checks,downloads};
}
async function gpu(browser,name){
  const p=await browser.newPage();
  const metrics=JSON.parse(fs.readFileSync(path.join(folder,name,"webgpu/metrics.json"),"utf8"));
  await p.goto(url(name+"/webgpu/index.html")+"#view=1");
  await p.waitForFunction(()=>model.failed||model.ready&&!busy);
  assert.equal(await p.evaluate(()=>model.version),1,await p.textContent("#error"));
  const views=[];
  for(const [index,v] of metrics.views.entries()){
    await p.locator("#step").evaluate((el,x)=>{el.value=x;el.dispatchEvent(new Event("input"))},index);
    await p.waitForFunction(i=>model.failed||model.version===i&&!busy,index);
    assert(!await p.isVisible("#error"),await p.textContent("#error"));
    const reference=execFileSync("python3",["-c",
      "import sys;from PIL import Image;sys.stdout.buffer.write(Image.open(sys.argv[1]).convert('RGBA').tobytes())",
      path.join(folder,name,"webgpu/stills",String(index).padStart(2,"0")+".png")],
      {maxBuffer:8*1024*1024}).toString("base64");
    const data=await p.evaluate(async encoded=>{
      const ref=atob(encoded),pix=model.active.final.data;
      if(ref.length!==pix.length)throw new Error("frame dimensions differ");
      let errors=0,peak=0;
      const delta=[];
      for(let j=0;j<ref.length;j+=4){
        let d=0;
        for(let k=0;k<4;k++)d=Math.max(d,Math.abs(ref.charCodeAt(j+k)-pix[j+k]));
        if(d){
          if(errors<4096)delta.push([j,...pix.subarray(j,j+4)]);
          errors++;
        }
        peak=Math.max(peak,d);
      }
      return {digest:await fingerprint(pix),edits:model.active.plan.length,cpu_peak:peak,cpu_different_pixels:errors,delta};
    },reference);
    assert.equal(data.edits,v.patches);
    const delta=data.delta;delete data.delta;
    const matches=data.digest===v.gpu_sha256;
    let native={native_peak:0,native_different_pixels:0};
    if(!matches){
      assert.equal(delta.length,data.cpu_different_pixels,"large drift");
      native=JSON.parse(execFileSync("python3",["-c",`
import sys,json,tempfile
from pathlib import Path
from hashlib import sha256
import numpy as np
from PIL import Image
from painted_skin import series
from gpu.series import render_view
folder=Path(sys.argv[1])
i=int(sys.argv[2])
info,size,base=series.read(folder/"editions")
events=list(series.branches(folder/"editions",info,base))[i][1]
with tempfile.TemporaryDirectory() as d:
    scratch=Path(d)
    _,_,stats=render_view(size,events,scratch,scratch/"audit.png")
    assert stats["gpu_sha256"]==sys.argv[3]
    gpu=np.frombuffer((scratch/"preview.rgba").read_bytes(),np.uint8)
    browser=np.asarray(Image.open(folder/f"webgpu/stills/{i:02}.png")).flatten()
    for start,*rgba in json.load(sys.stdin): browser[start:start+4]=rgba
    assert sha256(browser.tobytes()).hexdigest()==sys.argv[4]
    diff=np.abs(browser.astype(np.int16)-gpu).reshape((-1,4)).max(axis=1)
    print(json.dumps(dict(native_peak=int(diff.max()),native_different_pixels=int((diff>0).sum()))))
`,path.join(folder,name),String(index),v.gpu_sha256,data.digest],
        {encoding:"utf8",input:JSON.stringify(delta)}));
    }
    views.push({index,...data,...native,native_match:matches});
  }
  await p.close();
  return views;
}
(async()=>{
  const b=await chromium.launch({headless:true,channel:"chromium"});
  try{
    const result={chromium:b.version(),geometry:await geometry(b)};
    console.log(JSON.stringify(result));
    const regular=await gallery(b);
    result.review_states=regular.checks;
    result.downloads=regular.downloads;
    if(process.argv[3])result.portable=await gallery(b,process.argv[3]);
    for(const name of ["koi","orbit"]){
      result[name]=await gpu(b,name);
      console.log(name,result[name].filter(v=>v.native_match).length+"/"+result[name].length,
                  result[name].map(v=>[v.cpu_peak,v.cpu_different_pixels]));
    }
    fs.writeFileSync(path.join(folder,"browser.json"),JSON.stringify(result,null,2)+"\n");
    assert([...result.koi,...result.orbit].every(v=>v.cpu_peak<=1&&v.native_peak<=1),"WebGPU exceeded tolerance");
    assert(result.geometry.every(v=>v.max_position_delta<(v.kind==="path"?.01:.5)),"position mismatch");
  }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
