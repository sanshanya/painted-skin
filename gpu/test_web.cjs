// Optional integration check. Requires node, playwright and installed Chromium.
// No server, network, gallery assets, special GPU flags, or reference images.
"use strict";
const {chromium}=require("playwright");
const {execFileSync}=require("node:child_process");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const os=require("node:os");
const path=require("node:path");
const {pathToFileURL}=require("node:url");

function prepare(tmp){
  // Independent, canonical CPU replay for every historical cut, not just
  // snapshots of a final layer stack truncated by gesture index.
  execFileSync("python3",["-c",`
from pathlib import Path
import sys,json
from gpu.test_studio import fixture
from gpu import studio, series as exhibition
from painted_skin import project, series
from painted_skin.analysis.seek import evaluate
from src.engine import Canvas
tmp=Path(sys.argv[1])
size=(77,44)
base=fixture()
project.save(tmp/"project",size,base)
q=dict(id="probe",point=[31,20],axis=[0,4],radius=4,polarity="light",profile=dict(reference=20))
(tmp/"case.jsonl").write_text(json.dumps(q))
studio.build(tmp/"project",tmp/"probe",points=tmp/"case.jsonl")
for op in ("full","omit","color","move"):
    events=[]
    for e in base:
        if e["id"]=="b":
            if op=="omit":
                continue
            if op=="color":
                e=dict(e,color="#4290be")
            if op=="move":
                e=dict(e,color="#4290be",control_points=[[3,26,.93],[25,23,.61],[58,17,.58]])
        events.append(e)
    compiled=project.compile_score(events,size)[0]
    with Canvas(*size) as canvas:
        for e in compiled:
            if op=="full" and e["op"]=="stroke":
                (tmp/(e["id"]+"-before")).write_bytes(canvas.composite().tobytes())
            canvas.apply_event(e)
            if op=="full" and e["op"]=="stroke":
                (tmp/(e["id"]+"-after")).write_bytes(canvas.composite().tobytes())
        (tmp/op).write_bytes(canvas.composite().tobytes())
series.save(tmp/"series",size,"Two views",[(dict(label="a"),base),(dict(label="b"),events)])
exhibition.build(tmp/"series",tmp/"exhibit")
question=dict(layer="metal",polarity="shadow",target=[28,20],guard=[12,20],ceiling=15,radius=1)
project.write_json(tmp/"comparison.json",evaluate(tmp/"series",[question])[0])
`,tmp],{cwd:path.resolve(__dirname,".."),stdio:"inherit"});
}
async function test(tmp,browser){
  const p=await browser.newPage();
  const issues=[];
  p.on("pageerror",err=>issues.push(err.message));
  const file=dir=>pathToFileURL(path.join(tmp,dir,"index.html")).href;
  await p.goto(file("probe")+"#site=1");
  const ready=async()=>{
    await p.waitForFunction(()=>document.querySelector("#status").textContent.match(/静态导航|就绪/)&&!rendering);
    assert(!await p.isVisible("#warning"),await p.textContent("#warning"));
  };
  await ready();
  const match=async(name,fn,arg)=>{
    const expected=fs.readFileSync(path.join(tmp,name));
    const actual=await p.evaluate(fn,arg);
    assert.equal(actual.length,expected.length);
    const peak=actual.reduce((d,v,i)=>Math.max(d,Math.abs(v-expected[i])),0);
    assert(peak<=1,name+" max channel delta "+peak);
  };
  const replay=async options=>{
    const g=state.gpu;
    const colors=options.try?[[g.scene.strokes[1],"#4290be"]]:undefined;
    const f=await g.frame({x:0,y:0,w:g.scene.w,h:g.scene.h},{...options,colors});
    return Array.from(f.data);
  };
  for(const [i,id] of ["a","b","c","h"].entries()){
    await match(id+"-before",replay,{cut:i,before:true});
    await match(id+"-after",replay,{cut:i+1});
  }
  await match("omit",replay,{omit:2});
  await match("color",replay,{try:true});
  await match("full",replay,{});
  const initial=JSON.parse(fs.readFileSync(path.join(tmp,"probe/evidence.jsonl")));
  assert.equal(await p.textContent("#code"),initial.effects[0].id);
  assert(Math.abs(await p.evaluate(()=>state.hits.relief)-initial.relief)<.001);
  await p.locator('#hits button[data-n="2"]').click();
  await p.locator("#color").evaluate(el=>{
    el.value="#4290be";el.dispatchEvent(new Event("input",{bubbles:true}));
  });
  await ready();
  const [download]=await Promise.all([p.waitForEvent("download"),p.click("#export")]);
  assert.deepEqual(JSON.parse(fs.readFileSync(await download.path())),[{op:"patch",id:"b",values:{color:"#4290be"}}]);
  await p.click("#reset");await p.click('[data-mode="diff"]');await ready();
  assert.match(await p.textContent("#picture"),/像素变化/);
  await p.goto(file("exhibit")+"#view=1");
  const exhibited=async()=>{
    await p.waitForFunction(()=>model.failed||model.ready&&!busy);
    assert(!await p.isVisible("#error"),await p.textContent("#error"));
  };
  await exhibited();
  await match("move",()=>Array.from(model.active.final.data));
  await p.click('[data-tab="aim"]');
  await p.selectOption("#sourceLayer","metal");
  await p.selectOption("#direction","shadow");
  await p.evaluate(()=>placeDisk([28,20]));
  await p.click("#placeB");
  await p.evaluate(()=>placeDisk([12,20]));
  await p.fill("#limit","15");
  await p.click("#find");
  await p.waitForFunction(()=>!aim.running);
  const want=JSON.parse(fs.readFileSync(path.join(tmp,"comparison.json")));
  const result=await p.evaluate(()=>aim.result);
  assert.deepEqual(result.inputs,want.inputs);
  assert.deepEqual(result.request,want.request);
  assert.deepEqual(result.selection,want.selection);
  assert.deepEqual(result.advice,want.advice);
  for(const v of result.views){
    for(const k of ["target","exposed","guard"]){
      assert(Math.abs(v[k]-want.views[v.index][k])<.001,k+" measurement at "+v.label);
    }
  }
  await p.click("#clearB");
  assert(await p.isHidden("#options"));
  await p.click('[data-tab="links"]');await p.click("#solo");await exhibited();
  await match("full",()=>Array.from(model.active.final.data));
  await p.click("#every");await exhibited();
  await match("move",()=>Array.from(model.active.final.data));
  await p.click('[data-tab="timeline"]');
  await p.locator("#progress").evaluate(el=>{el.value="0";el.dispatchEvent(new Event("input"))});
  await exhibited();
  assert(await p.evaluate(()=>!$("picture").getContext("2d").getImageData(0,0,77,44).data.some(Boolean)));
  await p.addInitScript(()=>Object.defineProperty(navigator,"gpu",{value:undefined}));
  await p.goto(file("probe"));await p.waitForSelector("#warning");
  assert(await p.isDisabled("#export"));
  await p.goto(file("exhibit"));await p.waitForSelector("#error");
  assert(await p.isVisible("#poster"));
  assert(await p.isDisabled("#plan"));
  assert.deepEqual(issues,[]);
}

(async()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),"paint-web-"));
  try{
    prepare(tmp);
    const browser=await chromium.launch({channel:"chromium",headless:true});
    try{await test(tmp,browser)}finally{await browser.close()}
    console.log("Browser history, filters, edit export, branch replay, region search and fallback passed.");
  }finally{fs.rmSync(tmp,{recursive:true,force:true})}
})().catch(e=>{console.error(e);process.exitCode=1});
