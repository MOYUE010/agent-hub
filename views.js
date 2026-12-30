"use strict";
// Routes live under the server-supplied base. A page switch never changes execution scope.
const viewPaths={archive:"archive",members:"members",memory:"memory",overview:"",tasks:"tasks",chat:"chat",settings:"settings",home:"dashboard",mine:"mine",agents:"agents",mail:"inbox",files:"files",board:"board",time:"timeline",talk:"meetings",usage:"usage",log:"log",policy:"policy"};
const viewNames={overview:"概览",tasks:"工程任务",chat:"项目讨论",settings:"设置",...deskTabs};
const rootURL=new URL(document.baseURI);
function readView(){
 const name=location.pathname.slice(rootURL.pathname.length).replace(/\/$/,"");
 const target=new URL(location.href).searchParams.get("room");
 return {view:Object.keys(viewPaths).find(k=>viewPaths[k]===name)||"overview",
         target:/^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$/.test(target||"")?target:null};
}
let activeView="overview",shownRoom=null,changing=false;
function viewURL(view,project=room){
 const url=new URL(viewPaths[view]?viewPaths[view]+"/":"./",rootURL);
 if(project!=="main")url.searchParams.set("room",project);
 return url;
}
function pageTitle(){document.title=viewNames[activeView]+" · "+data.project.title+" · "+data.brand}
function showPage(view,method="pushState",focusId=null){
 const roomChanged=shownRoom!==room;
 const oldPage=activeView;
 shownRoom=room;activeView=view;
 $("modal").close();setRail(false);$("allocation").open=false;
 const url=viewURL(view);
 history[location.href===url.href?"replaceState":method]({room}, "", url);
 document.querySelectorAll("[data-view]").forEach(link=>{
  link.href=viewURL(link.dataset.view);
  if(view===link.dataset.view)link.setAttribute("aria-current","page");else link.removeAttribute("aria-current");
 });
 pageTitle();
 $("desk").dataset.page=view;
 const panes=$("divider").parentElement,wide=["overview","tasks","chat"].includes(view);
 panes.hidden=!wide;
 $("taskPane").hidden=view==="chat";
 $("chatPane").hidden=view==="tasks";
 $("divider").hidden=view!=="overview";
 $("settingsPage").hidden=view!=="settings";
 $("deskPage").hidden=!Object.hasOwn(deskTabs,view);
 $("deskPage").replaceChildren();
 if(roomChanged||oldPage!==view){
  $("deskPage").scrollTop=$("settingsPage").scrollTop=0;
  if(roomChanged||oldPage!=="overview"&&oldPage!=="chat")$("messages").scrollTop=$("messages").scrollHeight;
  window.scrollTo(0,0);
 }
 if(!$("deskPage").hidden)return renderDesk(view,focusId);
}
async function navigateTo(target,view,method){
 const changingRoom=changing;
 const mark=++navigationId;
 changing=true;
 try{
  if(target!==room)await refresh(target,{view,method});
  else {
   if(changingRoom)++sequence;
   await showPage(view,method);
  }
 }finally{if(mark===navigationId)changing=false}
}
let navigationId=0;
window.addEventListener("popstate",e=>{
 if(!session||!data){location.reload();return}
 const {view,target}=readView();
 run(()=>navigateTo(target||e.state?.room||"main",view,"replaceState"));
});
document.querySelectorAll("[data-view]").forEach(a=>a.onclick=e=>{
 if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||e.button)return;
 e.preventDefault();run(()=>navigateTo(room,a.dataset.view,"pushState"));
});
const narrow=matchMedia("(max-width:980px)");
function setRail(open){
 const drawer=narrow.matches&&open;
 $("desk").classList.toggle("drawer",drawer);
 $("showNav").setAttribute("aria-expanded",drawer);
 $("scrim").hidden=!drawer;
 $("rail").inert=narrow.matches&&!drawer;
 document.querySelector("main").inert=drawer;
 if(drawer)$("closeNav").focus();
}
narrow.onchange=()=>setRail(false);setRail(false);
$("showNav").onclick=()=>setRail(true);
$("scrim").onclick=$("closeNav").onclick=()=>{setRail(false);$("showNav").focus()};
$("rail").addEventListener("click",e=>{if(e.target.closest("a,button"))setRail(false)});
document.addEventListener("keydown",e=>{
 if(e.key==="Escape"){
  if($("desk").classList.contains("drawer"))$("closeNav").click();
  $("allocation").open=false;
 }
});
document.addEventListener("click",e=>{if(!e.target.closest("#allocation summary"))$("allocation").open=false});
$("onlyChat").onclick=()=>{
 const b=$("onlyChat");
 b.setAttribute("aria-pressed",b.getAttribute("aria-pressed")!=="true");
 if($("searchChat").value.trim())$("searchChat").oninput();else drawMessages();$("messages").scrollTop=$("messages").scrollHeight;
};
const expandedMessages=new Set();
function messageText(e){
 const p=el("p",e.body),key=room+"/"+e.id;
 if(e.body.length<=180&&e.body.split("\n").length<=4)return p;
 const block=el("div","","longText");
 const toggle=button("",()=>{if(expandedMessages.has(key))expandedMessages.delete(key);else expandedMessages.add(key);update()});
 function update(){
  const full=expandedMessages.has(key);
  p.classList.toggle("clamped",!full);
  toggle.textContent=full?"收起":"展开全文";toggle.setAttribute("aria-expanded",full);
 }
 update();block.append(p,toggle);return block;
}
const glyphs={
 grid:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
 check:"M20 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h10M8 11l4 4 9-11",
 inbox:"M3 13l3-9h12l3 9v7H3zM3 13h5l2 3h4l2-3h5",
 bot:"M12 3v4M5 7h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V9q0-2 2-2M8 12v3m8-3v3",
 file:"M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4",
 team:"M3 20v-2a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v2M9 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M16 4a3 3 0 0 1 0 6m1 3q4 1 4 7",
 plug:"M14 4v4m-5-4v4M5 8h14M7 8v5a5 5 0 0 0 10 0V8M12 18v4",
 settings:"M12 2l9 5v10l-9 5-9-5V7zM12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8",
 out:"M11 4H4v16h7M10 12h11l-4-4m4 4-4 4",
 plus:"M5 12h14M12 5v14",menu:"M3 5h18M3 12h18M3 19h18",close:"M5 5l14 14M5 19 19 5",
 board:"M3 4h18v16H3zM9 4v16m6-16v16"
};
document.querySelectorAll("[data-icon]").forEach(n=>{
 const svg=document.createElementNS("http://www.w3.org/2000/svg","svg"),path=document.createElementNS(svg.namespaceURI,"path");
 svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
 path.setAttribute("d",glyphs[n.dataset.icon]);svg.append(path);n.prepend(svg);
});
// Group consecutive routine notices. Keep deliveries, handoffs and alerts visible.
const activityKinds=new Set(["project","created","assigned","claimed","joined","rename","policy","profile","released","memory","revision","artifact"]);
function groupActivity(events,nodes){
 const result=[];
 for(let i=0;i<nodes.length;){
  let end=i;
  while(end<nodes.length&&activityKinds.has(events[end].kind))end++;
  if(end-i<3){result.push(nodes[i++]);continue}
  const block=el("details","","activity"),key="activity/"+room+"/"+events[i].id;
  block.open=expandedMessages.has(key);
  block.ontoggle=()=>{if(block.open)expandedMessages.add(key);else expandedMessages.delete(key)};
  block.append(el("summary",date(events[end-1].at)+"　"+(end-i)+" 条项目动态"),...nodes.slice(i,end));
  result.push(block);i=end;
 }
 return result;
}

function runStatus(){
 const r=data.collaboration,box=document.querySelector(".runStatus");
 if(!r||!box)return;
 const ready=document.querySelector(".runReady");
 if(ready){
  const has=(a,skill)=>a.devices?.some(d=>d.coordinator&&d.mode==="ready"&&d.action==="run"&&data.now-d.seen<65&&d.skills.includes(skill));
  const lead=data.agents.find(a=>a.name===r.lead);
  const n=data.agents.filter(a=>has(a,"review")).length;
  ready.textContent="设备心跳　主控 "+(lead&&(has(lead,"planner")||has(lead,"planning"))?"已连接":"待连接")+" · 复核身份 "+n+" / 需 2 个";
 }
 box.textContent=((data.coordination.paused&&["plan","work"].includes(r.phase))?"已暂停 · ":"")+({armed:"等待启动",plan:"主控规划中",work:"执行与复核",stopped:"已停止",finished:"已休眠"}[r.phase]||"")+" · 最多 "+r.max_tasks+" 项 · 调用 "+r.used+"/"+r.max_calls+" 次 · "+(r.until?"截止 "+date(r.until):"时限 "+r.minutes+" 分钟")+"　"+r.note;
}
let pairMatch=location.hash.match(/^#pair=([a-f0-9]{64})$/);
function openPair(){
 if(!pairMatch||!data)return;
 const challenge=pairMatch[1];pairMatch=null;
 if(!data.admin){notify("设备配对需管理员登录。请切换账号后重新扫码。");return}
 modal("授权新电脑");
 const f=el("form","");
 const roomSelect=drop("加入项目","room",[["","请选择项目"],...data.projects.filter(p=>p.status==="active").map(p=>[p.room,p.title+" · #"+p.room])],"");
 roomSelect.lastChild.required=true;
 const status=deskHint("");
 roomSelect.lastChild.onchange=()=>{
  const p=data.projects.find(x=>x.room===roomSelect.lastChild.value);
  status.textContent=p?"执行范围 · "+(scopeNames[p.execution_mode]||"未授权，仅加入项目"):"";
 };
 f.append(el("strong","电脑核对码　"+challenge.slice(0,8).toUpperCase()),el("p","仅批准你正在操作的电脑。确认后会为该电脑签发独立的智能体身份。"),
  field("新智能体名称","name","","input",true),roomSelect,status,deskTick("verified","我已核对电脑上的配对码"));
 handleForm(f,"批准配对",async v=>{
  if(!v.has("verified"))throw Error("请先核对电脑上的配对码");
  await api("pair_approve",{challenge,room:v.get("room"),name:v.get("name")});
  $("modal").close();notify("已批准，请在电脑上查看连接结果");
 });put(f);
}
let searchDelay;
$("searchChat").oninput=()=>{
 clearTimeout(searchDelay);
 searchDelay=setTimeout(()=>run(async()=>{await refresh();$("messages").scrollTop=$("messages").scrollHeight}),250);
};
$("fullChat").onclick=()=>run(async()=>{
 if(document.fullscreenElement)await document.exitFullscreen();
 else if($("chatPane").requestFullscreen)await $("chatPane").requestFullscreen();
 else await showPage("chat");
});
document.addEventListener("fullscreenchange",()=>{$("fullChat").textContent=document.fullscreenElement?"退出":"全屏"});
startWeb();
