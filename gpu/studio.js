"use strict";
const $=id=>document.getElementById(id);
const say=(id,v)=>{$(id).textContent=v};
const fmt=n=>n.toLocaleString("en-US"), signed=n=>(n>0?"+":"")+n;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const modes=document.querySelectorAll("[data-mode]");
const state={zoom:1,mode:"final",selection:null,candidate:null,edge:false,site:null,center:null,
             point:null,hold:false,rect:null,meta:null,gpu:null,scene:null};
let viewSerial=0,hitSerial=0,rendering=false,baseKey="",baseFrame=null;

function fail(err){
  console.warn(err);
  say("status","静态导航");
  $("warning").hidden=false;
  say("warning","无法启用画笔重放。请用支持 WebGPU 的浏览器在本机打开。"+err.message);
  $("placeholder").hidden=false;$("view").hidden=true;
  for(const el of document.querySelectorAll("button,input,select")){
    if(!el.closest("dialog")&&el.id!=="about")el.disabled=true;
  }
  $("go").onsubmit=e=>e.preventDefault();
  $("about").onclick=()=>$("help").showModal();
}
function download(name,data) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
  const a=document.createElement("a");
  a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
}
function option(value,label){
  const item=document.createElement("option");
  item.value=value;item.textContent=label;return item;
}
function layer(s){return state.scene.layers[s.slot].at(-1).name||s.layer}
function box(){
  const {w:W,h:H}=state.scene, v=$("viewport");
  const scale=Math.max(v.clientWidth/W,v.clientHeight/H,v.clientWidth/1536,v.clientHeight/1024,1)*state.zoom;
  const w=Math.min(W,Math.max(1,Math.round(v.clientWidth/scale)));
  const h=Math.min(H,Math.max(1,Math.round(v.clientHeight/scale)));
  return {x:clamp(Math.round(state.cx-w/2),0,W-w),y:clamp(Math.round(state.cy-h/2),0,H-h),w,h};
}
function mapSize(){
  const wrapper=$("map").parentElement;
  const {w,h}=state.scene;
  const ratio=Math.min(wrapper.clientWidth/w,wrapper.clientHeight/h);
  Object.assign($("map").style,{width:w*ratio+"px",height:h*ratio+"px"});
}
function guides(){
  if(!state.rect)return;
  const {scene:s,rect:r,point:p}=state;
  const style=$("window").style;
  Object.assign(style,{width:100*r.w/s.w+"%",height:100*r.h/s.h+"%",left:100*r.x/s.w+"%",top:100*r.y/s.h+"%"});
  Object.assign($("pin").style,{left:100*(p.x+.5)/s.w+"%",top:100*(p.y+.5)/s.h+"%"});
  const svg=$("guides"), sx=svg.clientWidth/r.w,sy=svg.clientHeight/r.h;
  const x=(p.x+.5-r.x)*sx,y=(p.y+.5-r.y)*sy;
  svg.replaceChildren();
  function add(tag,props){
    const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(props))el.setAttribute(k,v);
    svg.append(el);
  }
  if(state.edge&&state.hits?.axis&&sx>4){
    const [a,b]=state.hits.axis;
    for(const i of [-1,1])add("circle",{cx:x+i*a*sx,cy:y+i*b*sy,r:3,fill:"#fefefe",stroke:"#1b1b1b"});
  }
  for(const [stroke,width] of [["#13161b",3.5],["#ffde47",1.7]]){
    add("path",{d:`M ${x-15} ${y} h8 M ${x+7} ${y} h8 M ${x} ${y-15} v8 M ${x} ${y+7} v8`,
                stroke,"stroke-width":width,fill:"none"});
  }
  say("magnification",(sx>=10?sx.toFixed(0):sx.toFixed(1)).replace(/\.0$/,"")+"×");
}
function diffImage(before,after){
  const img=new ImageData(before.width,before.height);
  let count=0;
  for(let i=0;i<img.data.length;i+=4){
    let peak=0;
    for(let j=i;j<i+4;j++)peak=Math.max(peak,Math.abs(before.data[j]-after.data[j]));
    if(peak){img.data.set([255,peak<3?133:221,29,255],i);count++}
    else{for(let j=i;j<i+3;j++)img.data[j]=before.data[j]*.32;img.data[i+3]=255}
  }
  return {img,count};
}

function evaluation(hits,e,mode,trial,candidate){
  state.measured=null;
  const box=$("measurement");
  box.hidden=!hits?.axis;
  if(box.hidden)return;
  const ref=state.site?.reference;
  const selected=hits.effects.find(h=>h.e.number===e?.number);
  const preview=mode==="try"?trial:mode==="omit"||mode==="diff"?hits.relief-(selected?.contrast||0):null;
  const parts=[];
  if(Number.isFinite(ref))parts.push("参考 "+ref.toFixed(2));
  if(Number.isFinite(preview)){
    const kind=mode==="try"?"试色":"撤笔";
    parts.push(kind+" "+preview.toFixed(2));
    const gain=Number.isFinite(ref)?Math.abs(ref-hits.relief)-Math.abs(ref-preview):null;
    if(gain!==null)parts.push("误差改善 "+signed(+gain.toFixed(2)));
    state.measured={id:e?.id,kind:mode==="try"?"color":"omit",relief:preview,gain};
    if(mode==="try")state.measured.color=candidate;
  }else if(Number.isFinite(ref))parts.push("成画误差 "+Math.abs(hits.relief-ref).toFixed(2));
  else parts.push("成画反差 · 可试色或撤笔再测");
  box.textContent=parts.join("　");
}

function refresh(){
  viewSerial++;
  $("save").disabled=true;
  if(!rendering)runView().catch(fail);
}
async function runView(){
  rendering=true;
  try{
    while(true){
      const serial=viewSerial, r=box(), key=JSON.stringify(r);
      const {selection:e,gpu,candidate,hits,site}=state;
      const mode=e&&state.hold?"omit":state.mode;
      let frame,caption,trial;
      if(mode==="final"||!e||mode==="diff"){
        if(baseKey!==key){baseFrame=await gpu.frame(r);baseKey=key}
        frame=baseFrame;
        caption="成画　·　点击查笔　滚轮缩放　拖动平移";
      }
      if(e&&mode!=="final"){
        const n=e.number;
        if(mode==="before"||mode==="after"){
          frame=await gpu.frame(r,{cut:n-Number(mode==="before"),before:mode==="before"});
          caption=`第 ${n} 笔${mode==="before"?"之前":"之后"}　·　按当时图层显示`;
        }else if(mode==="try"){
          const colors=[[e,candidate]];
          frame=await gpu.frame(r,{colors});
          if(hits?.axis&&serial===viewSerial)trial=await trialRelief(gpu,hits,site,colors);
          caption="试色 "+e.color+" → "+candidate.toUpperCase()+"　·　未写入原稿";
        }else{
          const omit=await gpu.frame(r,{omit:n});
          if(mode==="diff"){
            const diff=diffImage(frame,omit);
            frame=diff.img;
            caption=`视口内 ${fmt(diff.count)} 像素变化　·　橙色 1–2 级　黄色 ≥3 级`;
          }else{frame=omit;caption="撤掉第 "+n+" 笔　·　重放后续笔画"}
        }
      }
      if(serial!==viewSerial)continue;
      const canvas=$("view");
      canvas.width=r.w;canvas.height=r.h;
      canvas.getContext("2d").putImageData(frame,0,0);
      canvas.hidden=false;$("placeholder").hidden=true;
      state.rect=r;guides();say("picture",caption);
      evaluation(hits,e,mode,trial,candidate);
      $("save").disabled=!state.hits;
      break;
    }
  }finally{rendering=false}
}
function updateMode(mode){
  state.mode=mode;
  modes.forEach(b=>{
    const m=b.dataset.mode;
    b.setAttribute("aria-pressed",mode===m);
    if(m==="try")b.hidden=!state.candidate;
    b.disabled=!state.selection&&m!=="final";
  });
  const isColor=mode==="try";
  $("export").disabled=!state.selection||(!isColor&&(state.scene.all===1||!["omit","diff"].includes(mode)));
  say("export",isColor?"导出改色计划":mode==="omit"||mode==="diff"?"导出撤笔计划":"导出改笔计划");
  refresh();
}
function selectStroke(e,mode="final"){
  state.selection=e;
  state.candidate=null;
  $("number").value=e?.number||"";
  $("timeline").value=e?.number||1;
  $("color").disabled=!e||e.preset==="eraser";
  if(e){
    $("color").value=e.color.toLowerCase();
    say("code",e.id);say("stage",e.stage||"绘制");$("jump").value=e.stage||"绘制";
    const tool=({flat:"平涂",pencil:"铅笔",taper:"尖锋",airbrush:"喷笔",eraser:"橡皮"})[e.preset];
    say("params",`${layer(e)}　/　${tool} ${e.diameter_px}px　/　${e.color}　/　${fmt(e.count)} 落点`);
    say("intent",e.intent||"");
  }else{
    say("code","");say("stage","此处没有测到单笔变化");say("params","请选择其他像素或直接输入笔号。");say("intent","");
  }
  $("prev").disabled=!e||e.number===1;$("next").disabled=!e||e.number===state.scene.all;
  for(const item of $("hits").children)item.classList.toggle("active",item.dataset.n===String(e?.number));
  updateMode(mode);
}

function hitList(hits){
  state.hits=hits;
  const {x,y,rgba,effects}=hits;
  say("position",`X ${x}　Y ${y}`);
  say("nHits",effects.length+" 笔");
  if(state.edge){
    const source=hits.radius?"尺度 "+hits.radius+" px · ":state.site?.axis?"指定":"自动";
    say("sample",`${source}方向 (${hits.axis.join(", ")})　${hits.sign>0?"亮":"暗"}　反差 ${hits.relief.toFixed(2)}`);
    say("details",hits.radius?
      "覆盖 "+fmt(hits.sampleCount)+" 个像素　·　原始三点反差 "+hits.rawRelief.toFixed(2)+"　·　列表按分析器尺度计算":
      "数值为本笔造成的反差变化　·　正数增强，负数削弱。测量基于成画。");
  }else{
    say("sample",`RGBA　${rgba.join("  ")}`);
    say("details",`成画中试撤 ${hits.tested} 笔　·　按单通道最大变化排序。零变化只代表当前像素。`);
  }
  $("point").setAttribute("aria-pressed",!state.edge);
  $("edge").setAttribute("aria-pressed",state.edge);
  const list=$("hits");
  list.replaceChildren();list.scrollTop=0;
  for(const hit of effects){
    const {e}=hit;
    const item=document.createElement("button");
    const sw=document.createElement("i"),n=document.createElement("em"),name=document.createElement("span"),v=document.createElement("b");
    sw.className="swatch";sw.style.background=e.color;
    n.textContent="#"+e.number;name.textContent=layer(e);
    v.textContent=state.edge?(hit.contrast>=0?"+":"")+hit.contrast.toFixed(2):"Δ "+hit.peak;
    item.dataset.n=e.number;
    item.title=e.id+"　ΔRGBA "+hit.delta.map(signed).join(", ")+(hits.radius?"　未平滑反差变化 "+hit.rawContrast.toFixed(2):"");
    item.append(sw,n,name,v);
    item.onclick=()=>selectStroke(e,state.mode==="try"?"final":state.mode);
    list.append(item);
  }
  if(!effects.length){
    const p=document.createElement("p");
    p.textContent="撤掉候选笔后，所测颜色没有变化。";list.append(p);
  }
}
async function inspectPoint(x,y,{edge=state.edge,site=null,pick=null,center=true,mode="final"}={}){
  const serial=++hitSerial;
  const {scene:s,gpu}=state;
  x=clamp(Math.floor(x),0,s.w-1);y=clamp(Math.floor(y),0,s.h-1);
  $("save").disabled=true;
  const c=await gpu.contributors(x,y);
  if(serial!==hitSerial)return;
  const detail=edge?await traceRelief(gpu,c,site):null;
  if(serial!==hitSerial)return;
  state.point=c;state.edge=!!detail;state.site=site;
  if(center){state.cx=x;state.cy=y}
  if(!site)$("sites").value="free";
  hitList(detail||c);
  selectStroke(pick||state.hits.effects[0]?.e||null,mode);
}
function locate(e,mode="after"){
  if(!e)return;
  const {scene:s}=state;
  const i=Math.floor((e.first+e.end)/2)*12;
  const [x,y]=e.count?[s.f32[i],s.f32[i+1]]:e.control_points[0];
  inspectPoint(x,y,{pick:e,mode,edge:false}).catch(fail);
}
function zoom(factor,pixel){
  const v=state.rect;
  state.zoom=clamp(state.zoom*factor,1,32);
  if(pixel&&v){
    const next=box();
    state.cx=v.x+pixel[0]*v.w+(.5-pixel[0])*next.w;
    state.cy=v.y+pixel[1]*v.h+(.5-pixel[1])*next.h;
  }else if(state.point){state.cx=state.point.x;state.cy=state.point.y}
  refresh();
}
function bind(){
  const {scene:s,meta}=state;
  const query=(x,y,opts)=>inspectPoint(x,y,opts).catch(fail);
  const fraction=(el,ev)=>{
    const b=el.getBoundingClientRect();
    return [(ev.clientX-b.left)/b.width,(ev.clientY-b.top)/b.height];
  };
  $("map").onclick=ev=>{
    const [a,b]=fraction($("map"),ev);
    query(a*s.w,b*s.h);
  };
  const v=$("viewport");
  v.onwheel=ev=>{ev.preventDefault();zoom(Math.exp(-clamp(ev.deltaY,-100,100)*.005),fraction(v,ev))};
  let drag=null;
  v.onpointerdown=ev=>{
    if(!state.rect||ev.button!==0)return;
    v.setPointerCapture(ev.pointerId);
    drag={x:ev.clientX,y:ev.clientY,r:state.rect,panned:false};
  };
  v.onpointermove=ev=>{
    if(!drag)return;
    const ax=ev.clientX-drag.x,ay=ev.clientY-drag.y,r=drag.r;
    if(Math.hypot(ax,ay)>3)drag.panned=true;
    if(drag.panned){
      state.cx=r.x+(.5-ax/v.clientWidth)*r.w;state.cy=r.y+(.5-ay/v.clientHeight)*r.h;
      refresh();
    }
  };
  v.onpointerup=ev=>{
    if(!drag)return;
    if(!drag.panned){
      const [a,b]=fraction(v,ev),r=state.rect;
      query(r.x+a*r.w,r.y+b*r.h,{center:false});
    }
    drag=null;
  };
  v.onpointercancel=()=>{drag=null};
  v.onkeydown=ev=>{
    if(!state.point)return;
    if(ev.code==="Space"){
      ev.preventDefault();if(!state.hold){state.hold=true;refresh()}return;
    }
    const d=({ArrowRight:[1,0],ArrowLeft:[-1,0],ArrowUp:[0,-1],ArrowDown:[0,1]})[ev.key];
    if(d){ev.preventDefault();query(state.point.x+d[0],state.point.y+d[1],{center:false})}
  };
  v.onkeyup=v.onblur=()=>{if(state.hold){state.hold=false;refresh()}};
  $("point").onclick=()=>query(state.point.x,state.point.y,{edge:false,site:state.site,center:false});
  $("edge").onclick=()=>query(state.point.x,state.point.y,{edge:true,site:state.site,center:false});
  $("more").onclick=()=>zoom(1.6);$("less").onclick=()=>zoom(1/1.6);
  $("magnification").onclick=()=>zoom(1/state.zoom);
  $("locate").onclick=()=>locate(state.selection,state.mode==="try"?"final":state.mode);
  modes.forEach(b=>b.onclick=()=>updateMode(b.dataset.mode));
  $("timeline").max=s.all;
  $("timeline").oninput=ev=>selectStroke(s.strokes[+ev.target.value-1],"after");
  $("timeline").onchange=ev=>locate(s.strokes[+ev.target.value-1]);
  $("prev").onclick=()=>locate(s.strokes[state.selection.number-2]);
  $("next").onclick=()=>locate(s.strokes[state.selection.number]);
  $("go").onsubmit=ev=>{
    ev.preventDefault();const value=$("number").value.trim();
    const e=s.strokes[Number(value)-1]||s.strokes.find(e=>e.id===value);
    if(e){locate(e);$("number").blur()}else{say("details","未找到这支笔，请输入有效笔号或完整 ID。")}
  };
  $("number").onfocus=ev=>ev.target.select();
  const chapters=new Map();
  for(const e of s.strokes){
    const title=e.stage||"绘制";
    if(chapters.has(title))continue;
    chapters.set(title,e);
    $("jump").append(option(title,title));
    const tick=document.createElement("i");
    tick.style.left=(e.number-1)/Math.max(1,s.all-1)*100+"%";$("tick").append(tick);
  }
  $("jump").onchange=ev=>locate(chapters.get(ev.target.value));
  $("sites").append(option("free","自由取点"),option("start","起始位置"));
  meta.sites.forEach((site,i)=>{
    const label=site.label||((site.polarity==="shadow"?"暗":"亮")+"　"+site.point.join(", "));
    $("sites").append(option(String(i),`检查点 ${String(i+1).padStart(2,"0")}　${label}`));
  });
  $("sites").onchange=ev=>{
    const id=ev.target.value;
    if(id==="free"){query(state.point.x,state.point.y,{edge:false});return}
    if(id==="start"){
      state.zoom=1;query(...meta.focus,{edge:false,site:{}});return
    }
    const site=meta.sites[+id];state.zoom=4;
    query(...site.point,{edge:true,site});
  };
  $("color").oninput=ev=>{
    const e=state.selection;
    if(!e)return;
    state.candidate=ev.target.value.toLowerCase()===e.color.toLowerCase()?null:ev.target.value;
    updateMode(state.candidate?"try":"final");
  };
  $("reset").onclick=()=>selectStroke(state.selection);
  $("export").onclick=()=>{
    const e=state.selection;
    if(!e)return;
    const op=state.mode==="try"?{op:"patch",id:e.id,values:{color:state.candidate}}:{op:"delete",id:e.id};
    download("plan-"+e.number+".json",[op]);
  };
  $("save").onclick=()=>{
    const {effects,...facts}=state.hits;
    const data={inputs:meta.stats.inputs,query:state.site?.id,reference:state.site?.reference,trial:state.measured,...facts,effects:effects.map(({e,...f})=>({
      id:e.id,stage:e.stage,layer:e.layer,number:e.number,intent:e.intent,...f
    }))};
    download(`evidence-${facts.x}-${facts.y}.json`,data);
  };
  $("about").onclick=()=>$("help").showModal();
  new ResizeObserver(()=>{mapSize();if(state.point)refresh()}).observe(v);
}
async function start(){
  $("placeholder").src=$("overview").src;
  const meta=JSON.parse(new TextDecoder().decode(await unpack("meta")));
  say("title",meta.title);
  document.title="画皮 · "+meta.title+" · 笔画溯源";
  say("counts",meta.size.join(" × ")+"　 /　"+fmt(meta.stats.strokes)+" 笔");
  if(!navigator.gpu)throw Error("未找到 WebGPU。");
  const adapter=await navigator.gpu.requestAdapter();
  if(!adapter)throw Error("没有可用的图形适配器。");
  const device=await adapter.requestDevice();
  device.lost.then(()=>fail(Error("图形设备断开，请刷新。")));
  say("status","正在索引落点");
  const scene=new Footprints(meta,await unpack("brushes"));
  const gpu=await WebPaint.open(scene,device);
  Object.assign(state,{meta,scene,gpu});
  say("technical",`全画 ${fmt(meta.stats.dabs)} 个笔尖落点，${scene.nLayers} 层。缩略导航来自原生 GPU，画布局部由浏览器重绘。色彩和舍入可能有偏差，正式验证以 CPU 版为准。`);
  bind();mapSize();$("sites").value="start";
  const params=new URLSearchParams(location.hash.slice(1));
  const index=Number(params.get("site"))-1;
  const site=meta.sites[index];
  if(site){
    $("sites").value=index;
    state.zoom=4;
    await inspectPoint(...site.point,{edge:true,site});
    const color=params.get("color");
    if(state.selection&&state.selection.preset!=="eraser"&&/^[0-9a-fA-F]{6}$/.test(color||"")){
      $("color").value="#"+color;
      $("color").dispatchEvent(new Event("input"));
    }
  }else await inspectPoint(...meta.focus,{site:{}});
  say("status","WebGPU 就绪");
}
start().catch(fail);
