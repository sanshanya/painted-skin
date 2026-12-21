// Optional end-to-end test. Run from the repository root with Playwright on NODE_PATH.
"use strict";
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const { once } = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

async function openEditor() {
  const app=spawn("python3",["-m","painted_skin","curves","examples/guides/koi.svg","--port","0","--no-open"],
    {stdio:["ignore","pipe","inherit"]});
  const url=await new Promise((resolve,reject)=>{
    let buffer="";
    app.once("error",reject);
    app.once("exit",code=>reject(new Error("editor closed "+code)));
    app.stdout.on("data",chunk=>{
      buffer+=chunk.toString();
      const match=buffer.match(/http:\/\/127\.0\.0\.1:\d+\n/);
      if(match)resolve(match[0].trim());
    });
  });
  return {url,app};
}

async function check(page,url,tmp){
  const failures=[];
  page.on("pageerror",err=>failures.push(err.message));
  const stable=async()=>page.waitForFunction(()=>state.base&&!state.busy&&!state.drag);
  await page.goto(url);await stable();
  const original=await page.evaluate(()=>state.frame.picture);
  const drag=async(index,dx,dy)=>{
    const box=await page.locator('[data-point="'+index+'"]').boundingBox();
    const x=box.x+box.width/2, y=box.y+box.height/2;
    await page.mouse.move(x,y);await page.mouse.down();
    await page.mouse.move(x+dx,y+dy,{steps:5});
    await page.mouse.up();await stable();
  };
  const save=async(id,file)=>{
    const [item]=await Promise.all([page.waitForEvent("download"),page.click("#"+id)]);
    await item.saveAs(path.join(tmp,file));await stable();
  };
  assert.equal(await page.textContent("#count"),"140 笔");
  await page.click("#next");assert.equal(await page.evaluate(()=>state.selected),2);
  await page.click("#prev");assert.equal(await page.evaluate(()=>state.selected),1);
  await save("export-lines","lines.svg");
  const lines=fs.readFileSync(path.join(tmp,"lines.svg"),"utf8");
  assert(!lines.includes("metadata"));
  const upload=async src=>{
    await page.setInputFiles("#lines-file",{name:"lines.svg",mimeType:"image/svg+xml",buffer:Buffer.from(src)});
    await stable();
  };
  await upload(lines.replace("C252 306","C360 306"));
  assert.equal(await page.evaluate(()=>state.frame.plan.length),140);
  const loaded=await page.evaluate(()=>state.frame.picture);
  assert.notEqual(loaded,original);
  await upload(lines.replace("gold","other"));
  assert.equal(await page.getAttribute("#status","data-error"),"1");
  assert.equal(await page.evaluate(()=>state.frame.picture),loaded);
  await page.click("#undo");await stable();assert.equal(await page.evaluate(()=>state.frame.picture),original);
  await drag(1,70,-25);
  const after=await page.evaluate(()=>[state.frame.picture,state.frame.plan.length,state.frame.ms]);
  assert.equal(after[1],140);
  assert.notEqual(after[0],original);
  fs.writeFileSync(path.join(tmp,"ui.png"),Buffer.from(after[0].split(",")[1],"base64"));
  await save("save","draft.svg");await save("plan","plan.json");await save("archive","draft.zip");
  await page.click("#compare");assert.equal(await page.getAttribute("#paint","href"),original);
  await page.click("#compare");assert.equal(await page.getAttribute("#paint","href"),after[0]);
  await page.click("#undo");await stable();assert.equal(await page.evaluate(()=>state.frame.picture),original);
  await page.click("#redo");await stable();assert.equal(await page.evaluate(()=>state.frame.picture),after[0]);
  await page.click("#trace");assert(await page.locator("#drawing polyline").count());
  await page.click("#zoom");await page.click("#zoom");
  await page.click("#reset");await stable();
  await page.getByRole("button",{name:"moon",exact:true}).click();
  await drag(0,8,8);
  assert.equal(await page.evaluate(()=>state.frame.plan.length),31);
  const moon=await page.evaluate(()=>state.frame.picture);
  await page.locator("#inputs input").first().fill("888888");
  await page.locator("#inputs input").first().press("Enter");
  await stable();
  assert.equal(await page.getAttribute("#status","data-error"),"1");
  assert.equal(await page.evaluate(()=>state.frame.picture),moon);
  await page.setViewportSize({width:390,height:812});
  assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
  assert.deepEqual(failures,[]);
  execFileSync("python3",["-c",`
import sys, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from painted_skin import studio,project,sketch
d=Path(sys.argv[1])
sketch.compile_file(Path("examples/guides/koi.svg"),d/"base")
sketch.compile_file(d/"draft.svg",d/"recompiled")
project.revise(d/"base",d/"plan.json",d/"patched")
s,e=project.load(d/"recompiled")
assert project.load(d/"patched")== (s,e)
assert studio.unpack((d/"draft.zip").read_bytes())==dict(size=list(s),events=e)
project.render(d/"recompiled",d/"proof")
assert np.array_equal(np.asarray(Image.open(d/"proof/final.png")),np.asarray(Image.open(d/"ui.png")))
`,tmp],{stdio:"inherit"});
  console.log(JSON.stringify({drag_patches:after[1],elapsed_ms:after[2],svg_plan_zip_and_png:"identical",
    undo_redo:true,ellipse:true,invalid_edit_rollback:true,external_lines_bytes:Buffer.byteLength(lines),mobile:true}));
}

(async()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),"curves-"));
  const {url,app}=await openEditor();
  let browser;
  try{
    browser=await chromium.launch({headless:true,channel:"chromium"});
    await check(await browser.newPage({viewport:{width:1380,height:840}}),url,tmp);
  }finally{
    if(browser)await browser.close();
    if(app.exitCode===null){app.kill("SIGINT");await once(app,"exit")}
    fs.rmSync(tmp,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
