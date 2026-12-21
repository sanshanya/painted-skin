// Optional browser-side batch check. Use an exhibition produced locally
// with gpu.series, plus a JSON array of validated region requests.
"use strict";
const {chromium}=require("playwright");
const fs=require("node:fs");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const assert=require("node:assert/strict");

async function batch(questions){
  const {meta,base}=model;
  const all=new Set(base.scene.layers.map(l=>l[0].layer));
  const inputs={base:meta.base,plans:meta.views.map(v=>v.plan_sha256)};
  const reports=questions.map(q=>({format:1,inputs,request:q,views:[]}));
  for(const [index,v] of meta.views.entries()){
    const edition=index?await branch(base,meta,v,all):base;
    try{
      for(const report of reports){
        const q=report.request;
        const regions=[q.target,q.guard].filter(Boolean).map(pt=>evaluateDisk(pt,q.radius,meta.size));
        const values=await readEdition(edition,q,regions);
        report.views.push({index,label:v.label,...values});
      }
    }finally{if(index)edition.gpu.dabs.destroy()}
  }
  for(const r of reports){
    r.selection=chooseView(r.request,r.views);
    r.advice=adviseView(r.request,r.views,r.selection);
  }
  return reports;
}

(async()=>{
  const [html,input,output]=process.argv.slice(2);
  if(!html||!input||!output)throw Error("node gpu/check_seek.cjs index.html questions.json results.json");
  const questions=JSON.parse(fs.readFileSync(input,"utf8"));
  assert(Array.isArray(questions)&&questions.length>0);
  const browser=await chromium.launch({channel:"chromium",headless:true});
  const errors=[];
  try{
    const page=await browser.newPage({offline:true});
    page.on("pageerror",e=>errors.push(e.message));
    page.on("request",r=>{if(/^https?:/.test(r.url()))errors.push("external request")});
    await page.goto(pathToFileURL(path.resolve(html)).href+"#tab=aim");
    await page.waitForFunction(()=>model.failed||model.ready&&!busy);
    assert(!await page.isVisible("#error"),await page.textContent("#error"));
    const rows=await page.evaluate(batch,questions);
    assert.deepEqual(errors,[]);
    fs.writeFileSync(output,JSON.stringify(rows),{flag:"wx"});
    console.log(rows.length,"queries ×",rows[0].views.length,"editions");
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
