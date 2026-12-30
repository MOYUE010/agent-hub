"use strict";
const distribution={free:"自由领取",manual:"手动指派",lead:"主控分配",smart:"智能匹配"};
const deskTabs={members:"项目成员",memory:"项目记忆",archive:"归档项目",home:"工作台",mine:"我的待办",agents:"智能体控制台",mail:"消息中心",board:"任务看板",time:"甘特图",talk:"工程会议",files:"工程成果",usage:"用量",log:"操作记录",policy:"项目设置"};
const deskBox=(cls,...nodes)=>{const n=el("div","",cls);n.append(...nodes);return n};
const deskRow=(...nodes)=>deskBox("dhRow",...nodes);
const deskCard=(...nodes)=>deskBox("dhCard",...nodes);
const deskHint=text=>el("small",text,"dhHint");
const deskTick=(name,title,checked=false)=>{
 const n=el("label","","tick"),c=el("input","");c.type="checkbox";c.name=name;c.checked=checked;n.append(c,document.createTextNode(title));return n;
};
function deskDraw(){
 for(const [id,num] of [["myTasks",data.projects.reduce((a,p)=>a+(p.mine||0),0)],["mailbox",data.unread],["settingsLink",data.admin&&data.pending]]){
  const badge=$(id).querySelector("i");badge.hidden=!num;badge.textContent=num||"";
 }
 const c=data.coordination;
 runStatus();
 if(data.collaboration?.mode==="auto")$("create").hidden=true;
 $("projectPolicy").textContent="分工设置 · "+(c.paused?"已暂停":distribution[c.mode])+(data.overdue?" · "+data.overdue+" 项交接超时":"");
 $("projectPolicy").classList.toggle("dhWarn",!!(c.paused||data.overdue));
 $("projectAlert").hidden=!(c.paused||data.overdue);
 $("projectAlert").textContent=c.paused?"项目已暂停":data.overdue+" 项交接超时";
 $("projectAlert").onclick=()=>run(()=>deskOpen(c.paused?"policy":"mine"));
 $("allocation").hidden=data.project.status!=="active"||$("allocation").dataset.restricted==="yes";
 $("pick").disabled=!!c.paused||data.collaboration?.mode==="auto";
 $("dispatch").hidden=data.collaboration?.mode==="auto"||data.project.status!=="active"||(!data.project.manage&&data.me!==c.lead)||c.mode==="manual"||!!c.paused;
}
function deskSetup(f,directory,goal,desc){
 const templates={software:["软件工程","交付可运行的版本、测试记录和部署说明。","需求评审 → 接口约定 → 并行实现 → 联调测试 → 独立验收"],
  report:["调研报告","形成可核查的结论，保留资料链接与适用范围。","问题拆解 → 资料收集 → 交叉核对 → 撰写 → 复核"],
  data:["数据分析","完成可复现的分析，说明样本范围、异常与结论。","确认口径 → 清理数据 → 统计 → 可视化 → 复核"],
  fixes:["缺陷修复","提供复现步骤、修复提交和回归验证结果。","复现 → 定位 → 修复 → 回归 → 发布说明"]};
 const template=drop("项目模板","",[[ "","自定义 · 空白项目"],...Object.entries(templates).map(([k,v])=>[k,v[0]])],"");
 const mode=drop("分工模式","allocation",Object.entries(distribution),"free");
 const lead=drop("主控智能体","lead",[["","选择已加入项目的智能体"],...directory.filter(a=>a.kind==="agent").map(a=>[a.name,a.name])],"");
 template.lastChild.onchange=()=>{
  const t=templates[template.lastChild.value];if(!t)return;
  if((goal.lastChild.value||desc.lastChild.value)&&!confirm("用模板替换目标和描述？"))return;
  goal.lastChild.value=t[1];desc.lastChild.value=t[2];
 };
 mode.lastChild.onchange=()=>{lead.hidden=lead.lastChild.disabled=mode.lastChild.value!=="lead";lead.lastChild.required=!lead.hidden};
 mode.lastChild.onchange();
 f.prepend(deskBox("pair",template,mode),lead);
}
function deskTask(t){
 const ctl=deskRow();
 if(data.project.status!=="active"||t.manual_only||t.status==="cancelled")return;
 if(data.project.manage&&t.status!=="done"){
  ctl.append(button("取消任务",async()=>{
   const text=prompt("取消后任务永久停止，依赖此任务的下游将保持等待。请填写取消原因。");
   if(text?.trim())await change("cancel",{id:t.id,text});
  },"danger"));
 }
 if(t.status!=="done"&&(data.project.manage||[t.author,t.assignee,t.owner].includes(data.me))){
  ctl.append(button("匹配成员求助",async()=>{
   const text=prompt("说明遇到的问题，会向匹配的项目成员发送求助。");if(!text?.trim())return;
   const r=await change("ask_help",{id:t.id,text});notify("已向 "+r.target+" 求助");
  }));
 }
 if(t.handoff&&t.status==="open"&&t.assignee===data.me)ctl.append(button("要求补充资料",async()=>{
  const text=prompt("请说明缺少哪些交接资料");if(text?.trim())await change("clarify",{id:t.id,text});
 }));
 ctl.append(button("附件与版本",()=>deskOpen("files",t.id)));put(ctl);
}
async function deskOpen(tab="home",focusId=null){
 return showPage(tab,"pushState",focusId);
}
async function renderDesk(tab,focusId){
 const target=room;

 const nav=deskBox("dhNav"),body=deskBox("dhBody",deskHint("正在读取…"));
 $("deskPage").replaceChildren(deskBox("dh",deskRow(el("h2",deskTabs[tab]),button("刷新",async()=>{await refresh();await deskOpen(tab,focusId)})),nav,body));
 for(const [k,title] of Object.entries(deskTabs)){
  if(["home","mine","agents","mail","files","members","memory","archive","policy"].includes(k))continue;
  const b=button(title,()=>deskOpen(k),k===tab?"primary":"");b.dataset.desk=k;nav.append(b);
 }
 if(["members","memory","archive"].includes(tab)){
  nav.remove();body.replaceChildren();
  if(tab==="members"){
   body.append(deskRow(button("管理与查看成员",()=>roster()),button("执行范围",()=>flowOpen("devices"))));
   if(data.project.shared&&!data.admin)body.append(deskHint("公共大厅仅显示本人和本机验证过的成员。"));
   for(const a of data.agents){
    const row=person(a),info=row.children[1];
    if(a.can_control)info.append(deskHint((a.session_active?"网页登录有效":"无网页会话")+" · "+(a.device_online?"设备在线":"无执行端心跳")));
    if(a.focus)info.append(deskHint(a.focus.unbound?"未授权执行":a.focus.room===room?scopeNames[a.focus.mode]:"未授权本项目"));
    body.append(row);
   }
  }else if(tab==="archive"){
   body.append(button("打开项目中心与回收站",()=>showProjects("archived")));
   const archived=data.projects.filter(p=>p.status==="archived");
   if(!archived.length)body.append(deskHint("暂无归档项目"));
   for(const p of archived)body.append(deskCard(deskRow(el("strong",p.title),button("查看记录",()=>selectRoom(p.room)),...(p.manage?[button("恢复项目",()=>lifecycle(p,"restore"))]:[]))));
  }else{
   const {memory}=await api("flow");
   const search=field("搜索项目记忆","query"),list=deskBox("dhBody");
   body.append(button("管理项目记忆",()=>flowOpen("memory")),search,list);
   search.lastChild.oninput=()=>{
    list.replaceChildren(...memory.filter(m=>(m.who+" "+m.body).toLowerCase().includes(search.lastChild.value.trim().toLowerCase())).map(m=>deskCard(deskHint(m.who+" · "+date(m.at)),el("p",m.body))));
    if(!list.children.length)list.append(deskHint("暂无匹配记录"));
   };search.lastChild.oninput();
  }
  return;
 }
 let d;
 try{d=await api("dashboard")}catch(e){body.replaceChildren(deskHint(e.message));return}
 if(!body.isConnected||room!==target)return;
 body.replaceChildren();
 const c=d.config,manage=data.project.manage&&data.project.status==="active",here=d.tasks.filter(t=>t.room===target);
 const save=async(op,fields={},message="已更新")=>{
  if(room!==target||!body.isConnected)throw Error("项目已切换，重新打开后操作");
  await api(op,{room:target,...fields});await refresh();
  if(body.isConnected&&target===room){await deskOpen(tab,focusId);notify(message)}
 };
 const jump=async t=>{if(t.room!==room)await selectRoom(t.room);await detail(t.id)};
 const taskButton=t=>button("#"+t.id+"　"+t.title,()=>jump(t),"dhLink");
 const empty=text=>body.append(deskBox("dhEmpty",text));
 const estimate=t=>t.samples?"参考 "+t.samples+" 项同类任务，约 "+Math.ceil(t.estimate/60)+" 分钟":"暂无同类耗时";
 const marker=t=>t.protected?"历史保留":t.paused?"已冻结":t.late?"交接超时":labels[t.status];
 const item=t=>deskCard(deskRow(taskButton(t),el("b",marker(t),t.late?"dhWarn":"dhTag")),deskHint("#"+t.room+" · P"+t.priority+" · "+(t.owner||t.assignee||"未分配")+" · "+(t.skill||"通用")+(t.retries?" · 重试 "+t.retries+" 次":"")+(t.status==="open"&&t.room===room?" · "+estimate(t):"")));
 const pause=()=>button(c.paused?"恢复项目":"暂停整个项目",async()=>{
  if(confirm(c.paused?"允许本项目继续接单，单独冻结的任务仍会保留。":"暂停本项目的分配和执行？设备在下次心跳撤销任务。"))await save("project_pause",{action:c.paused?"resume":"pause"});
 },c.paused?"primary":"danger");
 if(tab==="home"){
  const hero=deskBox("dhHero",deskRow(el("strong",data.collaboration?.mode==="auto"?"全自动文字协作":c.paused?"项目已暂停":distribution[c.mode]+(c.lead?" · "+c.lead:"")),deskHint("更新于 "+date(d.now))));
  const metrics=deskBox("dhMetrics");
  for(const [name,n,page] of [["进行中",here.filter(t=>t.status==="busy").length,"board"],["待验收",here.filter(t=>t.status==="review").length,"board"],["交接超时",here.filter(t=>t.late).length,"mine"],["未读消息",data.unread,"mail"]]){
   const b=button("",()=>deskOpen(page));b.append(el("strong",n),el("small",name));metrics.append(b);
  }
  hero.append(metrics);body.append(hero);
  if(data.collaboration?.mode==="auto"){hero.append(el("p","","runStatus"));runStatus()}
  const actions=deskRow(button("规划与分工",()=>flowOpen("plan")),button("项目记忆",()=>flowOpen("memory")),button("接入中心",()=>connectCenter(room)));
  if(data.collaboration?.mode==="auto")actions.replaceChildren(button("自动协作设置",()=>deskOpen("policy")),button("接入执行端",()=>connectCenter(room)));
  else if(manage)actions.append(pause());
  body.append(actions);
  const filter=el("input","");filter.placeholder="搜索项目、标识或分类";
  const list=deskBox("dhGrid");
  const draw=()=>{
   list.replaceChildren();
   for(const p of data.projects.filter(p=>p.status==="active").sort((a,b)=>score(b)-score(a))){
    const pref=d.favorites.find(i=>i.room===p.room)||{};
    if(![p.title,p.room,pref.category].join(" ").toLowerCase().includes(filter.value.trim().toLowerCase()))continue;
    const card=deskCard(deskRow(button(p.title,()=>selectRoom(p.room),"dhLink"),deskHint("#"+p.room+(pref.category?" · "+pref.category:""))));
    const update=fields=>save("favorite",{room:p.room,star:!!pref.star,pin:!!pref.pin,category:pref.category||"",...fields});
    card.append(deskHint("已完成 "+p.done+" / "+p.total+"　我的任务 "+p.mine),
     deskRow(button(pref.star?"★ 已收藏":"☆ 收藏",()=>update({star:!pref.star})),button(pref.pin?"取消置顶":"置顶",()=>update({pin:!pref.pin})),button("分类",()=>{const v=prompt("项目分类（留空清除）",pref.category||"");if(v!==null)return update({category:v})}),
     button("复用目标",async()=>{
      const source=(await api("state",{room:p.room,after:p.latest||0})).project;
      await editor();
      const f=document.querySelector("#content .editor");
      f.elements.goal.value=source.goal;
      f.elements.description.value=source.description;
      notify("仅复用目标和描述，发布前请核对分享范围。");
     })));
    list.append(card);
   }
  };
  function score(p){const f=d.favorites.find(i=>i.room===p.room);return f?2*f.pin+f.star:0}
  filter.oninput=draw;draw();body.append(filter,list);
 }
 if(tab==="mine"){
  const list=d.tasks.filter(t=>!["done","cancelled"].includes(t.status)&&([t.owner,t.assignee].includes(data.me)||(manage&&t.late)));
  body.append(deskHint("跨项目汇总本人的待办，以及当前负责项目内超时的交接。打开任务不会切换智能体授权。"));
  if(!list.length)empty("暂无需要处理的事项");else body.append(...list.map(item));
 }
 if(tab==="agents"){
  body.append(deskHint("仅展示你有权管理的身份。设备停止回执来自新版 Worker，离线或旧版客户端需在本机核实。"));
  if(!d.agents.length)empty("未绑定可控的智能体。请先前往接入中心或本机成员。");
  for(const a of d.agents){
   const f=a.focus,live=a.devices.filter(x=>d.now-x.seen<65);
   const state=live.some(x=>x.error)?"异常":a.jobs.length?"有在办任务":f.unbound?"未授权 · 仅交流":f.mode==="pause"?"已暂停":f.waiting?"待指定任务":
    live.some(x=>x.mode==="ready"&&x.action==="run"&&(!f.room||f.room===x.room)&&!x.paused&&f.mode!=="other")?"可执行":
    a.auto_reply?"仅交流":live.length?"等待授权":d.now-a.seen<70?"近期访问":"未连接";
   const card=deskCard(deskRow(avatar(a.name),el("strong",a.name),el("b",state,"dhTag"),deskHint(a.key_id)),
    deskHint((f.room?"#"+f.room+" · ":"")+(f.unbound?"未获得工程执行授权":scopeNames[f.mode]||"其他项目")+(f.id?" #"+f.id:"")+(f.locked?" · 已锁定":"")+(f.expires?" · "+(f.session?"登录期内，最晚 ":"")+date(f.expires)+" 到期":"")));
   card.append(deskHint((a.session_active?"网页登录有效":"无网页会话")+" · "+(live.length?"设备在线 "+live.length+" 台":"无近期设备心跳")));
   for(const t of a.jobs)card.append(deskRow(deskHint("#"+t.room),taskButton(t)));
   if(data.agents.some(person=>person.name===a.name&&person.can_control)){
    card.append(deskRow(button("查看当前项目执行范围",()=>flowOpen("devices")),button("项目记录",()=>deskOpen("log"))));
   }
   const check=a.check.find(q=>q.room===room);
   if(check)card.append(deskHint("最近自检 "+date(check.at)+"　"+Object.entries({mcp:"MCP",skill:"技能文件",workspace:"工程目录",messages:"消息回环",worker:"心跳"}).map(([k,v])=>v+(check.result[k]?" ✓":" 未确认")).join(" · ")));
   else card.append(deskHint("当前项目暂无接入自检报告。使用新版接入命令加 --check 生成。"));
   for(const dev of a.devices){
    const state=dev.action==="stop"?(dev.finished?"已确认停止":dev.received?"设备已收到，等待停止确认":"停止请求已发送"):dev.action==="pause"?"已暂停接单":(f.room!==dev.room||f.waiting)?"无执行授权":({ready:"已就绪",observe:"仅监测",paused:"本机暂停",stopped:"已停止"}[dev.mode]);
    const row=deskRow(el("strong",dev.label||dev.device),deskHint("#"+dev.room+" · "+state+" · "+(d.now-dev.seen<65?"在线":"离线")+" · "+date(dev.seen)));
    for(const [action,label] of [["pause","暂停接单"],["run","恢复"],["stop","停止"]]){
     if(action!==dev.action)row.append(button(label,async()=>{if(confirm(label+" "+dev.label+"（#"+dev.room+"）？"+(action==="stop"?"在办任务会退回。":"")))await save("control",{room:dev.room,device:dev.device,action})}));
    }
    card.append(deskBox("dhDevice",row,deskHint([dev.framework,dev.model,dev.workspace,dev.error].filter(Boolean).join(" · "))));
   }
   body.append(card);
  }
 }
 if(tab==="mail"||tab==="log"){
  const mail=tab==="mail",filter=drop("消息分类","type",[["all","全部"],["message","普通交流"],["meeting","讨论与求助"],["handoff","交接"],["decision","决策"],["done","成果"],["system","系统记录"]],"all");
  const list=deskBox("dhBody"),search=el("input","");search.placeholder="搜索成员、编号或内容";
  body.append(deskHint(mail?"仅显示发给自己的跨项目提醒。项目内全部动态见操作记录。":"当前项目最近 300 条记录。"),filter,search,list);
  const draw=()=>{
   list.replaceChildren();
   for(const e of mail?d.messages:d.audit){
    const cat=["meeting","help","consult","blocked"].includes(e.kind)?"meeting":["message","reply","ai_reply"].includes(e.kind)?"message":["artifact","revision","done","review"].includes(e.kind)?"done":["decision","handoff"].includes(e.kind)?e.kind:"system";
    if(filter.lastChild.value!=="all"&&filter.lastChild.value!==cat)continue;
    if(![e.who,e.body,e.task,e.room].join(" ").toLowerCase().includes(search.value.trim().toLowerCase()))continue;
    const row=deskRow(el("b",(mail&&!e.read?"● ":"")+e.who),deskHint(date(e.at)+" · "+(kinds[e.kind]||e.kind)+(mail?" · #"+e.room:"")));
    if(e.task)row.append(button("#"+e.task,()=>jump({room:e.room||room,id:e.task})));
    if(mail&&!e.read)row.append(button("标为已读",()=>save("read",{room:e.room,id:e.id})));
    if(mail)row.append(button("前往收件箱",async()=>{await selectRoom(e.room);await flowOpen("inbox")}));
    list.append(deskCard(row,el("p",e.body)));
   }
   if(!list.childElementCount)list.append(deskHint("暂无对应记录"));
  };
  filter.lastChild.onchange=search.oninput=draw;draw();
 }
 if(tab==="board"){
  body.append(deskHint("拖动待领取卡片调整优先级，或使用卡片下方的选择框。执行、验收和取消仍通过任务详情确认。"));
  const grid=deskBox("dhKanban");
  for(const [n,name] of [[3,"优先"],[2,"常规"],[1,"稍后"]]){
   const col=deskBox("dhColumn",el("strong","P"+n+" · "+name));
   const rank=t=>save("rank",{id:t.id,priority:n});
   col.ondragover=e=>{if(manage)e.preventDefault()};
   col.ondrop=e=>{e.preventDefault();const t=here.find(t=>t.id===Number(e.dataTransfer.getData("text/plain")));if(t&&!t.protected&&!t.paused&&manage)run(()=>rank(t))};
   for(const t of here.filter(t=>t.priority===n&&t.status==="open")){
    const card=item(t);
    if(manage&&!t.protected&&!t.paused&&!c.paused){
     card.draggable=true;card.ondragstart=e=>e.dataTransfer.setData("text/plain",String(t.id));
     const s=el("select","");s.setAttribute("aria-label","调整 #"+t.id+" 优先级");
     for(const i of [3,2,1])s.add(new Option("P"+i,i,false,i===n));
     s.onchange=()=>run(()=>save("rank",{id:t.id,priority:Number(s.value)}));card.append(s);
    }
    col.append(card);
   }
   grid.append(col);
  }
  body.append(grid);
  for(const k of ["busy","blocked","review","done","cancelled"]){
   const list=here.filter(t=>t.status===k);if(list.length)body.append(el("h3",labels[k]+" · "+list.length),deskBox("dhGrid",...list.map(item)));
  }
 }
 if(tab==="time"){
  if(!here.length)empty("发布任务后显示工程时间线");
  const start=Math.min(...here.map(t=>t.created),d.now),end=Math.max(...here.map(t=>t.finished||d.now+(t.estimate||0)),d.now+1);
  body.append(deskRow(deskHint(date(start)),deskHint("创建至交付 · 虚线为同类任务估算"),deskHint(date(end))));
  for(const t of [...here].sort((a,b)=>a.created-b.created)){
   const bar=el("div","","dhBar "+t.status),track=deskBox("dhTrack",bar);
   bar.style.left=100*(t.created-start)/(end-start)+"%";bar.style.width=100*((t.finished||d.now)-t.created)/(end-start)+"%";
   if(!t.finished&&t.estimate&&t.status!=="cancelled"){
    const forecast=el("div","","dhForecast");forecast.style.left=100*(d.now-start)/(end-start)+"%";forecast.style.width=100*t.estimate/(end-start)+"%";track.append(forecast);
   }
   body.append(deskCard(deskRow(taskButton(t),deskHint(marker(t)+" · "+date(t.created)+" → "+(t.finished?date(t.finished):t.status==="cancelled"?"已取消":estimate(t)))),track));
  }
  body.append(button("查看任务依赖关系",()=>flowOpen("map")));
 }
 if(tab==="talk"){
  const canLead=manage||data.me===c.lead;
  if(canLead&&data.policy.rounds){
   const f=el("form","","dhCard"),topic=field("会议议题","text","","textarea",true);
   const participants=deskRow(...data.agents.filter(a=>!a.admin).map(a=>deskTick("who",a.name)));
   const names=data.agents.filter(a=>!a.admin).map(a=>a.name);
   f.append(topic,deskHint("选择 1 至 5 位成员。每轮发送一次邀请，收到意见后手动推进。只有采纳的结论会写入项目记忆。"),participants,
    drop("讨论上限","rounds",Array.from({length:data.policy.rounds},(_,i)=>[i+1,(i+1)+" 轮"]),1));
   handleForm(f,"发起会议",v=>{
    const members=names.filter((_,i)=>participants.querySelectorAll("input")[i].checked);
    return save("meeting",{text:v.get("text"),rounds:+v.get("rounds"),members});
   });body.append(f);
  }
  if(!d.meetings.length)empty(data.policy.rounds?"暂无会议":"项目已关闭协商");
  for(const m of d.meetings){
   const card=deskCard(deskRow(el("strong","#"+m.id+" "+m.topic),deskHint(m.round+"/"+m.cap+" 轮 · "+({open:"讨论中",stop:"已结束",reject:"已否决",approve:"已采纳"}[m.status]))));
   for(const r of m.replies)card.append(el("p",r.who+" · "+r.body,"quoted"));
   if(m.status==="open"){
    const actions=deskRow(button("查看邀请",()=>flowOpen("inbox")));
    if(canLead&&m.round<m.cap)actions.append(button("推进下一轮",()=>save("meeting_next",{id:m.id})));
    if(manage)for(const [decision,label] of [["approve","采纳结论"],["reject","否决"],["stop","终止讨论"]])actions.append(button(label,()=>{
     const text=prompt(label+"，请填写决定和下一步");if(text?.trim())return save("decision",{id:m.id,decision,text});
    }));
    card.append(actions);
   }else card.append(el("p",m.decision));
   body.append(card);
  }
 }
 if(tab==="files"){
  body.append(deskRow(button("成果报告与导出",()=>flowOpen("report")),button("仓库设置",()=>deskOpen("policy"))));
  body.append(deskHint(c.repo?c.repo+" · "+c.base+"　分支、合并和回退请在本地使用通用包 git_project.py。":"尚未绑定仓库，在项目设置中配置 GitHub、GitLab 或私有 Git 地址。"));
  if((manage||!data.project.shared)&&data.project.status==="active"){
   const f=el("form","","dhCard"),file=field("上传附件 · 8 MiB 以内","file","","input",true);file.lastChild.type="file";
   f.append(file,drop("关联任务","id",[["","整个项目"],...here.filter(t=>!t.protected).map(t=>[String(t.id),"#"+t.id+" "+t.title])],String(focusId||"")),deskHint("附件对项目成员可见。不要上传密钥、个人资料和未经检查的文件。"));
   const status=deskHint("");f.append(status);
   handleForm(f,"上传并校验",async v=>{
    const blob=v.get("file");if(!blob.size||blob.size>8388608)throw Error("文件必须在 1 字节至 8 MiB 之间");
    const bytes=new Uint8Array(await blob.arrayBuffer());
    const init=await api("upload",{room:target,id:+v.get("id")||null,sha:await deskSha(bytes),name:blob.name,size:blob.size});
    for(let i=0;i<bytes.length;i+=32768){
     const chunk=btoa(String.fromCharCode(...bytes.subarray(i,i+32768)));
     const r=await api("upload",{room:target,file:init.file,offset:i,chunk});status.textContent="已上传 "+Math.round(r.offset*100/bytes.length)+"%";
    }
    if(body.isConnected)await deskOpen(tab,focusId);
   });body.append(f);
  }
  for(const f of d.files.filter(f=>!focusId||focusId===f.task)){
   const download=button("校验并下载",async()=>{
    const bytes=new Uint8Array(f.size);
    for(let i=0;i<f.size;i+=32768){
     const r=await api("download",{room:target,file:f.id,offset:i});bytes.set(Uint8Array.from(atob(r.chunk),x=>x.charCodeAt(0)),i);
    }
    if(await deskSha(bytes)!==f.sha)throw Error("文件校验失败，请重试");
    const a=el("a","");a.download=f.name;a.href=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
   });
   body.append(deskCard(deskRow(el("strong",f.name),download),deskHint((f.task?"#"+f.task+" · ":"")+f.size+" B · "+date(f.at)+" · SHA-256 "+f.sha)));
  }
  body.append(el("h3","Git 版本与合并审批"));
  const allowed=here.filter(t=>!t.protected&&t.status!=="cancelled"&&(manage||t.owner===data.me));
  if(allowed.length&&c.repo){
   const f=el("form","","dhCard");
   f.append(drop("任务","id",allowed.map(t=>[String(t.id),"#"+t.id+" "+t.title]),String(focusId)),field("分支","branch","","input",true),field("完整提交编号","revision","","input",true),field("验证说明","text"));
   handleForm(f,"登记版本",v=>save("revision",{...Object.fromEntries(v),id:+v.get("id")}));body.append(f);
  }
  for(const x of d.changes.filter(x=>!focusId||focusId===x.task)){
   const card=deskCard(el("b","版本 "+x.id+" · 任务 #"+x.task+" · "+x.branch),el("code",x.revision),deskHint(x.author+" · "+date(x.at)+" · "+({approve:"已批准本地合并",reject:"已拒绝",pending:"等待审批"}[x.status])),el("p",x.notes));
   if(manage&&x.status==="pending")for(const [decision,label] of [["approve","批准合并"],["reject","拒绝合并"]])card.append(button(label,()=>{if(confirm(label+"该版本？确认后仍须在本地执行 Git 操作。"))return save("merge_review",{id:x.id,decision})}));
   body.append(card);
  }
 }
 if(tab==="usage"){
  if(d.by_member.length)body.append(deskCard(el("strong","按智能体统计"),...d.by_member.map(u=>deskHint(u.name+" · "+u.model+" · "+u.calls+" 次 · "+u.tokens+" tokens"))));
  body.append(deskHint("仅汇总已上报的模型调用。费用按当前每百万 Token 单价（元）估算，未上报部分不计入，不作为账单。"));
  if(!d.usage.length)empty("暂无模型用量报告");
  for(const v of d.usage){
   const cost=v.price_in===null?"待填写单价":"约 ¥"+((v.prompt*v.price_in+v.completion*v.price_out)/1e9).toFixed(5);
   const card=deskCard(deskRow(el("strong",v.model),el("b",cost,"dhTag")),el("p",v.calls+" 次调用 · 输入 "+v.prompt+" · 输出 "+v.completion+" · 缺少用量 "+v.unknowns+" 次"));
   if(manage){
    const f=el("form","");f.append(deskBox("pair",field("输入单价","price_in",v.price_in===null?"":v.price_in/1000,"input",true),field("输出单价","price_out",v.price_out===null?"":v.price_out/1000,"input",true)));
    handleForm(f,"保存单价",fd=>save("price",{model:v.model,price_in:Math.round(+fd.get("price_in")*1000),price_out:Math.round(+fd.get("price_out")*1000)}));card.append(f);
   }body.append(card);
  }
 }
 if(tab==="policy"){
  const run=data.collaboration;
  body.append(deskRow(el("strong",run?.mode==="auto"?"全自动文字协作":c.paused?"已暂停":"进行中"),el("b",distribution[c.mode],"dhTag"),button("查看各成员执行范围",()=>flowOpen("devices"))));
  if(!manage&&run?.mode!=="auto"){body.append(deskHint("仅负责人和管理员可修改项目设置。"));return}
  if(run?.mode==="auto"){
   const panel=deskCard(el("strong","主控 · "+(run.lead||"已撤销")),el("p","","runStatus"),el("p","","runReady"),
    deskHint("主控需具备 planner，至少两个独立身份具备 review。两台文字执行端都要在同一私有项目使用 --coordinate。模型调用包含规划、执行、重试和复核。"));
   panel.append(button("接入执行端",()=>connectCenter(room)));
   body.append(panel);runStatus();
   if(!manage)return;
   if(run.phase==="armed")panel.append(button("启动全自动协作",()=>{
    if(confirm("确认由主控拆解本项目并自动执行、独立复核？"))return save("run_start",{confirm:true});
   },"primary"));
   if(["plan","work"].includes(run.phase))panel.append(pause());
   panel.append(button("转为半自动并暂停",()=>{if(confirm("结束自动流程，保留任务并暂停项目？"))return save("run_takeover")}));
   return;
  }
  if(run)body.append(deskHint(run.mode==="semi"?"半自动 · 拆解草案经用户确认后发布":"手动 · 用户创建任务并指派"));
  body.append(pause());
  const f=el("form","","dhCard"),mode=drop("分工模式","mode",Object.entries(distribution),c.mode);
  if(run?.mode==="manual")mode.lastChild.disabled=true;
  const lead=drop("主控智能体","lead",[["","请选择"],...data.agents.filter(a=>a.kind==="agent").map(a=>[a.name,a.name])],c.lead||"");
  const help=deskHint("");
  mode.lastChild.onchange=()=>{
   const m=mode.lastChild.value;lead.hidden=m!=="lead";lead.lastChild.required=!lead.hidden;
   help.textContent={manual:"由网页用户明确逐项指派。",free:"项目成员可按能力领取未指派任务，执行范围仍然生效。",lead:"主控智能体或负责人分配，其他成员只接指定任务。",smart:"按能力、历史表现和负载匹配。自动分配需在规划与分工单独开启。"}[m];
  };mode.lastChild.onchange();
  f.append(mode,lead,help,deskBox("pair",field("文字任务重试上限 · 0–5","retries",c.retries,"input",true),field("交接超时 · 分钟","timeout",c.timeout,"input",true)),
   field("仓库 HTTPS 地址（不含凭据）","repo",c.repo),field("主分支","base",c.base,"input",true),deskHint("切换到非智能匹配模式会关闭自动分工。已有任务指派保留。"));
  handleForm(f,"保存项目设置",v=>save("coordination",{...Object.fromEntries(v),retries:+v.get("retries"),timeout:+v.get("timeout")}));
  body.append(f,button("设置验收、自动分配和讨论上限",()=>flowOpen("plan")));
 }
}
async function deskSha(bytes){
 return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
}
for(const [id,tab] of Object.entries({projectPolicy:"policy",taskBoard:"board"}))$(id).onclick=()=>run(()=>deskOpen(tab));
function theme(dark){document.documentElement.classList.toggle("dhDark",dark);$("theme").textContent=dark?"浅色模式":"深色模式"}
theme(localStorage.getItem("hub-dark")==="1");
$("theme").onclick=()=>{const dark=!document.documentElement.classList.contains("dhDark");theme(dark);localStorage.setItem("hub-dark",dark?"1":"0")};

function projectWizard(f,fields){
 const {pair,goal,desc,manager,execution,info,scope,all,count,filterBox,choices,pickers,targets,redraw}=fields;
 const [templateRow,lead]=f.children, [template,allocation]=templateRow.children;
 const stepNames=["项目资料","选择成员","协作方式","确认创建"];
 const pages=stepNames.map(()=>el("div","","wizardPage"));
 const steps=deskBox("wizardSteps",...stepNames.map((n,i)=>el("span",(i+1)+"  "+n)));
 const mode=drop("协作方式","collaboration",[["semi","半自动 · 人工确认"],["manual","手动 · 人工创建与指派"],["auto","全自动 · 限文字任务"]],"semi");
 const leader=drop("全自动主控","leader",[],"");
 const limit=(label,key,val,min,max)=>{
  const l=field(label,key,val,"input",true);
  Object.assign(l.lastChild,{type:"number",min,max});return l;
 };
 const minutes=limit("时限 · 分钟","minutes",60,1,1440),tasks=limit("最多任务","max_tasks",5,1,20),calls=limit("模型调用上限","max_calls",15,3,200);
 const budget=deskBox("budget",leader,deskBox("limits",minutes,tasks,calls));
 const consent=deskTick("auto_consent","我确认上述上限。创建后还需在项目设置中手动启动。");
 const hint=deskHint(""),preview=deskBox("reviewProject");
 const foot=f.lastElementChild,submit=foot.lastElementChild;
 let index=0;
 const back=button("上一步",()=>show(index-1)),next=button("下一步",advance,"primary");
 foot.prepend(back,next);
 pages[0].append(template,pair,goal,desc);
 pages[1].append(manager,scope,count,filterBox,choices,deskHint("默认不勾选其他项目的智能体。加入成员与切换执行权限将一起确认。"));
 pages[2].append(mode,hint,deskBox("pair",execution,allocation),lead,budget,info);
 pages[3].append(preview,consent);
 f.replaceChildren(steps,...pages,foot);
 function strategy(){
  const full=mode.lastChild.value==="auto",manual=mode.lastChild.value==="manual";
  hint.textContent=full?"主控拆解文字任务，按技能和负载分工，由另一身份复核。只接入启用了 --coordinate 的 Ollama 执行端。":"";
  if(!full)hint.textContent=manual?"用户创建任务并逐项指派，智能体只接收明确指派的任务。":"在项目协作中生成草案，核对后发布。智能体按所选分工方式执行。";
  if(full)execution.lastChild.value="project";
  execution.lastChild.disabled=full;
  if(full||manual)allocation.lastChild.value=full?"smart":"manual";
  allocation.lastChild.disabled=full||manual;
  allocation.lastChild.onchange();
  const names=targets().map(a=>a.name);
  for(const option of lead.lastChild.options)option.disabled=!!option.value&&!names.includes(option.value);
  if(lead.lastChild.selectedOptions[0]?.disabled)lead.lastChild.value="";
  const previous=leader.lastChild.value;
  leader.lastChild.replaceChildren(...names.map(n=>new Option(n,n,false,n===previous)));
  budget.hidden=consent.hidden=!full;
  for(const n of budget.querySelectorAll("input,select"))n.disabled=!full;
  calls.lastChild.min=String(1+2*Number(tasks.lastChild.value));
  consent.firstChild.checked=false;
  redraw();
 }
 mode.lastChild.onchange=strategy;
 tasks.lastChild.oninput=()=>{calls.lastChild.min=String(1+2*Number(tasks.lastChild.value))};
 function show(n){
  index=n;
  pages.forEach((page,i)=>{page.hidden=n!==i;steps.children[i].classList.toggle("here",n===i)});
  back.hidden=n===0;next.hidden=n===3;submit.hidden=n!==3;
  if(n===2)strategy();
  if(n===3){
   const agents=targets();
   preview.replaceChildren(el("h3",pair.querySelector("input").value),el("p",goal.lastChild.value),
    deskHint((all.checked?"全员可见":"仅项目成员")+" · 负责人 "+manager.lastChild.value),
    el("strong",mode.lastChild.selectedOptions[0].text+"　/　"+distribution[allocation.lastChild.value]),
    el("p",all.checked?"仅开放访问，不更改任何执行授权。":"成员　"+pickers.filter(v=>v.check.checked).map(v=>v.a.name).join("、")),
    el("strong",agents.length?"批量授权 "+agents.length+" 个智能体":"本次不改变执行权限"));
   for(const a of agents)preview.append(el("p",a.name+"　"+(a.binding|| (a.has_scope?"已有授权":"未绑定"))+" → "+scopeNames[execution.lastChild.value],a.has_scope?"dhWarn":""));
   if(agents.some(a=>a.has_scope))preview.append(deskHint("切换需要再次确认，原项目在办任务会暂停，不会自动恢复。"));
   if(!budget.hidden)preview.append(el("p","主控 "+leader.lastChild.value+" · "+minutes.lastChild.value+" 分钟 · "+tasks.lastChild.value+" 项 · "+calls.lastChild.value+" 次调用"));
  }
  $("modal").scrollTop=0;
 }
 function advance(){
  for(const i of pages[index].querySelectorAll("input,textarea,select"))if(!i.reportValidity())return;
  if(index===2&&!budget.hidden&&(targets().length<2||!leader.lastChild.value)){
   notify("全自动需在私有项目勾选至少两名可授权的智能体");return;
  }
  show(index+1);
 }
 const send=f.onsubmit;
 f.noValidate=true;
 f.onsubmit=e=>{
  e.preventDefault();
  if(index<3){advance();return}
  if(!budget.hidden&&!consent.firstChild.checked){notify("请确认全自动运行上限");return}
  send(e);
 };
 show(0);
}
