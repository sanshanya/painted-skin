// Invert a local paint intention over the artist's complete, editable variants.
// All values come from paired replays, never from the poster or reference art.
"use strict";
const aim={target:null, guard:null, radius:1, handle:"target", result:null, revealing:false,
           requestId:0, running:false, checks:[], message:""};

function evaluateDisk(point,radius,size){
  const [x,y]=point;
  const left=Math.max(0,x-radius), top=Math.max(0,y-radius);
  const rect={x:left,y:top,w:Math.min(size[0],x+radius+1)-left,
              h:Math.min(size[1],y+radius+1)-top};
  const pixels=[];
  for(let row=0;row<rect.h;row++){
    for(let col=0;col<rect.w;col++){
      if((top+row-y)**2+(left+col-x)**2<=radius**2)pixels.push(4*(row*rect.w+col));
    }
  }
  return {rect,pixels};
}

async function regionScore(gpu,disk,slot,upper,sign){
  const a=await gpu.frame(disk.rect,{hide:upper});
  const b=await gpu.frame(disk.rect,{hide:new Set([...upper,slot])});
  // Straight RGBA8 over a white backing. Defer floating point to the
  // average so arm64 CPU replay and the browser implement the same metric.
  function weighted(p,i){
    return (299*p[i]+587*p[i+1]+114*p[i+2]-255000)*p[i+3];
  }
  let sum=0;
  for(const i of disk.pixels){
    sum+=Math.max(0,sign*(weighted(a.data,i)-weighted(b.data,i)));
  }
  return sum/(255000*disk.pixels.length);
}

function upperLayers(s,layer){
  const slot=s.layers.findIndex(track=>track[0].layer===layer);
  if(slot<0)throw Error("找不到指定图层");
  const upper=new Set();
  for(let i=slot+1;i<s.nLayers;i++)upper.add(i);
  return upper;
}
function revealLayers(value){
  if((value&&model.open!=="aim")||aim.revealing===value)return;
  aim.revealing=value;
  pressed($("reveal"),value);
  refresh();
}
async function readEdition(edition,q,regions){
  const s=edition.scene, upper=upperLayers(s,q.layer);
  const slot=s.nLayers-1-upper.size;
  const get=(disk,hide=new Set())=>regionScore(edition.gpu,disk,slot,hide,q.polarity==="light"?1:-1);
  const target=await get(regions[0]);
  const exposed=upper.size?await get(regions[0],upper):target;
  const guard=q.guard?await get(regions[1]):null;
  return {target,exposed,guard};
}

function chooseView(q,rows){
  const possible=rows.filter(r=>!q.guard||r.guard<=q.ceiling);
  const winners=list=>{
    const max=Math.max(0,...list.map(r=>r.target));
    return max>0?list.filter(r=>r.target===max).map(r=>r.index):[];
  };
  const choices=winners(possible), unconstrained=winners(rows);
  let reason="ok";
  if(!choices.length)reason=unconstrained.length?"constraint":
    rows.some(r=>r.exposed>0)?"covered":"no_effect";
  return {reason,choices,unconstrained,eligible:possible.length};
}

// Preserve the raw optimum even when rounding would suggest false certainty.
// This is a display convention in encoded units, not a human vision model.
function adviseView(q,rows,s){
  if(!s.choices.length)return {kind:s.reason,candidates:[]};
  const best=rows[s.choices[0]].target;
  if(best<1)return {kind:"weak",candidates:[]};
  const candidates=rows.filter(v=>best-v.target<1&&(!q.guard||v.guard<=q.ceiling)).map(v=>v.index);
  return {kind:candidates.length>1?"close":"clear",candidates};
}
function displayLevel(n){
  return n>0&&n<.005?"<0.005":n.toFixed(2);
}

function cancelAim(){
  aim.requestId++;
  aim.running=false;
  aim.message=aim.result?aim.message:"";
  aim.revealing=false;
  pressed($("reveal"),false);
  if(model.meta&&aim.target)updateAim();
}
function invalidateAim(){
  aim.result=null;aim.message="";
  cancelAim();
}
function placeDisk(p){
  aim[aim.handle]=p;
  invalidateAim();
}
function setLocation(name,q){
  const point=q[name];
  const marker=$(name==="target"?"aimA":"aimB");
  marker.hidden=!point;
  if(!point)return;
  const [width,height]=model.meta.size;
  Object.assign(marker.style,{left:(point[0]+.5)*100/width+"%",top:(point[1]+.5)*100/height+"%",
    width:(2*q.radius+1)*100/width+"%", height:(2*q.radius+1)*100/height+"%"});
}

async function findOptions(){
  if(aim.running){cancelAim();return}
  if(aim.guard&&!$("limit").reportValidity())return;
  const {base,meta}=model;
  const q={layer:$("sourceLayer").value,polarity:$("direction").value,
           target:aim.target,radius:aim.radius};
  if(aim.guard)Object.assign(q,{guard:aim.guard,ceiling:$("limit").valueAsNumber});
  const regions=[q.target,q.guard].filter(Boolean).map(p=>evaluateDisk(p,q.radius,meta.size));
  const allLayers=new Set(base.scene.layers.map(l=>l[0].layer));
  const id=++aim.requestId;
  aim.result=null;aim.running=true;aim.message="";
  const rows=[];
  try{
    for(const [index,v] of meta.views.entries()){
      if(id!==aim.requestId)return;
      aim.message="重放 "+(index+1)+" / "+meta.views.length+"　"+v.label;
      updateAim();
      // Use private buffers: the displayed version can be changed while
      // looking for candidates. Only the immutable base is shared.
      const edition=index?await branch(base,meta,v,allLayers):base;
      try{
        if(id!==aim.requestId)return;
        const values=await readEdition(edition,q,regions);
        rows.push({index,label:v.label,...values});
      }finally{
        if(index)edition.gpu.dabs.destroy();
      }
    }
    if(id!==aim.requestId)return;
    aim.result={format:1,request:q,
      inputs:{base:meta.base,plans:meta.views.map(v=>v.plan_sha256)},
      views:rows,selection:chooseView(q,rows)};
    aim.message="";
    showOptions();
    if(model.open==="aim"){
      requestAnimationFrame(()=>{
        if(id===aim.requestId&&$("winner").getBoundingClientRect().bottom>$("drawer").getBoundingClientRect().bottom){
          $("decision").scrollIntoView({block:"start"});
        }
      });
    }
  }catch(e){
    if(id===aim.requestId)aim.message="比较未完成。"+e.message;
  }finally{
    if(id===aim.requestId){aim.running=false;updateAim()}
  }
}

function inspectChoice(index){
  for(const [i,c] of aim.checks.entries()){c.checked=true;model.group.set(i,true)}
  setView(index);
}
function showOptions(){
  const {request:q,views,selection:s}=aim.result;
  const advice=aim.result.advice=adviseView(q,views,s);
  const max=Math.max(0,...views.map(v=>v.target));
  const best=views[s.choices[0]],free=views[s.unconstrained[0]];
  const num=displayLevel;
  const brief=v=>v.label+"　A "+num(v.target)+(q.guard?"　B "+num(v.guard):"");
  const maxExposed=Math.max(...views.map(r=>r.exposed));
  const verb=q.polarity==="light"?"增亮":"压暗";
  let text;
  if(advice.kind==="weak"){
    text="效果很弱。最强版本「"+best.label+"」的 A 区平均变化仍不足 1 级，请放大查看或换个位置。";
  }else if(advice.kind==="close"){
    const names=advice.candidates.slice(0,3).map(i=>"「"+views[i].label+"」").join("、");
    text="候选接近。"+names+(advice.candidates.length>3?"等 "+advice.candidates.length+" 个版本":"")+"与最高值相差不到 1 级，请比较整画。";
  }else if(best){
    text="建议「"+best.label+"」。A 区平均"+verb+" "+num(best.target)+" 级。";
    if(s.choices.length>1)text+="有 "+s.choices.length+" 个版本并列。";
    if(q.guard)text+="B 区为 "+num(best.guard)+"，共 "+s.eligible+" 个版本未超限。";
  }else if(s.reason==="covered"){
    text="成画中没有可见效果。隐藏上方图层后，A 区最多能"+verb+" "+num(maxExposed)+" 级。请检查遮挡或剪贴。";
  }else if(s.reason==="constraint"){
    text="没有版本能在 B 区上限内让 A 区"+verb+"。可以放宽上限或移动 B。";
  }else{
    text="这组版本中，该层在 A 区都没有"+verb+"效果。可换一层或移动 A。";
  }
  aim.message=text;
  const bars=$("bars");bars.replaceChildren();
  say("firstName",views[0].label);say("lastName",views.at(-1).label);
  for(const v of views){
    const button=document.createElement("button"), bar=document.createElement("i");
    button.title=brief(v)+"　隐藏上层 "+num(v.exposed);
    button.setAttribute("aria-label",button.title);
    button.onclick=()=>inspectChoice(v.index);
    bar.style.height=(max?100*v.target/max:0)+"%";
    button.classList.toggle("picked",advice.candidates.includes(v.index));
    button.classList.toggle("exceeded",!!q.guard&&v.guard>q.ceiling);
    button.append(bar);bars.append(button);
  }
  const details=$("winner");details.replaceChildren();
  function describe(name,line){
    const el=document.createElement("div"),a=document.createElement("small"),b=document.createElement("code");
    el.className="line";a.textContent=name;b.textContent=line;el.append(a,b);details.append(el);
  }
  if(free&&q.guard)describe("不限 B",brief(free));
  if(best)describe(q.guard?"限制 B":"最大值",brief(best));
  if(advice.kind==="close"){
    const next=views.filter(v=>v!==best&&advice.candidates.includes(v.index)).sort((a,b)=>b.target-a.target)[0];
    describe("次选",brief(next));
  }
  const active=document.createElement("div");
  active.id="nowReading";active.className="line";
  const tag=document.createElement("small"),curr=document.createElement("code");
  tag.textContent="当前";active.append(tag,curr);details.append(active);
  $("adopt").disabled=!best;
  say("adopt",best?"看「"+best.label+"」":"暂无建议");
}
function updateAim(){
  const on=model.open==="aim";
  $("sights").hidden=!on||model.hold;
  if(!on||!aim.target)return;
  setLocation("target",aim);setLocation("guard",aim);
  pressed($("placeA"),aim.handle==="target");
  pressed($("placeB"),aim.handle==="guard");
  $("guardLine").hidden=!aim.guard;
  $("clearB").disabled=!aim.guard&&aim.handle!=="guard";
  const coord=p=>p.join(",");
  say("pair","A "+coord(aim.target)+(aim.guard?"　B "+coord(aim.guard):""));
  say("radius","r "+aim.radius+" px");
  const n=model.meta.views.length;
  say("find",aim.running?"停止比较":"比较 "+n+" 个"+(model.meta.reflection?"光位":"版本"));
  const alert=aim.handle==="guard"&&!aim.guard&&!aim.running?"在画面上点选 B 的位置。":"";
  say("decision",alert||aim.message);
  $("stripeKey").hidden=!aim.guard;
  $("reveal").disabled=model.base.scene.layers.at(-1)[0].layer===$("sourceLayer").value;
  $("options").hidden=!aim.result;
  if(aim.result){
    const index=model.hold?0:model.version,active=model.hold||model.active.whole;
    const v=aim.result.views[index];
    [...$("bars").children].forEach((b,i)=>pressed(b,active&&index===i));
    $("nowReading").lastChild.textContent=active?
      aim.revealing?v.label+"　隐藏上层 A "+displayLevel(v.exposed):
        v.label+"　A "+displayLevel(v.target)+(v.guard===null?"":"　B "+displayLevel(v.guard)):"部分联动未参与排名";
  }
}
function bindAim(checks){
  aim.checks=checks;
  const {meta,base}=model,[w,h]=meta.size;
  const params=new URLSearchParams(location.hash.slice(1));
  const parsePoint=k=>{
    const value=params.get(k);
    if(!value||!/^\d+,\d+$/.test(value))return null;
    const [x,y]=value.split(",").map(Number);
    return x<w&&y<h?[x,y]:null;
  };
  aim.radius=clamp(Math.round(.03*Math.min(w,h)),1,48);
  aim.target=parsePoint("at")||meta.focus;
  aim.guard=parsePoint("guard");
  for(const states of base.scene.layers){
    const item=states[0];
    $("sourceLayer").add(new Option(item.name||item.layer,item.layer));
  }
  const choices=[...$("sourceLayer").options].map(o=>o.value);
  const defaultLayer=meta.reflection?.layer||choices.at(-1);
  const key=params.get("layer");
  $("sourceLayer").value=choices.includes(key)?key:defaultLayer;
  if(!meta.reflection)say("seekButton","按位置选版");
  if(params.get("direction")==="shadow")$("direction").value="shadow";
  const cap=Number(params.get("limit"));
  if(params.has("limit")&&cap>=0&&cap<=255)$("limit").value=String(cap);
  $("limit").required=true;
  $("sourceLayer").onchange=$("direction").onchange=invalidateAim;
  $("limit").oninput=()=>{
    if(!aim.result||!$("limit").checkValidity()){invalidateAim();return}
    const r=aim.result;
    r.request.ceiling=$("limit").valueAsNumber;
    r.selection=chooseView(r.request,r.views);
    showOptions();updateAim();
  };
  $("find").onclick=findOptions;
  const reveal=$("reveal");
  reveal.onpointerdown=e=>{e.preventDefault();reveal.setPointerCapture(e.pointerId);revealLayers(true)};
  reveal.onlostpointercapture=reveal.onpointerup=reveal.onpointercancel=()=>revealLayers(false);
  window.addEventListener("blur",()=>revealLayers(false));
  $("placeA").onclick=()=>{aim.handle="target";updateAim()};
  $("placeB").onclick=()=>{aim.handle="guard";updateAim()};
  $("clearB").onclick=()=>{aim.handle="target";aim.guard=null;invalidateAim()};
  $("adopt").onclick=()=>{
    const index=aim.result?.selection.choices[0];
    if(index!==undefined)inspectChoice(index);
  };
  $("saveFinding").onclick=()=>{
    if(!aim.result)return;
    const blob=new Blob([JSON.stringify(aim.result,null,2)+"\n"],{type:"application/json"});
    download(meta.title+"-选区测量.json",blob);
  };
}
