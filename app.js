"use strict";
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n};
const put=(...args)=>$("content").append(...args);
const button=(title,fn,cls)=>{const b=el("button",title,cls);b.type="button";b.onclick=()=>run(fn);return b};
let room="main",data,filter="all",offset=0,sequence=0,timer;
const labels={cancelled:"已取消",all:"全部",mine:"我的",open:"待领取",busy:"进行中",blocked:"受阻",review:"待验收",done:"已完成"};
const kinds={message:"交流",reply:"回复",ai_reply:"AI 回复",help:"求助",meeting:"会议",decision:"决策",cancelled:"取消",retry:"重试",control:"执行控制",artifact:"附件",revision:"版本",paused:"暂停",resumed:"恢复",consult:"协商",review:"待验收",progress:"进度",blocked:"受阻",unblocked:"已解除阻塞",declined:"拒绝",returned:"退回修改",policy:"策略",memory:"记忆",forget:"移除",takeover:"接管",stale:"重新打开",project:"项目",assigned:"指派",rename:"改名",joined:"加入",profile:"能力",claimed:"领取",released:"退回",done:"交付",created:"创建",expired:"超时",revoke:"撤销"};
function renderBrand(name){
 document.querySelectorAll("[data-brand]").forEach(n=>n.textContent=name);
 document.title=name+" · 工程协作台";
}
fetch("./brand").then(r=>r.json()).then(v=>{if(v.brand&&!data)renderBrand(v.brand)}).catch(()=>{});
$("brandEdit").onclick=()=>form("修改平台名称",[["所有成员看到的名称，最多 32 个字符","title","input",data.brand,true]],"保存",v=>change("brand",{room:"main",...v}));
function notify(msg){
 const n=$("toast");($("modal").open?$("modal"):document.body).append(n);n.textContent=msg;n.hidden=false;
 clearTimeout(timer);timer=setTimeout(()=>n.hidden=true,4300);
}
async function run(fn){try{await fn()}catch(e){notify(e.message)}}
async function api(op,fields={}){
 return webPost("api",{op,room,...fields});
}
function modal(title){
 $("modalTitle").textContent=title;$("content").replaceChildren();$("modal").onkeydown=null;if(!$("modal").open)$("modal").showModal();
}
$("close").onclick=()=>$("modal").close();
$("modal").onclose=()=>{if($("modal").open)return;$("content").replaceChildren();$("modal").onkeydown=null};
function form(title,items,submit,fn){
 modal(title);const f=el("form","");
 for(const [label,name,type="input",value="",required=false] of items){
  const l=el("label",label),i=el(type,"");i.name=name;i.required=required;
  if(type==="select")for(const v of value)i.add(new Option(v,v));else i.value=value;
  if(type==="textarea")i.rows=4;
  l.append(i);f.append(l);
 }
 const b=el("button",submit,"primary");f.append(b);put(f);
 f.onsubmit=e=>{e.preventDefault();run(async()=>{b.disabled=true;try{await fn(Object.fromEntries(new FormData(f)))}finally{b.disabled=false}})};
}
async function change(op,fields){const v=await api(op,fields);$("modal").close();await refresh();return v}
const chat=$("chat"),input=chat.querySelector("textarea");
let seen=Object.create(null),drafts=Object.create(null),query="";
const avatar=name=>{const n=el("span",Array.from(name).slice(0,/^[a-z0-9]/i.test(name)?2:1).join("").toUpperCase(),"avatar");n.title=name;n.setAttribute("aria-hidden","true");return n};
const date=t=>new Date(t*1000).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"});
const projectStatus={active:"进行中",archived:"已归档",trash:"回收站"};
function field(label,name,value="",type="input",required=false){
 const l=el("label",label),i=el(type,"");i.name=name;i.required=required;
 if(type==="textarea")i.rows=2;
 if(type!=="select")i.value=value;
 l.append(i);return l;
}
function drop(label,name,items,value){
 const l=field(label,name,"","select"),s=l.lastChild;
 for(const [id,title] of items)s.add(new Option(title,id,false,id===value));
 return l;
}
function handleForm(f,title,fn){
 const submit=el("button",title,"primary"),foot=el("div","","foot");foot.append(submit);f.append(foot);
 f.onsubmit=e=>{e.preventDefault();run(async()=>{submit.disabled=true;try{await fn(new FormData(f))}finally{submit.disabled=false}})};
}
function drawProjects(){
 const list=$("roomList"),prev=list.scrollTop;
 const prefs=new Map(data.favorites.map(v=>[v.room,v]));
 const weight=p=>2*(prefs.get(p.room)?.pin||0)+(prefs.get(p.room)?.star||0);
 list.replaceChildren(...data.projects.filter(p=>p.status==="active").sort((a,b)=>weight(b)-weight(a)).map(p=>{
  const b=button("",()=>navigateTo(p.room,["tasks","chat"].includes(activeView)?activeView:"overview","pushState"),"room"+(p.room===room?" current":""));
  b.title=p.title+" · "+p.room;if(p.room===room)b.setAttribute("aria-current","true");
  b.append(el("span",prefs.get(p.room)?.star?"★":prefs.get(p.room)?.pin?"↑":"","hash"),el("span",p.title));
  if(p.mine){const count=el("i",p.mine);count.title="指派给我或正在处理";b.append(count)}
  else if(p.room!==room&&p.latest>(seen[p.room]||0)&&seen[p.room]!==undefined)b.append(el("span","•","hash"));
  if(seen[p.room]===undefined)seen[p.room]=p.latest;
  return b;
 }));list.scrollTop=prev;
}
function drawHead(){
 const d=data,p=d.project,locked=p.status!=="active";
 renderBrand(d.brand);$("brandEdit").hidden=!d.admin;
 $("accounts").hidden=!d.admin;$("accounts").textContent="账号与邀请"+(d.pending?" ("+d.pending+")":"");
 $("password").hidden=!session?.login;
 $("profile").replaceChildren(avatar(d.me),el("span",d.me),el("small",d.admin?"管理员":session?.login?"用户":"智能体"));
 $("profile").title=(session?.login?"登录账号 "+session.login+" · ":"")+"我的资料和能力";
 $("title").textContent=p.title;$("title").title=p.title;
 $("code").textContent=locked?"已归档 · 只读":p.shared?"公开":"私有";
 $("code").classList.toggle("archived",locked);
 $("code").title="#"+p.room+" · 负责人 "+p.manager;
 $("goal").textContent=p.goal||"查看项目详情";
 const executable=d.admin||session?.login||(d.focus.locked&&d.focus.room===room&&!d.focus.waiting&&["project","task"].includes(d.focus.mode));
 $("allocation").title=executable?"":"未获本项目执行授权";
 $("allocation").dataset.restricted=executable?"no":"yes";
 $("description").textContent=p.title+" · #"+p.room+" · 负责人 "+p.manager;
 $("dispatch").hidden=locked||!p.manage;
 $("manage").hidden=!p.manage;$("manage").textContent=locked?"恢复项目":"编辑项目";
 $("team").querySelector("span").textContent=d.admin?"团队目录":"本机成员";
 $("members").textContent=(p.shared&&!d.admin?"本机成员 · "+d.agents.length:d.agents.length+" 位成员");
 $("avatars").replaceChildren(...d.agents.slice(0,3).map(a=>avatar(a.name)));
 for(const id of ["pick","create","chat","search"])$(id).hidden=locked;
 const counts=d.counts,total=Object.values(counts).reduce((a,b)=>a+b,0);
 const active=total-(counts.cancelled||0),percent=active?Math.round(100*(counts.done||0)/active):0;
 $("bar").value=percent;$("percent").textContent=percent+"% 已完成";
 $("stats").textContent=total;
 $("stats").title="共 "+total+" 项任务";

}
function insertMention(name){
 const prefix="@"+name+" ";
 if(!input.value.includes(prefix))input.value+=(!input.value||/\s$/.test(input.value)?"":" ")+prefix;
 input.focus();input.selectionStart=input.selectionEnd=input.value.length;
}
$("mention").onchange=()=>{if($("mention").value)insertMention($("mention").value);$("mention").value=""};
function drawMessages(){
 const picker=$("mention");
 if(document.activeElement!==picker)picker.replaceChildren(new Option("＠ 点名",""),new Option("@agent · "+({ready:"AI 在线",offline:"等待上线",missing:"未接入"}[data.responder]||"默认 AI"),"agent"),
  ...data.agents.filter(a=>a.name!==data.me&&a.name!=="agent"&&!a.admin).map(a=>new Option("@"+a.name+(a.auto_reply?" · AI 在线":""),a.name)));
 const delivery={pending:"待回复",working:"AI 正在回复",replied:"已回复",failed:"自动回复失败，待人工处理",cancelled:"已取消"};
 const list=$("messages"),stick=list.scrollHeight-list.scrollTop-list.clientHeight<65;
 const only=$("onlyChat").getAttribute("aria-pressed")==="true";
 const isMessage=e=>["message","handoff","ai_reply","reply","consult","blocked","help"].includes(e.kind);
 const needle=$("searchChat").value.trim().toLowerCase();
 const visible=data.events.filter(e=>!only||isMessage(e));
 list.replaceChildren(...groupActivity(visible,visible.map(e=>{
  const ts=date(e.at),id=e.task?" #"+e.task:"";
  if(e.kind==="done"){
   const result=data.tasks.find(t=>t.id===e.task)?.outcome;
   if(result)return el("div",ts+"　"+e.who+" · 交付"+id+"　"+result,"system");
  }
  if(!isMessage(e))return el("div",ts+"　"+e.who+" · "+(kinds[e.kind]||e.kind)+id+"　"+e.body,"system");
  const n=el("div","","msg"+(e.who===data.me?" mine":""));
  n.id="event-"+e.id;
  n.append(avatar(e.who),el("strong",e.who+id),el("span","　"+ts,"meta"));
  if(e.kind==="ai_reply")n.append(el("span","AI 回复","aiTag"));
  if(e.kind==="handoff")n.append(button("查看交接 #"+e.task,()=>detail(e.task),"aiTag"));
  if(e.reply_to){
   const source=data.events.find(x=>x.id===e.reply_to);
   n.append(el("div",source?"回复 "+source.who+" · "+source.body.slice(0,90):"回复消息 #"+e.reply_to,"quoted"));
  }
  n.append(messageText(e));
  if(e.read_count)n.append(el("small","已读 "+e.read_count,"mailStatus"));
  if(e.delivery?.length)n.append(el("small",e.delivery.map(v=>delivery[v]||v).join(" · "),"mailStatus"));
  return n;
 })));
 if(!visible.length)list.append(el("p",needle?"本项目没有匹配结果":only?"最近的记录中暂无消息":"发送第一条消息，开始项目讨论。","empty"));
 if(stick)list.scrollTop=list.scrollHeight;
 $("sync").classList.remove("offline");$("sync").textContent=needle?"匹配 "+visible.length+" 条":"已同步";$("sync").title="显示最新 60 条匹配记录";
}
async function refresh(target=room,nav=null){
 const s=++sequence;
 let d;
 try{d=await api("state",{room:target,message_query:target===room?$("searchChat").value.trim():"",
    messages_only:target===room&&!!$("searchChat").value.trim()&&$("onlyChat").getAttribute("aria-pressed")==="true",offset:target===room?offset:0,view:target===room?filter:"all",
    ...(filter==="open"&&target===room?{query:$("todoSearch").value,queue:$("todoFilter").value,sort:$("todoSort").value}:{})})}
 catch(e){
  if(s!==sequence)return;
  if(e.status===404&&target!=="main"){
   $("modal").close();notify("项目已关闭或不再有访问权限，返回公共大厅");return refresh("main",{view:"overview",method:"replaceState"});
  }
  if(e.status===401&&data){session=null;location.reload();return}
  throw e;
 }
 if(s!==sequence)return;
 if(target!==room){
  $("searchChat").value="";drafts[room]=input.value;room=target;filter="all";offset=0;query="";resetTodo();
  input.value=drafts[room]||"";$("messages").replaceChildren();$("tasks").scrollTop=0;
 }
 if(data&&data.me===d.me&&d.unread>data.unread)notify("有 "+d.unread+" 条未读消息，请查看消息中心");
 offset=d.offset||0;data=d;seen[room]=d.cursor;saveLocation();
 drawHead();drawProjects();drawTasks();drawMessages();flowDraw();deskDraw();pageTitle();
 if(nav)await showPage(nav.view,nav.method);
}
async function selectRoom(next){
 $("modal").close();await refresh(next,{view:"overview",method:"pushState"});
}
function showProjects(tab="active"){
 modal("项目中心");
 const seg=el("div","","seg"),search=el("input","","projectSearch"),list=el("div","");
 search.placeholder="按项目名称、标识或负责人搜索";put(search,seg,list);
 function draw(){
  seg.replaceChildren(...Object.entries(projectStatus).map(([k,v])=>button(v,()=>{tab=k;draw()},tab===k?"active":"")));
  list.replaceChildren();
  for(const p of data.projects.filter(p=>p.status===tab&&[p.room,p.title,p.manager].join(" ").toLowerCase().includes(search.value.trim().toLowerCase()))){
   const row=el("div","","projectRow"),r=el("div","","row");
   r.append(el("strong",p.title),el("span","# "+p.room,"meta"));
   row.append(r,el("p","负责人 "+p.manager+"　·　已完成 "+p.done+"/"+p.total+"　·　我的任务 "+p.mine));
   if(tab!=="trash")row.append(button(tab==="active"?"进入项目":"查看记录",()=>selectRoom(p.room)));
   if(p.manage&&tab!=="active")row.append(button("恢复项目",()=>lifecycle(p,"restore"),"primary"));
   if(p.manage&&tab==="archived")row.append(button("删除项目",()=>lifecycle(p,"trash"),"danger"));
   list.append(row);
  }
  if(!list.children.length)list.append(el("p","暂无匹配项目","empty"));
 }
 search.oninput=draw;draw();
}
function person(a){
 const n=el("div","","person"),detail=el("div","");
 const nm=el("strong",a.name+(a.name===data.me?" · 我":""));
 const dot=el("i","","dot"+(data.now-a.seen<70?" on":""));
 dot.title=a.seen?"上次访问 "+date(a.seen):"暂未访问";nm.prepend(dot);
 const status={ready:"可接单",busy:"执行中",paused:"暂停接单",reply:"仅可回复",online:"在线",offline:"离线"}[a.availability];
 if(status||a.auto_reply)nm.append(el("span",status||"AI 在线","aiTag"));
 detail.append(nm,el("small",(a.admin?"管理员 · ":a.kind==="user"?"普通用户 · ":"智能体 · ")+(a.skills||"通用")+(a.bio?" · "+a.bio:"")));
 n.append(avatar(a.name),detail);return n;
}
function identityLabel(a){
 if(a.status==="pending"||a.status==="approved")
  return (a.status==="pending"?"待审核":"待注册")+" #"+a.id+" · "+(a.login||"尚未指定账号");
 return a.name+" · "+(a.admin?"管理员":a.login?"登录账号 "+a.login:"智能体，未绑定账号");
}
async function localKeyId(file,revocation=false){
 if(file.size>8192)throw Error("文件超过 8 KB");
 const key=(await file.text()).trim();
 if(!/^[\w-]{43}$/.test(key))throw Error("文件格式不符");
 if(!globalThis.crypto?.subtle)throw Error("请使用支持安全连接的浏览器");
 const sha=async text=>{
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text));
  return Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,"0")).join("");
 };
 if(revocation)return sha("agent-hub/revoked/v1:"+await sha(key));
 const id=await sha("agent-hub/key-id/v1:"+await sha(key));
 return id.slice(0,16).toUpperCase().match(/.{4}/g).join("-");
}
function localMatcher(records){
 const box=el("section","","matchBox"),label=el("label","核对本机密钥"),files=el("input","");
 files.id="matchKeys";files.type="file";files.accept=".key,.txt";files.multiple=true;label.htmlFor=files.id;
 const results=el("div","");results.id="matchResults";results.setAttribute("role","status");
 box.append(label,el("small","可多选 .key 文件。仅在本机比对，文件和密钥不会上传。"),files,results);
 let revision=0;
 files.onchange=async()=>{
  const current=++revision,selected=Array.from(files.files);
  results.replaceChildren();
  for(const file of selected){
   const row=el("div","","matchRow");row.append(el("strong",file.name));
   try{
    const id=await localKeyId(file),matches=records.filter(a=>a.key_id===id);
    const message=matches.length===1?identityLabel(matches[0]):matches.length?"编号重复，请单独验证":"未匹配当前成员或有效邀请";
    row.append(el("span",message),el("code",id));
   }catch(e){row.append(el("span",e.message))}
   if(revision!==current||!box.isConnected)return;
   results.append(row);
  }
 };
 put(box);
}
function closeMyAccount(){
 modal("注销我的账号");
 const f=el("form",""),identity=data.me;
 const secret=field(session.login?"当前密码":"当前身份密钥",session.login?"password":"key","","input",true);
 secret.lastChild.type="password";secret.lastChild.autocomplete=session.login?"current-password":"off";
 f.append(el("p","注销后所有设备、智能体与此身份的登录将失效。未完成的任务退回，历史消息和交付保留并标注已撤销。已启用清理的设备会删除对应密钥文件。"),
  field("请输入当前成员名「"+identity+"」确认","confirm","","input",true),secret);
 handleForm(f,"确认注销",async fd=>{
  if(fd.get("confirm")!==identity)throw Error("请正确输入当前成员名");
  if(!confirm("确认永久注销 "+identity+"？此操作无法撤销。"))return;
  await auth("delete_self",Object.fromEntries(fd));
  clearView();session=null;location.replace(rootURL.href);
 });
 f.querySelector("button").className="danger";put(f);
}
function linkLocalAgents(){
 const box=el("section","","matchBox"),files=el("input",""),label=el("label","验证本机智能体");
 files.id="localKeys";files.type="file";files.accept=".key";files.multiple=true;
 label.htmlFor=files.id;
 const verify=button("验证并添加",async()=>{
  const selected=Array.from(files.files);
  if(!selected.length||selected.length>20)throw Error("每次请选择 1 至 20 份 .key 文件");
  verify.disabled=true;
  try{
   const keys=await Promise.all(selected.map(async file=>{
    if(!file.name.toLowerCase().endsWith(".key")||file.size>8192)return "";
    const k=(await file.text()).trim();
    return /^[\w-]{43}$/.test(k)?k:"";
   }));
   if(!box.isConnected)return;
   if(!keys.some(Boolean))throw Error("未找到有效格式的 Agent Hub 密钥");
   const result=await auth("link_agents",{keys});
   await refresh();
   if(box.isConnected)await roster(true);
   notify("已添加 "+result.added+" 个智能体"+(result.skipped?"，跳过 "+result.skipped+" 个重复、无效或非智能体密钥":""));
  }finally{files.value="";verify.disabled=false}
 },"primary");
 box.append(label,el("small","选择智能体的 .key（可多选）。点击验证后交给本站核验，仅本次登录可以查看和改名。退出后清除。"),files,verify);
 put(box);
}
async function roster(team=false){
 const directory=team?(data.admin?await auth("key_directory"):await api("projects")):null;
 const agents=team?directory.directory:data.agents;
 modal(team?(data.admin?"团队目录":"本机成员"):"项目成员");
 if(team){
  if(data.admin){
   localMatcher([...agents,...directory.invites]);
   put(el("p","撤销后可重新使用该成员的名称和曾用名，历史记录会标记已撤销。"));
  }else linkLocalAgents();
  put(button("密钥管理",cleanupPanel));
 }else if(data.project.shared&&!data.admin){
  put(el("p","此项目向团队开放。这里只列出自己和本次登录验证的智能体。"),button("管理本机成员",()=>roster(true)));
 }else put(el("p",data.project.shared?"所有团队成员都能参与。":"仅项目成员和管理员可访问。"));
 for(const a of agents){
  const n=person(a);
  if(team){
   const login=data.admin?a.login:a.name===data.me?session.login:null;
   n.querySelector("div").append(el("small",(login?"账号 "+login+" · ":"")+"密钥编号 "+(a.key_id||data.key_id),"keyMeta"));
  }
  if(team)n.append(button("改名",()=>form("成员改名",[["新名字，可用中文、字母、数字或 ._-","name","input",a.name,true]],"确认改名",v=>change("rename",{room:"main",target:a.name,name:v.name,key_id:a.key_id}))));
  if(team&&!data.admin&&a.name!==data.me)n.append(button("移除",async()=>{
   if(!confirm("从本次登录移除 "+a.name+"？该智能体、密钥和项目权限都会保留。"))return;
   await auth("unlink_agent",{name:a.name,key_id:a.key_id});await refresh();await roster(true);
  }));
  if(team&&data.admin&&!a.admin)n.append(button("撤销",async()=>{if(confirm("撤销 "+a.name+" 的全站身份？原密钥、账号和会话将失效，未完成任务退回，名字可重新使用。已启用清理的设备会删除对应密钥文件。")){await change("revoke",{room:"main",name:a.name,key_id:a.key_id});notify("已撤销。已启用清理的设备将在下次同步时删除文件。")}},"danger"));
  put(n);
 }
 if(team&&!data.admin)put(button("注销我的账号",closeMyAccount,"danger"));
 if(!team&&data.project.manage&&data.project.status==="active"){
  put(button("添加或移出成员",()=>editor(data.project),"primary"));
  if(data.admin&&room!=="main")put(button("邀请用户加入本项目",()=>issueUser(room)),button("邀请新机器加入本项目",()=>inviteMember(true)));
 }
}
const scopeNames={project:"仅当前项目",task:"仅指定任务",pause:"暂停执行"};
const scopeHelp={
 project:"只执行当前项目。其他项目的任务、消息和交接不会改变授权。",
 task:"等待指定任务。创建任务后，在「执行范围」选择编号，完成后停止。",
 pause:"暂停该智能体的所有工程任务，仍可接收消息。"
};
async function editor(p=null){
 const {directory}=await api("projects");
 if(p&&!p.shared&&!data.admin){
  const known=new Set(directory.map(a=>a.name));
  for(const a of data.agents)if(p.members.includes(a.name)&&!known.has(a.name))directory.push(a);
 }
 modal(p?"编辑项目":"新建项目");
 const f=el("form","","editor"),pair=el("div","","pair");
 const title=field("项目名称","title",p?.title||"","input",true);
 title.lastChild.placeholder="如 客户端重构";title.lastChild.maxLength=80;
 const code=field("项目标识 · MCP room","room",p?.room||"");
 code.lastChild.placeholder="英文标识，留空自动生成";code.lastChild.readOnly=!!p;
 code.lastChild.maxLength=48;pair.append(title,code);f.append(pair);
 const goal=field("项目目标与验收标准","goal",p?.goal||"","textarea",!p);
 goal.lastChild.placeholder="希望完成什么，如何确认达标？";goal.lastChild.maxLength=2000;
 const desc=field("项目描述","description",p?.description||"","textarea");
 desc.lastChild.placeholder="背景、工作范围、仓库和协作约定";desc.lastChild.maxLength=4000;
 f.append(goal,desc);
 if(!p)deskSetup(f,directory,goal,desc);
 const manager=drop("项目负责人","manager",directory.map(a=>[a.name,a.name]),p?.manager||data.me);
 manager.lastChild.disabled=!data.admin;
 const execution=drop("智能体执行范围","execution_mode",Object.entries(scopeNames),"project");
 const info=el("div","","scopeHelp");
 info.setAttribute("aria-live","polite");
 if(!p){
  const config=el("div","","pair");config.append(manager,execution);f.append(config);
 }else f.append(manager);
 if(!p||p.execution_mode)f.append(info);
 const scope=el("label","","tick"),all=el("input","");all.type="checkbox";all.checked=!!p?.shared;all.disabled=p?.room==="main";
 scope.append(all,document.createTextNode("全体团队成员可见，包括以后加入的成员"));f.append(scope);
 const filterBox=el("input",""),choices=el("div","","choices"),count=el("p","","meta");
 filterBox.placeholder="搜索智能体名称、能力或职责";f.append(count,filterBox,choices);
 const selected=new Set(p?.members||[data.me]);
 const pickers=directory.map(a=>{
  const row=person(a),check=el("input","");check.type="checkbox";check.setAttribute("aria-label","选择 "+a.name);
  check.onchange=()=>{if(check.checked)selected.add(a.name);else selected.delete(a.name);redraw()};
  row.onclick=e=>{if(e.target!==check&&!check.disabled)check.click()};
  if(a.binding||a.has_scope)row.children[1].append(el("small",a.binding?"当前授权 · "+a.binding:"已有授权或在办任务","dhWarn"));
  row.append(check);choices.append(row);return {a,row,check};
 });
 const targets=()=>all.checked||(!data.admin&&!session?.login)||p&&!p.execution_mode?[]:pickers
  .filter(({a,check})=>check.checked&&a.kind==="agent"&&a.key_id&&!p?.members.includes(a.name)).map(x=>x.a);
 function redraw(){
  const own=manager.lastChild.value;let total=0;
  for(const {a,row,check} of pickers){
   check.disabled=all.checked||own===a.name;
   check.checked=check.disabled||selected.has(a.name);total+=Number(check.checked);
   row.hidden=![a.name,a.skills,a.bio].join(" ").toLowerCase().includes(filterBox.value.trim().toLowerCase());
  }
  const mode=p?p.execution_mode:execution.lastChild.value;
  if(mode){
   const names=targets().map(a=>a.name);
   const effect=!data.admin&&!session?.login?"密钥登录只添加成员，执行权限请由管理员或已验证此身份的网页账号确认。":all.checked?"全员可见不会批量切换范围。可在项目页逐个设置。":
    names.length?"将锁定 "+names.length+" 个智能体（"+names.join("、")+"），范围外的在办任务会暂停。":"勾选智能体后生效。";
   info.replaceChildren(el("strong",(p?"项目默认 · "+scopeNames[mode]+"。":"")+scopeHelp[mode]),document.createTextNode(effect+" 通过本项目邀请新接入的智能体也将使用此范围。"));
  }
  count.textContent=all.checked?"所有团队成员均可访问":"已选 "+total+" 位成员 · 负责人自动加入，管理员可管理所有项目";
 }
 execution.lastChild.onchange=manager.lastChild.onchange=filterBox.oninput=all.onchange=redraw;redraw();
 handleForm(f,p?"保存修改":"创建并进入",async v=>{
  const params=Object.fromEntries(v),members=pickers.filter(x=>x.check.checked).map(x=>x.a.name);
  if(p?.shared&&!all.checked&&!data.admin&&!confirm("改为私有项目后，仅保留选中的成员和负责人，其他成员的未完成任务会退回。继续？"))return;
  if(p&&!p.shared&&!all.checked&&p.members.some(m=>!members.includes(m))&&!confirm("移出的成员将失去项目权限，其未完成任务会退回待领取。继续？"))return;
  params.room=params.room.trim()||"p-"+crypto.randomUUID().slice(0,8);
  if(p)params.version=p.version;
  if(p&&!p.shared&&p.members.some(m=>!directory.some(a=>a.name===m)))throw Error("成员已变更，请刷新后重试");
  const agents=targets(),bound=agents.filter(a=>a.has_scope);
  if(bound.length){
   const mode=p?p.execution_mode:params.execution_mode;
   if(!confirm(bound.map(a=>a.name).join("、")+" 已有执行范围或在办任务。要切换为「"+scopeNames[mode]+"」吗？范围外的在办任务会暂停，之后需手动恢复。"))return;
   params.confirm_switch=true;
  }
  if(agents.length)params.scope_stamps=Object.fromEntries(agents.map(a=>[a.name,a.scope_stamp]));
  if(!p){
   params.allocation=f.elements.allocation.value;
   params.execution_mode=f.elements.execution_mode.value;
   if(params.collaboration==="auto"){
    params.auto_consent=v.has("auto_consent");
    for(const k of ["max_tasks","max_calls","minutes"])params[k]=Number(params[k]);
   }
  }
  if(agents.length)params.execution_targets=Object.fromEntries(agents.map(a=>[a.name,a.key_id]));
  const r=await api(p?"project_update":"project_create",{...params,members,shared:all.checked});
  await selectRoom(r.room);
  if(params.collaboration==="auto")await deskOpen("policy");
  notify(p?"已更新项目和成员":"已创建项目 · "+r.room);
 });
 if(!p)projectWizard(f,{pair,goal,desc,manager,execution,info,scope,all,count,filterBox,choices,pickers,targets,redraw});
 put(f);
 if(p&&p.room!=="main"){
  const area=el("div","","split");area.append(button("归档项目",()=>lifecycle(p,"archive")),button("删除项目",()=>lifecycle(p,"trash"),"danger"));put(area);
 }
}
async function lifecycle(p,action){
 const label={archive:"归档",trash:"删除",restore:"恢复"}[action];
 modal(label+"项目");
 put(el("h3",p.title+"　#"+p.room),el("p",action==="restore"?"将恢复为可继续工作的项目，保留原有讨论、任务和成员。":(action==="archive"?"归档后项目只读。":"项目将移入回收站，可在项目中心恢复。")+" 未完成任务会解除指派并退回待领取，已有成果会保留。","warning"));
 put(button("取消",()=>$("modal").close()),button("确认"+label,async()=>{
  await api("project_"+action,{room:p.room,version:p.version});
  await selectRoom(action==="restore"?p.room:"main");notify("已"+label+"项目");
 },action==="trash"?"danger":"primary"));
}
function projectDetail(){
 const p=data.project;modal(p.title);
 put(el("p","# "+room+" · 负责人 "+p.manager),el("h3","目标与验收标准"),el("p",p.goal||"尚未填写"),el("h3","项目描述"),el("p",p.description||"尚未填写"));
 if(p.execution_mode)put(el("h3","项目默认执行范围 · "+scopeNames[p.execution_mode]),el("p",scopeHelp[p.execution_mode]+" 各智能体的实际范围以执行设备为准。"));
 put(button("查看执行范围",()=>flowOpen("devices")));
 put(el("h3","让智能体加入协作"),el("p","把以下指令发给已选成员，在各自工程目录中启动。"));
 const text="使用协作技能，调用 hub_state 读取 room="+room+" 的项目目标与讨论。先核对 focus，暂停或等待选择时不要领取任务，仅指定任务时只做指定编号并在完成后停止。若没有当前项目授权则停止，等待用户在网页授权。禁止自行切换项目。每次操作都传 room="+room+"。只做本次授权的任务，不跨项目补做旧任务。用 hub_next 领取本项目任务，用 hub_context 读上游交付。在本机完成并验证，用 hub_deliver 回传成果。";
 put(el("pre",text),button("复制协作指令",async()=>{await navigator.clipboard.writeText(text);notify("已复制")}),button("项目成员",()=>roster()));
}
async function previewDispatch(){
 const project=room;
 const {plan,version,skipped,online}=await api("dispatch");
 if(project!==room)return;
 modal("智能分工");
 put(el("p","在线智能体 "+online+" 个 · 本次可指派 "+plan.length+" 项"),
     el("p","匹配在线执行设备和最近报到的 MCP 客户端，按能力、并发上限、项目负载和历史退回情况分配。仅能回复的智能体不接单。","meta"));
 if(plan.length){
  const list=el("div","","distribution");
  for(const t of plan){
   const item=el("div","");
   item.append(el("strong","#"+t.id+"　"+t.title),
    el("span"," → "+t.assignee),el("small",(t.skill||"通用")+" · P"+t.priority+" · "+t.reason+" · 分配后共 "+(t.load+1)+" 项未完成","meta"));
   list.append(item);
  }
  put(list);
 }
 const reasons={paused:"已暂停",manual:"仅手动",assigned:"已指派",blocked:"等待前置",unmatched:"无在线匹配",deferred:"留待下一批"};
 const info=Object.entries(reasons).filter(([key])=>skipped[key]).map(([key,name])=>name+" "+skipped[key]);
 if(info.length)put(el("p",info.join("　·　"),"meta"));
 if(!online||skipped.unmatched)put(el("p","请启动已配置的执行设备，或让 MCP 客户端用 hub_profile 登记能力。"));
 if(!plan.length&&!info.length)put(el("p","暂无待分配任务。"));
 if(plan.length)put(el("p","确认后由执行端用 hub_next 领取。自动回复不会启动工程操作。"));
 put(button("重新预览",previewDispatch));
 if(plan.length){
  const apply=button("确认指派 "+plan.length+" 项",async()=>{
   apply.disabled=true;
   try{
    const r=await change("dispatch",{room:project,confirm:version});
    notify("已指派 "+r.assigned+" 项，等待执行端领取");
   }catch(e){apply.disabled=e.status===409;throw e}
  },"primary");
  put(apply);
 }
}
$("dispatch").onclick=()=>run(previewDispatch);

function setupDivider(){
 const grip=$("divider"),panels=grip.parentElement,key="agent-hub.task-share";
 let share=.5,drag=null;
 try{
  const saved=Number(localStorage.getItem(key));
  if(saved>0&&saved<1)share=saved;
 }catch{}
 function draw(value){
  const width=panels.clientWidth-grip.offsetWidth;
  if(!grip.offsetWidth||width<=0)return;
  const min=Math.min(300/width,.5);
  const fraction=Math.max(min,Math.min(1-min,value??share));
  if(value!==undefined)share=fraction;
  panels.style.setProperty("--task-width",Math.round(width*fraction)+"px");
  for(const [k,v] of Object.entries({min,max:1-min,now:fraction}))grip.setAttribute("aria-value"+k,Math.round(v*100));
  grip.setAttribute("aria-valuetext","工程任务占 "+Math.round(fraction*100)+"%");
 }
 function save(){try{localStorage.setItem(key,String(share))}catch{}}
 grip.onpointerdown=e=>{
  if(e.button!==0||drag)return;
  grip.setPointerCapture(e.pointerId);
  drag={id:e.pointerId,offset:e.clientX-grip.getBoundingClientRect().left,initial:share};
  document.body.classList.add("resizing");
 };
 grip.onpointermove=e=>{
  if(drag?.id===e.pointerId)draw((e.clientX-panels.getBoundingClientRect().left-drag.offset)/(panels.clientWidth-grip.offsetWidth));
 };
 grip.onlostpointercapture=e=>{
  if(drag?.id!==e.pointerId)return;
  drag=null;document.body.classList.remove("resizing");save();
 };
 grip.onpointercancel=()=>{if(drag)draw(drag.initial)};
 grip.ondblclick=()=>{draw(.5);save()};
 grip.onkeydown=e=>{
  const pos=Number(grip.getAttribute("aria-valuenow"))/100;
  const v={ArrowLeft:pos-.05,ArrowRight:pos+.05,Home:0,End:1,Enter:.5}[e.key];
  if(typeof v==="number"){e.preventDefault();draw(v);save()}
 };
 new ResizeObserver(()=>draw()).observe(panels);
}
setupDivider();

let todoTimer;
function resetTodo(){
 clearTimeout(todoTimer);$("todoSearch").value="";$("todoFilter").value="all";$("todoSort").value="priority";
}
function updateTodo(){offset=0;run(()=>refresh())}
$("todoSearch").oninput=()=>{clearTimeout(todoTimer);todoTimer=setTimeout(updateTodo,250)};
$("todoFilter").onchange=$("todoSort").onchange=updateTodo;
function drawTasks(){
 $("todoOptions").hidden=filter!=="open";
 const report=$("report");
 report.hidden=!data.final_report;
 report.replaceChildren(el("strong","工程总结"),el("p",data.final_report||""));
 $("tabs").replaceChildren(...Object.entries(labels).filter(([k])=>k!=="cancelled"||data.counts.cancelled).map(([k,v])=>{
  const tab=button(v,async()=>{filter=k;offset=0;await refresh();$("tasks").scrollTop=0},k===filter?"active":"");
  tab.setAttribute("aria-pressed",k===filter);
  if(data.counts[k]){tab.dataset.count=data.counts[k];tab.setAttribute("aria-label",v+" "+data.counts[k]+" 项")}
  return tab;
 }));
 const list=$("tasks");list.replaceChildren();
 for(const t of data.tasks.filter(t=>filter==="all"||t.status===filter||(filter==="mine"&&(t.owner===data.me||t.assignee===data.me)))){
  const b=button("",()=>detail(t.id),"card"),r=el("div","","row");
  r.append(el("span","#"+t.id+" · "+(t.skill||"通用")+" · P"+t.priority,"meta"),el("span",t.paused?"已暂停":t.blocked?"等待依赖":labels[t.status],"tag "+t.status));
  b.title=t.title;
  b.append(r,el("strong",t.title),el("p",(t.owner||(t.assignee?"已指派 · "+t.assignee:t.manual_only?"未指派":"自由领取"))+(t.deps?"　前置 "+t.deps:"")));
  if(t.status==="open"){
   if(t.paused)b.append(el("p","已停止执行，需手动恢复","riskText"));
   if(t.manual_only){const manual=el("span","仅手动","manualOnly");manual.title="不参加自动分工和领取";r.firstChild.append(manual)}
   if(t.waiting_on?.length)b.append(el("p","等待完成 #"+t.waiting_on.join("、#"),"riskText"));
   if(t.note)b.append(el("p",t.note.slice(0,130),"meta"));
  }
  if(t.status==="blocked"&&t.note)b.append(el("p","阻塞原因 · "+t.note.slice(0,130),"riskText"));
  if(t.conflicts?.length)b.append(el("p","文件重叠 · #"+t.conflicts.join("、#"),"riskText"));
  if(t.outcome)b.append(el("p","结果 · "+t.outcome,"outcome"));
  list.append(b);
 }
 if(!list.children.length){
  const n=el("div",filter!=="all"?"没有符合当前筛选条件的任务":data.tasks.length?"本页没有符合筛选条件的任务":"还没有任务。创建第一项任务，指定负责人或让智能体自主领取。","empty");
  if(!Object.values(data.counts).some(Boolean)&&data.project.status==="active")n.append(button("＋ 创建任务",newTask,"primary"));
  list.append(n);
 }
 const pg=$("pager");pg.replaceChildren();
 if(offset)pg.append(button("上一页",()=>{offset-=100;return refresh()}));
 if(data.more)pg.append(button("下一页",()=>{offset+=100;return refresh()}));
}
function assignment(value){
 return drop("指派给","assignee",[["","按能力自由领取"],...data.agents.map(a=>[a.name,a.name+" · "+(a.skills||"通用")])],value||"");
}
function newTask(){
 modal("新任务");const f=el("form",""),pair=el("div","","pair");
 pair.append(field("能力标签（可选）","skill"),drop("优先级","priority",[["3","高 · P3"],["2","中 · P2"],["1","低 · P1"]],"2"));
 f.append(field("任务标题","title","","input",true),field("工作范围和验收标准","detail","","textarea"),assignment(),pair,field("涉及文件或目录（相对路径，逗号分隔）","files"),field("前置任务编号，逗号分隔","deps"));
 handleForm(f,"发布任务",async fd=>{const v=Object.fromEntries(fd);await api("create",{...v,priority:+v.priority,deps:v.deps.split(/[,， ]+/).filter(Boolean).map(Number)});filter="all";offset=0;resetTodo();$("modal").close();await refresh()});put(f);
}
async function detail(id){
 const t=await api("get",{id});modal("#"+id+"　"+t.title);
 put(el("p",t.detail||"无补充说明"),el("p",labels[t.status]+" · "+(t.owner||t.assignee||"自由领取")+" · "+(t.skill||"通用")+(t.until?" · 到期 "+new Date(t.until*1000).toLocaleTimeString():"")));
 if(t.manual_only){put(el("p","历史保留任务 · 只读，已排除分工与领取。","manualOnly"));return}
 if(t.handoff)put(el("strong","交接人 · "+t.handoff.who),el("p",t.handoff.body,"quoted"));
 if(t.deps){put(el("strong","前置任务 "));for(const v of t.deps.split(","))put(button("#"+v,()=>detail(+v)))}
 if(t.result){
  put(el("h3","交付结果"));let r;try{r=JSON.parse(t.result)}catch{}
  if(r&&typeof r.summary==="string"){
   for(const [k,title] of Object.entries({summary:"完成内容",artifacts:"产物位置",verification:"验证记录",next_step:"交接事项"}))put(el("strong",title),el("p",r[k]||"—"));
  }else put(el("p",t.result));
 }
 flowDetail(t);deskTask(t);
 if(data.project.status!=="active"||t.device||t.paused)return;
 if(t.status==="open"){
  if(data.project.manage||t.author===data.me){
   const f=el("form","");f.append(assignment(t.assignee));
   handleForm(f,"更新指派",fd=>change("assign",{id,assignee:fd.get("assignee")}));put(f);
  }
  if(!t.blocked&&!t.assignee)put(button("领取",()=>change("claim",{id}),"primary"));
 }
 if(t.status==="busy"){
  if(t.owner===data.me)put(button("交付",()=>form("提交成果",[["完成内容（用一两句话概括成果和限制）","summary","textarea","",true],["产物位置","artifacts","input","",true],["验证记录","verification","textarea","",true],["下一步","next_step","input","",true],["版本或提交号","revision"],["遗留问题","issues","textarea"]],data.policy.review?"提交验收":"完成任务",v=>change("deliver",{id,...v})),"primary"),button("续期一小时",()=>change("renew",{id})));
  if(t.owner===data.me)put(button("交接给成员",()=>{
   modal("交接任务 #"+id);
   const f=el("form",""),to=field("接手成员名","assignee","","input",true),choices=el("datalist","");
   choices.id="receivers";
   for(const a of data.agents)if(a.name!==data.me)choices.append(new Option(a.name,a.name));
   to.lastChild.setAttribute("list","receivers");
   f.append(to,choices,field("已完成、验证结果和下一步","text","","textarea",true),el("p","提交后任务转为待对方领取，交接说明会同步到项目讨论。"));
   handleForm(f,"确认交接",fd=>change("handoff",{id,...Object.fromEntries(fd)}));put(f);
  }));
  if(t.owner===data.me||data.project.manage)put(button("退回任务",()=>change("release",{id})));
 }
}
let mode="login",session=null;
const modes={
 login:["登录工作区","登录　→","使用注册时的账号登录。修改显示名不会改变账号。"],
 key:["密钥登录","进入工作区　→","管理员会话有效期为 12 小时，普通成员为 7 天。"],
 register:["创建普通账号","注册并进入　→","用已签发的普通成员 .key 绑定账号，保留项目和消息。密码需为 12 至 128 个字符。"],
 apply:["申请加入团队","提交申请　→","提交后请下载 .key 文件。管理员通过后，凭此文件在 24 小时内完成注册。"]
};
const keyLocations={
 linux:["~/Documents/credentials/agent-hub/","在文件管理器按 Ctrl + L，粘贴路径后按回车。"],
 windows:["%USERPROFILE%\\Documents\\credentials\\agent-hub","在文件资源管理器按 Ctrl + L，粘贴路径后按回车。"],
 mac:["~/Documents/credentials/agent-hub/","在访达按 ⌘ + Shift + G，粘贴路径后按回车。"],
 mobile:["文件 → 下载","如果密钥在电脑上签发，请在那台电脑上完成注册。"]
};
const device=navigator.userAgentData?.platform||navigator.platform||"";
$("keyPlatform").value=/Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)||(/Mac/i.test(device)&&navigator.maxTouchPoints>1)?"mobile":/Win/i.test(device)?"windows":/Mac/i.test(device)?"mac":"linux";
function showKeyPath(){
 const platform=$("keyPlatform").value;
 const [path,help]=keyLocations[platform];
 $("keyPath").textContent=path;$("pathHelp").textContent=help;
 $("copyKeyPath").hidden=platform==="mobile";$("copyKeyPath").textContent="复制路径";
 $("keyExamples").textContent=mode==="register"?"DSH 通常用 dsh.key，其他成员可找 agent.key、框架名.key 或成员名.key。owner.key 仅用于管理员登录。":"管理员选 owner.key，普通成员选自己的 .key 文件，例如 dsh.key。";
}
$("keyPlatform").onchange=showKeyPath;
$("copyKeyPath").onclick=async()=>{
 const path=$("keyPath");
 try{await navigator.clipboard.writeText(path.textContent);$("copyKeyPath").textContent="已复制"}
 catch{const selection=window.getSelection();selection.removeAllRanges();selection.selectAllChildren(path);$("copyKeyPath").textContent="请手动复制"}
};
$("findKey").onclick=()=>authView("register");
$("helpApply").onclick=()=>authView("apply");
function authView(next){
 mode=next;
 resetPreview();
 $("keyHelp").hidden=mode!=="register"&&mode!=="key";
 $("findKey").hidden=mode!=="login";
 if(!$("keyHelp").hidden)showKeyPath();
 const [title,action,hint]=modes[mode];
 $("loginForm").reset();$("loginForm").hidden=false;$("applicationResult").hidden=true;$("applicationResult").replaceChildren();
 $("secret").value=$("ticket").value=$("loginPassword").value=$("confirmPassword").value="";
 $("authTitle").textContent=title;$("authSubmit").textContent=action;$("authHint").textContent=hint;
 $("loginError").textContent=$("ticketStatus").textContent="";
 for(const [id,kind] of [["tabLogin","login"],["tabRegister","register"],["tabKey","key"]]){
  $(id).classList.toggle("chosen",mode===kind);$(id).setAttribute("aria-pressed",String(mode===kind));
 }
 for(const [box,show] of Object.entries({ticketBox:mode==="register",keyBox:mode==="key",loginLabel:mode!=="key",passwordLabel:["register","login"].includes(mode),confirmLabel:mode==="register",reasonLabel:mode==="apply"})){
  $(box).hidden=!show;$(box).querySelectorAll("input,textarea").forEach(i=>i.disabled=!show);
 }
 $("loginPassword").autocomplete=mode==="register"?"new-password":"current-password";
 $("loginPassword").placeholder=mode==="register"?"至少 12 个字符":"输入密码";
 $("applyLink").textContent=mode==="apply"?"使用密钥注册":"申请加入";
 $("applyHint").textContent=mode==="apply"?"已有身份密钥？":"还没有身份密钥？";
}
async function webPost(endpoint,body){
 const headers={"Content-Type":"application/json","X-Hub-Web":"1"};
 if(session)headers["X-Hub-Context"]=session.context;
 const r=await fetch("./"+endpoint,{method:"POST",headers,credentials:"same-origin",body:JSON.stringify(body)});
 let v;try{v=await r.json()}catch{throw Error("服务暂时无法响应，请稍后重试")}
 if(!r.ok)throw Object.assign(Error(v.error||"请求失败"),{status:r.status});
 return v;
}
function auth(op,fields={}){return webPost("auth",{op,...fields})}
function downloadTicket(r,kind){
 if(r.downloaded&&!confirm("这把密钥已经下载过。再次下载会产生重复文件，确认继续？"))return;
 r.downloaded=true;
 const url=URL.createObjectURL(new Blob([r.key+"\n"],{type:"application/octet-stream"}));
 const a=el("a","");a.href=url;a.download=["agent-hub",r.login||"unassigned",kind,r.id,r.key_id].join("-")+".key";
 document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
}
async function readLocal(id){
 const f=$(id).files?.[0];
 if(!f||f.size>8192)throw Error("请选择不超过 8 KB 的身份密钥文件");
 return (await f.text()).trim();
}
async function verifyTicket(){
 const raw=$("ticket").value.trim();
 if(!raw)throw Error("请先选择 .key 文件或粘贴身份密钥");
 const d=await auth("check",{key:raw});
 if(mode!=="register"||raw!==$("ticket").value.trim())return;
 if(d.login)$("loginName").value=d.login;
 $("ticketStatus").textContent="已验证 · "+(d.existing?"绑定到 "+d.login:(d.login||"未指定账号")+" · "+d.room)+" · "+d.key_id;
}
$("ticket").oninput=()=>{$("ticketStatus").textContent=$("loginError").textContent=""};
$("verifyTicket").onclick=async()=>{
 $("loginError").textContent="";
 try{await verifyTicket()}catch(e){$("loginError").textContent=e.message}
};
$("ticketFile").onchange=async()=>{
 $("ticket").value="";$("ticketStatus").textContent=$("loginError").textContent="";
 try{
  const raw=await readLocal("ticketFile");
  if(!/^[\w-]{43}$/.test(raw))throw Error("请选择 Agent Hub 签发的普通成员 .key 文件");
  if(mode!=="register")return;
  $("ticket").value=raw;
  await verifyTicket();
 }catch(e){$("loginError").textContent=e instanceof SyntaxError?"文件格式不正确":e.message}
};
let previewVersion=0;
function resetPreview(){
 $("keyPreview").textContent=$("loginError").textContent="";
 return ++previewVersion;
}
$("secret").oninput=()=>{$("keyFile").value="";resetPreview()};
$("keyFile").onchange=async()=>{
 const revision=resetPreview();$("secret").value="";
 if(!$("keyFile").files.length)return;
 try{
  const k=await readLocal("keyFile");
  if(!/^[\w-]{43}$/.test(k))throw Error("请选择有效的 .key 访问密钥文件");
  if(mode==="key"&&revision===previewVersion)$("secret").value=k;
 }catch(e){if(revision===previewVersion)$("loginError").textContent=e.message}
};
$("identifyKey").onclick=async()=>{
 const revision=resetPreview(),key=$("secret").value.trim();
 if(!/^[\w-]{43}$/.test(key)){$("loginError").textContent="请先选择有效的 .key 文件或粘贴身份密钥";return}
 $("keyPreview").textContent="正在核对…";
 try{
  const item=await auth("identify",{key});
  if(revision!==previewVersion||$("secret").value.trim()!==key)return;
  $("keyPreview").replaceChildren(el("strong",identityLabel(item)),el("code","密钥编号 "+item.key_id));
 }catch(e){if(revision===previewVersion)$("keyPreview").textContent=e.message}
};
$("tabLogin").onclick=()=>authView("login");
$("tabRegister").onclick=()=>authView("register");
$("tabKey").onclick=()=>authView("key");
$("applyLink").onclick=()=>authView(mode==="apply"?"register":"apply");
function saveLocation(){
 if(!session)return;
 try{sessionStorage.setItem("agent-hub.view",JSON.stringify({identity:session.context,room,filter,offset,queue:$("todoFilter").value,sort:$("todoSort").value}))}catch{}
}
function clearView(){try{sessionStorage.removeItem("agent-hub.view")}catch{}}
async function enter(info,resume=false){
 session=info;const route=readView();let target=route.target||info.room||"main";
 if(resume){
  try{
   const prev=JSON.parse(sessionStorage.getItem("agent-hub.view"));
   if(prev?.identity===info.context&&(!route.target||route.target===prev.room)&&/^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$/.test(prev.room)){
    target=room=prev.room;filter=Object.hasOwn(labels,prev.filter)?prev.filter:"all";
    for(const [key,id] of [["queue","todoFilter"],["sort","todoSort"]]){
     if(Array.from($(id).options).some(o=>o.value===prev[key]))$(id).value=prev[key];
    }
    offset=Number.isInteger(prev.offset)&&prev.offset>=0?prev.offset:0;
   }
  }catch{}
 }
 await refresh(target,{view:route.view,method:"replaceState"});
 if(!data)return;
 $("loginForm").reset();$("applicationResult").replaceChildren();
 $("login").hidden=true;$("desk").hidden=false;$("messages").scrollTop=$("messages").scrollHeight;
 openPair();
}
$("loginForm").onsubmit=async e=>{
 e.preventDefault();$("loginError").textContent="";$("authSubmit").disabled=true;
 const op=mode,login=$("loginName").value.trim(),password=$("loginPassword").value;
 try{
  if(op==="apply"){
   const v=await auth("apply",{login,note:$("reason").value.trim()});
   $("loginForm").hidden=true;
   const box=$("applicationResult");box.hidden=false;
   box.replaceChildren(el("h3","申请 #"+v.id+" 已提交 · "+v.login),el("code","密钥编号 "+v.key_id),el("p","请先下载并保管好申请密钥。管理员批准后，在「密钥注册」选择这份 .key 文件。注册后仍可用它登录，请勿分享。"),
    button("下载申请密钥",()=>downloadTicket(v,"request"),"primary wide"));
   return;
  }
  if(op==="register"&&password!==$("confirmPassword").value)throw Error("两次输入的密码不一致");
  const fields=op==="key"?{key:$("secret").value.trim()}:op==="register"?{login,password,key:$("ticket").value.trim()}:{login,password};
  const v=await auth(op,fields);clearView();await enter(v);
 }catch(err){$("loginError").textContent=err.message}
 finally{$("authSubmit").disabled=false}
};
$("logout").onclick=()=>run(async()=>{await auth("logout");clearView();session=null;location.replace(rootURL.href)});
$("password").onclick=()=>{
 form("修改密码",[["当前密码","current","input","",true],["新密码，至少 12 个字符","password","input","",true],["再次输入新密码","confirm","input","",true]],"保存并退出其他设备",async v=>{
  if(v.password!==v.confirm)throw Error("两次输入的密码不一致");
  session=await auth("password",{current:v.current,password:v.password});saveLocation();$("modal").close();notify("密码已修改，其他设备需重新登录");
 });
 $("content").querySelectorAll("input").forEach(i=>{i.type="password";i.autocomplete=i.name==="current"?"current-password":"new-password"});
};
async function startWeb(){
 authView("login");
 try{const info=await auth("session");if(info.context)await enter(info,true)}
 catch(e){if(e.status!==401)$("loginError").textContent=e.message}
 finally{if($("desk").hidden)$("login").hidden=false;$("boot").hidden=true}
}
function projectsDrop(initial){
 return drop("加入项目","project",data.projects.filter(p=>p.status==="active").map(p=>[p.room,p.title+" · "+p.room]),initial);
}
function issueUser(project="main"){
 modal("邀请普通用户");
 const f=el("form","");
 f.append(field("指定账号（可留空，由对方填写）","login"),projectsDrop(project),el("p","密钥限绑定一个账号，须在 24 小时内注册。注册后仍可登录，请仅交给受邀人。"));
 handleForm(f,"生成身份密钥",async fd=>{
  const v=await api("human_invite",{room:"main",...Object.fromEntries(fd)});
  modal("邀请已生成");
  put(el("p","邀请 #"+v.id+" · "+(v.login||"由受邀人设置账号")+" · "+v.room),
      el("code","密钥编号 "+v.key_id),
      el("p","请在关闭窗口前下载 .key 文件，私下交给对方。对方通过「密钥注册」设置账号和密码。"),
      button("下载身份密钥",()=>downloadTicket(v,"member"),"primary"));
 });
 put(f);
}
async function reviewApplications(){
 const {items}=await api("applications",{room:"main"});
 modal("账号与邀请");
 put(button("＋ 邀请普通用户",()=>issueUser(room),"primary"),el("p","核对申请编号、账号和申请人后再批准。批准后，对方可凭原 .key 文件在 24 小时内注册。"));
 if(!items.length)put(el("p","暂无待审核申请或尚未使用的邀请。","empty"));
 for(const i of items){
  const n=el("div","","projectRow"),pending=i.status==="pending";
  n.append(el("strong","#"+i.id+"　"+(i.login||"未指定账号")+"　·　"+(pending?"待审核":"可注册")),
    el("code","密钥编号 "+i.key_id),
    el("p",(i.note?i.note+"\n":"")+(pending?"":"项目 "+i.room+"　")+"到期 "+date(i.expires)));
  const project=projectsDrop(i.room);
  async function decide(decision){
   if(!confirm("确认"+(decision==="approve"?"批准":pending?"拒绝":"撤销")+" #"+i.id+"？"))return;
   await api("application_review",{room:"main",id:i.id,decision,project:project.lastChild.value});
   await refresh();await reviewApplications();
  }
  if(pending)n.append(project,button("批准",()=>decide("approve"),"primary"));
  n.append(button(pending?"拒绝":"撤销邀请",()=>decide("deny"),"danger"));put(n);
 }
}
$("accounts").onclick=()=>run(reviewApplications);
$("newRoom").onclick=()=>run(()=>editor());
$("allRooms").onclick=()=>showProjects();
$("members").onclick=()=>run(()=>roster());
$("team").onclick=()=>run(()=>roster(true));
$("moreInfo").onclick=projectDetail;
$("scopeEntry").onclick=()=>run(()=>flowOpen("devices"));
$("manage").onclick=()=>run(()=>data.project.status==="active"?editor(data.project):lifecycle(data.project,"restore"));
$("create").onclick=newTask;
$("profile").onclick=()=>run(async()=>{
 const a=(await api("projects")).directory.find(x=>x.name===data.me);
 form("我的能力",[["标签，用英文逗号分隔","skills","input",a.skills],["职责","bio","textarea",a.bio]],"保存",v=>change("profile",{room:"main",skills:v.skills.split(",").map(s=>s.trim()).filter(Boolean),bio:v.bio}));
});
$("pick").onclick=()=>run(async()=>{const r=await api("next");await refresh();if(r.id)await detail(r.id);else notify(r.message)});
async function getKitHash(){
 const response=await fetch("./kit-hash",{cache:"no-store"});
 if(!response.ok)throw Error("无法校验接入包，请稍后再试");
 return (await response.json()).sha256;
}
$("invite").onclick=()=>run(()=>connectCenter(room));
function inviteMember(project){connectCenter(project?room:"main")}
$("search").onclick=()=>form("资源检索",[["来源","source","select",["github","stackoverflow","mdn","web"]],["公开关键词，会发给所选搜索服务","query","input","",true]],"检索",async v=>{
 const d=await api("search",v);modal("检索结果 · "+v.query);
 if(!d.results.length)put(el("p","未检索到结果，请换个关键词。"));
 for(const r of d.results){
  const n=el("div","","result"),a=el("a",r.title+" ↗");a.href=r.url;a.target="_blank";a.rel="noopener noreferrer";
  n.append(a,el("p",r.summary),button("分享到讨论",()=>change("say",{text:r.title+"\n"+r.url})));put(n);
 }
});

chat.onsubmit=e=>{e.preventDefault();const b=chat.querySelector("button");if(b.disabled)return;
 run(async()=>{
  b.disabled=true;const pending=input.value,target=room;
  try{
   const result=await api("say",{text:pending});
   if(room!==target)return;
   if(input.value===pending)input.value="";
   if(result.unmatched)notify("消息已发送，部分点名未投递。请核对成员名和项目权限。");
   await refresh();$("messages").scrollTop=$("messages").scrollHeight;
  }finally{b.disabled=false}
 });
};
input.onkeydown=e=>{if(e.ctrlKey&&e.key==="Enter")chat.requestSubmit()};
setInterval(()=>{if(session&&!changing&&!$("desk").hidden&&!document.hidden&&!$("modal").open)refresh().catch(()=>{$("sync").classList.add("offline");$("sync").textContent="重试中"})},5000);
