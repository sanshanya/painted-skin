"use strict";
const $=id=>document.getElementById(id);
const say=(id,val)=>$(id).textContent=val;
const press=(id,v)=>$(id).setAttribute("aria-pressed",String(v));
const meta=JSON.parse($("meta").textContent);
$("meta").remove();
const urls=new Map();
function asset(file){
  if(urls.has(file))return urls.get(file);
  if(!Object.hasOwn(meta.assets,file))return file;
  const text=atob(meta.assets[file]),bytes=new Uint8Array(text.length);
  for(let i=0;i<text.length;i++)bytes[i]=text.charCodeAt(i);
  const type=file.endsWith(".png")?"image/png":"application/octet-stream";
  const url=URL.createObjectURL(new Blob([bytes],{type}));
  urls.set(file,url);
  delete meta.assets[file];
  return url;
}
function link(id,file,filename){
  const node=$(id);
  node.dataset.file=file;
  node.href=asset(file);
  if(node.href.startsWith("blob:")){
    node.download=filename;
  }else{
    node.removeAttribute("download");
    node.target="_blank";node.rel="noopener";
  }
}
const pad=i=>String(i).padStart(2,"0");
const number=v=>v.toLocaleString("en-US");
const art={
  koi:{
    title:"一条线带动一条鱼",mark:"01   /   单文件 SVG",size:[1080,675],
    intro:"拖动横坐标，让丹鲤转身。鳞纹随脊线弯曲，胸鳍绕鳍根旋转。银鲤和水月各有自己的引导线。",
    sig:"洄   /   1080 × 675   /   7 层 · 471 笔",hint:"9 个位置均已逐笔重画。自由编辑请打开本地曲线画室。",
    zooms:{"全图":null,"鳍根":[182,112,360,225],"鳞光":[300,61,346,216]}
  },
  orbit:{
    title:"看清月前和月后",mark:"02   /   椭圆与受光",size:[1280,800],
    intro:"同一条椭圆能投影出两种前后关系。试试翻面，再单独比较金属的受光变化。",
    sig:"潮汐仪   /   1280 × 800   /   15 层 · 1,542 笔",hint:"六版均通过 CPU 与 GPU 重放对照，单通道最大相差 1 级。",
    zooms:{"全图":null,"月面":[448,197,398,249],"铜环":[646,220,246,154]},
    choices:[
      ["压低斜环",0,1,"全图"],["翻面",1,2,"月面"],["锁色对照",3,1,"铜环"],
      ["掠月",0,4,"月面"],["舒展",0,5,"全图"]
    ]
  },
  eyes:{
    title:"让光留在睫毛后面",mark:"03   /   旧稿与遮挡",size:[1727,2428],
    intro:"先看白色高光在发绺边缘怎样消失。左右两边的坐标一模一样，差别来自七笔虹膜反光和边线的归层。",
    sig:"守岸人   /   1727 × 2428   /   3,696 笔",hint:"保留原稿的模糊笔。画面由 CPU 重放，所有版本笔数相同。",
    zooms:{"双眼":[365,347,696,435],"左眼":[466,493,226,141],"右眼":[781,511,196,123],"全图":null},
    choices:[
      ["修正遮挡",6,5,"左眼"],["轻抬",0,1,"双眼"],["垂眸",0,2,"双眼"],
      ["单侧",0,3,"双眼"],["发绺",0,4,"左眼"],["合并",7,5,"双眼"]
    ]
  }
};
let focus="koi",pick=0,key="全图",cut=.5,guides=false,split=false,holding=false,token=0;
let pose=252;
const images=new Map();
function load(url){
  if(!images.has(url)){
    if(images.size>=4)images.delete(images.keys().next().value);
    const im=new Image();
    im.src=url;
    images.set(url,im.decode().then(()=>im));
  }
  return images.get(url);
}
function current(){
  if(focus==="koi")return ["转身",0,meta.koi.views.findIndex(v=>v.x===pose)];
  return art[focus].choices[pick];
}
function png(i){return asset(pngPath(i))}
function pngPath(i){
  if(focus!=="eyes")return focus+"/webgpu/stills/"+pad(i)+".png";
  if(i===6)return "eyes/check-xy-only/full.png";
  if(i===7)return "eyes/stills/original.png";
  return "eyes/stills/"+pad(i)+".png";
}
function label(i){
  if(focus==="eyes")return i===6?"只改曲线":i===7?"原始画稿":i===0?"已归层":i===5?"修正归层":meta.eyes.views[i].label;
  if(focus==="koi")return i?"X "+meta.koi.views[i].x:"原位 252";
  return meta.orbit.views[i].label;
}
function box(){
  const info=art[focus];
  return info.zooms[key]||[0,0,...info.size];
}
function sizing(){
  const [x,y,w,h]=box(),[iw,ih]=art[focus].size;
  const frame=$("viewport"),scale=Math.min(frame.clientWidth/w,frame.clientHeight/h);
  Object.assign($("picture").style,{width:w*scale+"px",height:h*scale+"px"});
  for(const id of ["before","after"])Object.assign($(id).style,{
    width:iw/w*100+"%",height:ih/h*100+"%",left:-x/w*100+"%",top:-y/h*100+"%"
  });
  $("overlay").setAttribute("viewBox",[x,y,w,h].join(" "));
}
function boundary(){
  const [x,,w]=box();
  const pct=100*(cut*w+x)/art[focus].size[0];
  $("after").style.clipPath=split?"inset(0 0 0 "+pct+"%)":"none";
  $("after").style.visibility=holding?"hidden":"visible";
  $("divider").style.left=cut*100+"%";
  $("split").hidden=!split||holding;
  $("overlay").hidden=!guides||holding;
  $("overlay").style.display=guides&&!holding?"block":"none";
  $("left").hidden=cut<.18;$("right").hidden=cut>.82;
  press("line",guides);press("compare",split);press("hold",holding);
}
function linework(i){
  const svg=$("overlay");
  svg.replaceChildren();
  function shape(name,attrs){
    const element=document.createElementNS("http://www.w3.org/2000/svg",name);
    for(const [k,v] of Object.entries(attrs))element.setAttribute(k,v);
    svg.append(element);
  }
  const lines=meta[focus].geometry[i];
  for(const g of lines){
    const ink={stroke:focus==="eyes"?"#d33e38":"#ffe15a","stroke-width":1.9,
               "vector-effect":"non-scaling-stroke",fill:"none"};
    if(g.d)shape("path",{d:g.d,...ink});
    else shape("ellipse",{...g,...ink});
  }
  if(focus==="koi"){
    shape("line",{x1:338,y1:407,x2:pose,y2:306,stroke:"white","stroke-width":1.4,
                  "stroke-dasharray":"4 4","vector-effect":"non-scaling-stroke"});
    shape("circle",{cx:pose,cy:306,r:6,fill:"#ffe15a",stroke:"#081826","stroke-width":2});
  }
  if(focus==="eyes"&&pick===0){
    const [cx,cy]=meta.eyes.omission.before.strongest;
    shape("circle",{cx,cy,r:8,stroke:"#cc2238","vector-effect":"non-scaling-stroke","stroke-width":1.35,fill:"none"});
  }
}
function metric(label,value,unit,note){
  say("label",label);say("numbers",value);
  const small=document.createElement("small");small.textContent=unit;$("numbers").append(small);
  say("note",note);
}
function explain(i){
  const view=meta[focus].views[i];
  const base=focus== "eyes"?"eyes/stills/":focus+"/editions/plans/";
  const fig=art[focus];
  say("intro",fig.intro);
  if(focus==="koi"){
    metric("相对原稿改变的笔触",view.changed,"/ 471 笔",
      i?"改动来自同一个横坐标。其余 331 笔保留原样，所有笔触沿用原来的颜色、压力和顺序。":
      "这份 SVG 内含 5 条曲线和完整笔序。拖动上面的滑块，观察哪些笔触跟着变化。");
    say("coordinate",pose);
  }else if(focus==="orbit"){
    const data=meta.orbit;
    if(pick===1){
      metric("椭圆的坐标变化","0","像素","翻转深度以后，近弧从月面下方移到上方。两版使用逐字节相同的 SVG。");
    }else if(pick===2){
      metric("只改变颜色",data.relight.changed,"笔","两边用相同的路径、直径和压力。左边保持原色，右边按新姿态重新计算受光。共有 "+number(data.relight.effect.pixels)+" 个像素变化。");
    }else{
      metric("短半轴","102.34 → "+view.ry,"px","共改动 "+view.changed+" 笔，远近各 "+view.by_layer.far+" 笔。"+view.note);
    }
  }else if(!pick){
    const control=meta.eyes.omission;
    metric("眼部超出透色上限的像素",control.before.exceeded+" → "+control.after.exceeded,"",
       "撤掉这七笔，两版整图完全一致。这个数只衡量选定笔触和前景的遮挡关系。打开引导线，红圈标出原来超限最明显的位置。");
  }else if(pick===5){
    say("intro","从最初的画稿直接对照合并版。两侧上睑收低，一绺头发弯过眼角，眼内的反光顺着遮挡关系自然收住。");
    metric("不同的笔触 ID",meta.eyes.unique_strokes,"/ 3,696 笔","59 笔调整位置，7 笔更换图层，其中 2 笔同时调整了位置和图层。未增加新笔。");
  }else{
    say("intro",view.note+" 两边都已经修正了虹膜反光的归层。");
    metric("联动笔触",view.changed,"笔","跨 "+Object.keys(view.by_layer).length+" 个图层和 "+Object.keys(view.by_stage).length+" 个阶段。只有控制点位置发生变化，压力、显式时间和笔序保持原样。");
  }
  $("plan").hidden=!i;
  const plan=focus==="eyes"?(pick===0?"eyes/iris-layers.json":pick===5?"eyes/combined.json":base+pad(i)+".json"):base+pad(i)+".json";
  if(i)link("plan",plan,focus+"-"+plan.split("/").at(-1));
  link("svg",focus+"/guides/"+pad(i)+".svg",focus+"-"+pad(i)+".svg");
  $("lines").hidden=focus!=="koi";
  if(focus==="koi")link("lines","koi/lines/"+pad(i)+".svg","koi-"+pose+"-guides.svg");
  say("svg",focus==="koi"?"画稿 SVG":"引导 SVG");
  link("png",pngPath(i),focus+"-"+pad(i)+".png");
  const full=meta.portable||focus==="eyes";
  say("open",full?"打开完整画面":"逐笔检查 · WebGPU");
  $("open").href=full?png(i):focus+"/webgpu/index.html#view="+i;
}
async function render(){
  const id=++token;
  const [,a,b]=current(), first=png(a),second=png(b);
  const delay=setTimeout(()=>{if(token===id)$("loading").hidden=false},180);
  const info=art[focus];
  say("eyebrow",info.mark);say("heading",info.title);say("signature",info.sig);say("hint",info.hint);
  say("left",label(a));say("right",label(b));say("hold","按住看"+(focus==="koi"?"原稿":"左版"));
  say("loading","打开画稿…");
  explain(b);
  for(const btn of $("picks").children)btn.setAttribute("aria-pressed",String(+btn.dataset.index===pick));
  for(const btn of $("zooms").children)btn.setAttribute("aria-pressed",String(btn.textContent===key));
  try{
    await Promise.all([load(first),load(second)]);
    if(token!==id)return;
    $("before").src=first;$("after").src=second;
    sizing();linework(b);boundary();$("loading").hidden=true;
  }catch{
    if(token===id){say("loading","找不到重放图。请保留页面旁边的画稿目录。");$("loading").hidden=false}
  }finally{clearTimeout(delay)}
}
function choices(parent,items,action){
  $(parent).replaceChildren();
  for(const [i,item] of items.entries()){
    const btn=document.createElement("button");
    btn.textContent=item;btn.dataset.index=i;
    btn.onclick=()=>action(i,item);
    $(parent).append(btn);
  }
}
function select(n){
  pick=n;
  const item=art[focus].choices?.[n];
  key=item?item[3]:"全图";
  cut=focus==="eyes"&&n===0?.4:.5;$("wipe").value=cut*1000;holding=false;
  $("divider").firstElementChild.style.top=focus==="eyes"?"78%":"52%";
  render();
}
function openTab(name){
  focus=Object.hasOwn(art,name)?name:"koi";
  const data=art[focus];
  for(const tab of $("tabs").children)tab.setAttribute("aria-pressed",String(tab.dataset.art===focus));
  $("tuning").hidden=focus!=="koi";
  choices("picks",(data.choices||[]).map(row=>row[0]),i=>{split=true;select(i)});
  choices("zooms",Object.keys(data.zooms),(_,name)=>{key=name;render()});
  split=focus==="eyes";guides=false;
  select(0);
}
for(const t of $("tabs").children)t.onclick=()=>{
  if(location.hash==="#"+t.dataset.art)openTab(t.dataset.art);
  else location.hash=t.dataset.art;
};
$("bend").oninput=()=>{pose=+$("bend").value;render()};
$("origin").onclick=()=>{pose=252;$("bend").value=pose;render()};
$("wipe").oninput=()=>{cut=+$("wipe").value/1000;boundary()};
$("line").onclick=()=>{guides=!guides;boundary()};
$("compare").onclick=()=>{
  split=!split;
  if(split&&focus==="koi"&&pose===252){pose=360;$("bend").value=pose;render()}
  else boundary();
};
$("hold").onpointerdown=e=>{e.preventDefault();$("hold").setPointerCapture(e.pointerId);holding=true;boundary()};
function release(){if(holding){holding=false;boundary()}}
$("hold").onpointerup=$("hold").onpointercancel=$("hold").onlostpointercapture=release;
$("more").onclick=()=>$("about").showModal();
$("close").onclick=()=>$("about").close();
window.addEventListener("keydown",e=>{
  if(e.code==="Space"&&!$("about").open&&!(e.target.tagName==="BUTTON"&&e.target.id!=="hold")){
    e.preventDefault();holding=true;boundary();
  }
});
window.addEventListener("keyup",e=>{if(e.code==="Space")release()});
window.addEventListener("blur",release);
window.addEventListener("hashchange",()=>openTab(location.hash.slice(1)));
new ResizeObserver(sizing).observe($("viewport"));
openTab(location.hash.slice(1));
