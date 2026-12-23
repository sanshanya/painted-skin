"use strict";
const $ = id => document.getElementById(id);
const ns="http://www.w3.org/2000/svg";
const text=(id,s)=>{$(id).textContent=s};
const pressed=(id,v)=>$(id).setAttribute("aria-pressed",String(v));
function vector(tag,attrs,parent=$("drawing")){
  const item=document.createElementNS(ns,tag);
  for(const [key,val] of Object.entries(attrs))item.setAttribute(key,val);
  parent.append(item);
  return item;
}
const state={base:null,frame:null,initial:null,points:null,active:"",selected:0,zoom:false,show:true,
             trace:false,compare:false,busy:true,undo:[],redo:[],drag:null};
const active=()=>state.base.shapes[state.active];
const values=()=>state.points[state.active];
const categories={structure:["结构","#9fe3bd"],light:["亮面","#ffe152"],shadow:["阴影","#a1c2ff"],material:["材质","#ff9f88"]};
const info=name=>Object.hasOwn(state.base.lines,name)?state.base.lines[name]:{kind:"structure",label:name};
const round=x=>Math.round(x*1000)/1000;

async function post(route,points){
  const xml=route==="guides";
  const response=await fetch("/"+route,{method:"POST",headers:{"Content-Type":xml?"image/svg+xml":"application/json",
                   "X-Studio":"1"},body:xml?points:JSON.stringify(points)});
  if(!response.ok)throw new Error((await response.json()).error||"本机重画失败");
  return route==="archive"?response.blob():response.json();
}
function message(s,bad=false){
  text("status",s);
  $("status").dataset.error=bad?"1":"0";
}
function lock(flag){
  state.busy=flag;
  $("kind").disabled=flag||state.compare;
  $("without").disabled=flag||(state.compare&&!state.without);
  $("compare").disabled=flag||!!state.without;
  for(const name of ["save","archive","reset","undo","redo","plan"])$(name).disabled=flag;
  if(!flag){
    $("undo").disabled=!state.undo.length;
    $("redo").disabled=!state.redo.length;
    $("reset").disabled=JSON.stringify(state.points)===JSON.stringify(state.initial);
    $("plan").disabled=!state.frame.plan.length;
    if(state.compare)for(const id of ["save","archive","plan","undo","redo","reset"])$(id).disabled=true;
  }
  for(const field of document.querySelectorAll("#inputs input"))field.disabled=flag||state.compare;
  for(const id of ["prev","next","export-lines","import-lines"])$(id).disabled=flag||state.compare;
}
function download(name,data,type){
  const a=document.createElement("a");
  a.href=URL.createObjectURL(data instanceof Blob?data:new Blob([data],{type}));
  a.download=name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function plotInfo(){
  const e=state.frame.detail.find(s=>s.id===$("id").value);
  if(!e)return;
  const ps=e.points.map(p=>p[2]);
  text("pressure",Math.min(...ps).toFixed(2)+" – "+Math.max(...ps).toFixed(2));
  const names={flat:"平笔",taper:"压感笔",pencil:"铅笔",airbrush:"喷笔",eraser:"橡皮",smudge:"涂抹",blur:"模糊"};
  text("brush",names[e.tool]||e.tool);
  text("width",e.width+" px");
  text("reason",e.intent||e.layer);
  $("swatch").style.background=e.color||"transparent";
  const plot=$("graph");
  plot.replaceChildren();
  for(const y of [12,25,38])vector("path",{d:"M0 "+y+"H252",stroke:"#34404b"},plot);
  const points=ps.map((v,i)=>[7+238*i/(ps.length-1),44-38*v]);
  vector("polyline",{points:points.join(" "),fill:"none",stroke:"#ffe152","stroke-width":1.8},plot);
  for(const [cx,cy] of points)vector("circle",{cx,cy,r:2.5,fill:"#ffe152"},plot);
  $("edge-panel").hidden=!e.edge;
  if(e.edge){
    const chart=$("edge-graph");
    chart.replaceChildren();
    for(const y of [6,25,44])vector("path",{d:"M0 "+y+"H252",stroke:"#34404b"},chart);
    for(const [i,id,name,scale,color] of [[1,"edge-hard","硬度",1,"#84d8ff"],[2,"edge-alpha","不透明度",e.opacity,"#ffc197"]]){
      const values=e.edge.map(row=>row[i]*scale);
      const pct=v=>Math.round(v*100)+"%";
      text(id,name+" "+pct(Math.min(...values))+"–"+pct(Math.max(...values)));
      const pts=e.edge.map(([t],j)=>[7+238*t,44-38*values[j]]);
      vector("polyline",{points:pts.join(" "),fill:"none",stroke:color,"stroke-width":1.9},chart);
      for(const [cx,cy] of pts)vector("circle",{cx,cy,r:2,fill:color},chart);
    }
  }
}
function strokes(){
  const items=state.frame.detail.filter(s=>s.guide===(info(state.active).primary||state.active));
  const keep=$("id").value;
  $("id").replaceChildren(...items.map(e=>new Option("#"+e.index+"   "+e.id,e.id)));
  if(items.some(s=>s.id===keep))$("id").value=keep;
  text("count",items.length+" 笔");
  plotInfo();
}
function fields(){
  const el=$("inputs");
  const ellipse=active().kind==="ellipse";
  const index=state.selected;
  const titles=ellipse?[["X","Y"],["Rx","Ry"],["°"]][index]:["X","Y"];
  const type=ellipse?["圆心","半径","旋转角"][index]:nodes().has(index)?"锚点":"控制柄";
  text("part",type);
  text("index",state.active+"  "+(index+1)+"/"+pointCount());
  el.replaceChildren();
  for(const [i,title] of titles.entries()){
    const row=document.createElement("label");
    row.textContent=title;
    const input=document.createElement("input");
    Object.assign(input,{type:"number",step:"any",value:round(values()[index][i]),disabled:state.busy||state.compare});
    input.onchange=()=>{
      if(input.value===""||!Number.isFinite(input.valueAsNumber))return fields();
      const before=structuredClone(state.points);
      const next=values()[index].slice();next[i]=input.valueAsNumber;
      movePoint(index,next);
      commit(before);
    };
    row.append(input);el.append(row);
  }
}
function pointCount(){
  return values().length-(active().closed?1:0);
}
for(const [id,step] of [["prev",-1],["next",1]])$(id).onclick=()=>{
  if(state.drag||state.busy||state.compare)return;
  state.selected=(state.selected+step+pointCount())%pointCount();
  state.show=true;display();$("art").focus({preventScroll:true});
};
function nodes(){
  const indices=new Set([0]);let i=0;
  for(const n of active().degrees||[])indices.add(i+=n);
  return indices;
}
function movePoint(index,point){
  const pts=values();
  if(active().kind==="path"){
    const handles=nodes();
    const last=pts.length-1;
    const affected=active().closed&&(index===0||index===last)?[0,last]:[index];
    const dx=point[0]-pts[index][0],dy=point[1]-pts[index][1];
    for(const j of affected){
      if(handles.has(j))for(const k of [j-1,j+1]){
        if(pts[k]&&!handles.has(k))pts[k]=[round(pts[k][0]+dx),round(pts[k][1]+dy)];
      }
      pts[j]=point.slice();
    }
  }else pts[index]=point.slice();
}
function pathData(shape,pts){
  let d="M"+pts[0],i=1;
  for(const degree of shape.degrees){
    d+=["","L","Q","C"][degree]+pts.slice(i,i+degree).join(" ");
    i+=degree;
  }
  return d+(shape.closed?"Z":"");
}
function view(){
  let [w,h]=state.base.size;
  let box=[0,0,w,h];
  if(state.zoom){
    const pts=state.frame.detail.filter(e=>e.guide===(info(state.active).primary||state.active)).flatMap(e=>e.points);
    const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
    const pad=Math.max((Math.max(...xs)-Math.min(...xs))*.15,35);
    const a=Math.max(0,Math.min(...xs)-pad),b=Math.max(0,Math.min(...ys)-pad);
    const right=Math.min(w,Math.max(...xs)+pad),bottom=Math.min(h,Math.max(...ys)+pad);
    if(right>a&&bottom>b)box=[a,b,right-a,bottom-b];
  }
  $("art").setAttribute("viewBox",box.join(" "));
}
function draw(){
  const parent=$("drawing");parent.replaceChildren();
  if(state.compare||!state.base)return;
  const scale=$("art").getScreenCTM().a;
  const r=1/Math.max(.001,scale);
  if(state.trace){
    const e=state.frame.detail.find(s=>s.id===$("id").value);
    if(e){
      vector("polyline",{points:e.points.map(p=>p.slice(0,2)).join(" "),fill:"none",stroke:"#fa7785","stroke-width":2.4*r});
      for(const [cx,cy,p] of e.points)vector("circle",{cx,cy,r:(2+3*p)*r,fill:"#fff7f7",stroke:"#d32343","stroke-width":r});
    }
  }
  if(!state.show)return;
  const shape=active(),pts=values();
  const st={"stroke-width":2*r,fill:"none",stroke:categories[info(state.active).kind][1]};
  const peer=info(state.active).peer;
  if(peer){
    const d=pathData(state.base.shapes[peer],state.points[peer]);
    vector("path",{...st,d,stroke:"#303238","stroke-width":3*r});
    vector("path",{...st,d,"stroke-dasharray":5*r+" "+3*r});
  }
  const line=(a,b)=>vector("line",{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:"#ffffed","stroke-dasharray":4*r+" "+3*r,"stroke-width":1.3*r});
  function dot(p,i,end,axis){
    const chosen=i===state.selected;
    const prop={cx:p[0],cy:p[1],r:(chosen?6.7:5)*r,stroke:"#0e1a23","stroke-width":1.8*r,
                fill:chosen?"#ffe152":end?"#ffffff":"#8de2ff"};
    if(chosen)vector("circle",{...prop,r:10*r,fill:"none",stroke:"#ffe152","stroke-width":1.2*r});
    vector("circle",prop);
    vector("circle",{...prop,r:12*r,stroke:"none",fill:"transparent","data-point":i,"data-axis":axis||""});
  }
  if(shape.kind==="path"){
    const d=pathData(shape,pts);
    vector("path",{...st,d,stroke:"#10182399","stroke-width":4*r});
    vector("path",{...st,d});
    let start=0;
    for(const degree of shape.degrees){
      if(degree>1){line(pts[start],pts[start+1]);line(pts[start+degree-1],pts[start+degree])}
      start+=degree;
    }
    const handles=nodes();
    pts.forEach((p,i)=>{if(!shape.closed||i!==pts.length-1)dot(p,i,handles.has(i))});
  }else{
    const [[cx,cy],[rx,ry],[angle]]=pts;
    const a=Math.PI*angle/180,c=Math.cos(a),s=Math.sin(a);
    const x=[cx+rx*c,cy+rx*s],y=[cx-ry*s,cy+ry*c],rot=[cx+(rx+42*r)*c,cy+(rx+42*r)*s];
    if(rx>0&&ry>0)vector("ellipse",{...st,cx,cy,rx,ry,transform:"rotate("+angle+" "+cx+" "+cy+")"});
    line(pts[0],rot);line(pts[0],y);
    dot(pts[0],0,true);dot(x,1,false,"rx");dot(y,1,false,"ry");dot(rot,2,false,"angle");
  }
}
function display(){
  const f=state.frame;
  $("paint").setAttribute("href",state.without||(state.compare?state.base.frame.picture:f.picture));
  const summary=f.layers.reused?"重画 "+f.layers.replayed+" 层，沿用 "+f.layers.reused+" 层":"从空白重放";
  message(state.compare?"原始画稿，关闭对照后可继续编辑":summary+(f.plan.length?" · 改动 "+f.plan.length+" 笔":" · 保持原稿"));
  text("elapsed",f.strokes+" 笔  ·  "+f.ms+" ms");
  text("total",Object.keys(state.points).length+" 条");
  const meta=info(state.active);
  text("legend",[categories[meta.kind][0],meta.material,meta.peer?state.active+" ↔ "+meta.peer:state.active].filter(Boolean).join(" / "));
  if(state.without)message("仅预览 · 已撤掉「"+meta.label+"」关联笔画");
  for(const btn of $("rails").children)btn.setAttribute("aria-pressed",String(btn.dataset.name===state.active));
  for(const [id,val] of [["compare",state.compare&&!state.without],["without",!!state.without],["zoom",state.zoom],["toggle",state.show],["trace",state.trace]])pressed(id,val);
  view();fields();strokes();draw();
}
async function commit(before,op="edit"){
  if(state.busy||state.compare||!before)return;
  if(JSON.stringify(before)===JSON.stringify(state.points)){display();return}
  lock(true);
  const reset=JSON.stringify(state.points)===JSON.stringify(state.initial);
  draw();message("正在重放改动的图层，当前保留上一次画面…");
  try{
    const next=reset?state.base.frame:await post("render",state.points);
    if(op==="undo"){state.redo.push(before);state.undo.pop()}
    if(op==="redo"){state.undo.push(before);state.redo.pop()}
    if(op==="edit"){state.undo.push(before);state.redo.length=0}
    if(state.undo.length>50)state.undo.shift();
    state.frame=next;
    display();
  }catch(e){
    state.points=before;display();message("本次修改未应用 · "+e.message,true);
  }finally{lock(false)}
}
function switchGuide(name){
  if(state.drag||state.busy||state.compare)return;
  state.active=name;
  state.selected=active().kind==="path"&&active().degrees[0]>1?1:0;
  state.show=true;state.trace=false;
  display();
}
function compare(value){
  if(state.busy||state.drag)return;
  state.compare=value;display();lock(false);
}
$("art").onpointerdown=e=>{
  if(state.busy||state.compare||state.drag||e.target.dataset.point===undefined||e.button!==0)return;
  e.preventDefault();$("art").focus({preventScroll:true});
  state.selected=Number(e.target.dataset.point);
  state.drag={id:e.pointerId,before:structuredClone(state.points),axis:e.target.dataset.axis};
  $("art").setPointerCapture(e.pointerId);$("art").classList.add("dragging");
  fields();draw();
};
$("art").onpointermove=e=>{
  const d=state.drag;
  if(!d||e.pointerId!==d.id)return;
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform($("art").getScreenCTM().inverse());
  const pts=values(),i=state.selected;
  if(d.axis){
    const x=p.x-pts[0][0],y=p.y-pts[0][1],a=pts[2][0]*Math.PI/180;
    if(d.axis==="angle")pts[2][0]=round(Math.atan2(y,x)*180/Math.PI);
    else if(d.axis==="rx")pts[1][0]=Math.max(1,round(x*Math.cos(a)+y*Math.sin(a)));
    else pts[1][1]=Math.max(1,round(y*Math.cos(a)-x*Math.sin(a)));
  }else movePoint(i,[round(p.x),round(p.y)]);
  const inputs=$("inputs").querySelectorAll("input");
  inputs.forEach((field,n)=>field.value=pts[i][n]);
  message("预览引导线，松手后重画");draw();
};
function finish(e,cancel=false){
  const d=state.drag;if(!d||e.pointerId!==d.id)return;
  state.drag=null;$("art").classList.remove("dragging");
  if(cancel){state.points=d.before;display()}else commit(d.before);
}
$("art").onpointerup=e=>finish(e);
$("art").onpointercancel=e=>finish(e,true);
$("art").onlostpointercapture=e=>finish(e,true);
$("art").onkeydown=e=>{
  if(state.drag||state.busy||state.compare)return;
  const step=e.shiftKey?10:1;
  const m={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
  if(!m)return;
  e.preventDefault();
  const before=structuredClone(state.points);
  const pt=values()[state.selected].map((n,i)=>round(n+step*m[i]));
  if(active().kind==="ellipse"&&state.selected===2)pt[1]=0;
  movePoint(state.selected,pt);commit(before);
};
for(const id of ["undo","redo","reset"])$(id).onclick=()=>{
  if(state.drag||state.busy||state.compare)return;
  const before=state.points;
  state.points=structuredClone(id==="reset"?state.initial:state[id].at(-1));
  commit(before,id==="reset"?"edit":id);
};
$("toggle").onclick=()=>{if(!state.busy&&!state.drag){state.show=!state.show;display()}};
$("zoom").onclick=()=>{if(!state.busy&&!state.drag){state.zoom=!state.zoom;display()}};
$("trace").onclick=()=>{if(!state.busy&&!state.drag){state.trace=!state.trace;display()}};
$("compare").onclick=()=>compare(!state.compare);
$("without").onclick=async()=>{
  if(state.busy||state.drag)return;
  if(state.without){state.without=null;compare(false);return}
  lock(true);
  try{
    state.without=(await post("without",{points:state.points,guide:state.active})).picture;
    state.compare=true;
    display();
  }catch(e){message(e.message,true)}
  finally{lock(false)}
};
$("id").onchange=()=>{plotInfo();draw()};
$("save").onclick=()=>{if(!state.drag)download("drawing.svg",state.frame.source,"image/svg+xml")};
$("export-lines").onclick=()=>{if(!state.drag)download("guides.svg",state.frame.guides,"image/svg+xml")};
$("import-lines").onclick=()=>{if(!state.drag)$("lines-file").click()};
$("lines-file").onchange=async()=>{
  const file=$("lines-file").files[0];$("lines-file").value="";
  if(!file||state.busy||state.compare||state.drag)return;
  if(file.size>256*1024)return message("线稿不能超过 256 KiB",true);
  const before=state.points;
  lock(true);message("正在核对线稿尺寸、方向和控制点…");
  try{
    state.points=await post("guides",file);
  }catch(e){
    message("保留当前画面 · "+e.message,true);return;
  }finally{lock(false)}
  await commit(before);
};
$("plan").onclick=()=>{if(!state.drag)download("plan.json",JSON.stringify(state.frame.plan,null,2),"application/json")};
$("archive").onclick=async()=>{
  if(state.drag)return;
  lock(true);message("正在整理可重放画稿…");
  try{download("painting.zip",await post("archive",state.points));message("已导出本次画稿")}
  catch(e){message(e.message,true)}finally{lock(false)}
};
window.addEventListener("resize",()=>{if(state.base)draw()});
async function start(){
  const response=await fetch("/start");
  if(!response.ok)throw new Error("画稿读取失败");
  const data=await response.json();
  state.base=data;state.frame=data.frame;
  state.initial=Object.fromEntries(Object.entries(data.shapes).map(([name,g])=>[name,g.points]));
  state.points=structuredClone(state.initial);
  const [w,h]=data.size;
  $("paint").setAttribute("width",w);$("paint").setAttribute("height",h);
  text("name",data.title+"  /  "+w+" × "+h);
  text("mode","线稿只含引导线。请保留 ID、方向和控制点数量。"+(data.standalone?"「保存 SVG」可同时保存笔画。":"完整重放请导出画稿 ZIP。"));
  const names=Object.keys(data.shapes);
  const typed=Object.keys(data.lines).length>0;
  $("kind").hidden=$("legend").hidden=!typed;
  $("kind").add(new Option("全部引导线",""));
  for(const [kind,[label]] of Object.entries(categories)){
    const count=names.filter(n=>info(n).kind===kind).length;
    if(count)$("kind").add(new Option(label+" · "+count,kind));
  }
  for(const name of names){
    const meta=info(name);
    const btn=document.createElement("button");btn.textContent=meta.label;
    btn.dataset.name=name;btn.title=name;
    if(typed){
      btn.dataset.kind=meta.kind;
      btn.style.setProperty("--kind",categories[meta.kind][1]);
    }
    btn.onclick=()=>switchGuide(name);$("rails").append(btn);
  }
  $("kind").onchange=()=>{
    const kind=$("kind").value;
    for(const btn of $("rails").children)btn.hidden=!!kind&&btn.dataset.kind!==kind;
    if(kind&&info(state.active).kind!==kind)switchGuide(names.find(n=>info(n).kind===kind));
  };
  lock(false);switchGuide(names.find(n=>data.shapes[n].degrees?.some(k=>k>1))||names[0]);
}
start().catch(e=>message(e.message,true));
