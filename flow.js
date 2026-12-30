"use strict";
// Project actions use the existing authenticated client and same project ACLs.
const projectFlow=(()=>{
 const tabs={map:"依赖图",plan:"规划与分工",devices:"执行设备",inbox:"收件箱",memory:"项目记忆",report:"成果报告"};
 const states={cancelled:"已取消",open:"待领取",busy:"进行中",blocked:"遇阻",review:"待验收",done:"已完成"};
 const presence={ready:"可接单",busy:"执行中",reply:"仅可回复",online:"在线",offline:"离线",paused:"已暂停"};
 const modes={observe:"观察模式",ready:"可执行",paused:"已暂停",stopped:"已停止"};
 const receipt={pending:"已送达",working:"回复中",replied:"已回复",failed:"回复失败",cancelled:"已取消"};
 const logKinds={progress:"进度",consult:"协商",assigned:"指派",claimed:"领取",handoff:"交接",declined:"拒绝",accepted:"接收",review:"验收",returned:"退回",blocked:"遇阻",unblocked:"恢复",ai_reply:"AI 回复",reply:"回复",stale:"变更",takeover:"接管"};
 const box=(cls="",...children)=>{const n=el("div","",cls);n.append(...children);return n};
 const hint=s=>el("p",s,"flHint");
 const stamp=(s,t="")=>el("span",s,"flStamp "+t);
 const line=(...nodes)=>box("flLine",...nodes);
 const unit=(...nodes)=>box("flUnit",...nodes);
 const section=(name,...nodes)=>box("flSection",el("h3",name),...nodes);
 const group=(name,...nodes)=>{const d=el("details","", "flGroup");d.append(el("summary",name),...nodes);return d};
 const empty=s=>box("flEmpty",s);
 const active=()=>data.project.status==="active";
 const taskLink=(id,label)=>button(label||"#"+id,()=>detail(Number(id)),"flLink");
 const label=(name,text)=>box("flField",el("strong",name),el("span",text||"—"));
 const join=v=>Array.isArray(v)?v.join(" · "):v;
 const act=(title,fn,cls)=>{
  const b=button(title,async()=>{
   if(b.disabled)return;
   b.disabled=true;
   try{await fn()}finally{b.disabled=false}
  },cls);
  return b;
 };
 const isOpen=n=>n.isConnected&&$("modal").open;
 function textarea(title,limit=2000,value=""){
  const f=field(title,"text",value,"textarea",true);f.lastChild.maxLength=limit;return f;
 }
 function submit(f,title,fn){
  handleForm(f,title,async fd=>{
   const text=String(fd.get("text")||"").trim();
   if(fd.has("text")&&!text)throw Error("请先填写内容");
   await fn(text,fd);
  });
 }
 function draw(){
  const b=$("flowCenter");
  b.onclick=()=>run(()=>open());
  b.title="查看依赖、规划、设备、收件箱、记忆和交付成果";
  const report=$("report");
  if(report&&!report.hidden&&!report.querySelector(".flLink"))report.append(button("查看成果报告 ↗",()=>open("report"),"flLink"));
 }
 async function open(tab="map"){
  const project=room;
  if(!Object.hasOwn(tabs,tab))tab="map";
  modal("项目协作");
  $("modal").scrollTop=0;
  const host=box("projectFlow"),nav=box("flNav"),body=box("flView");
  host.append(line(el("span",data.project.title,"flWhere"),act("刷新",async()=>{await refresh();if(isOpen(host)&&room===project)await open(tab)},"flLink")),nav,body);
  put(host);
  nav.setAttribute("role","group");nav.setAttribute("aria-label","项目协作功能");
  for(const [k,title] of Object.entries(tabs)){
   const b=button(title,()=>open(k),k===tab?"flCurrent":"");
   b.dataset.flow=k;b.setAttribute("aria-pressed",String(k===tab));nav.append(b);
  }
  body.append(hint("正在读取项目记录…"));
  try{
   const f=await api("flow",{room:project});
   if(!isOpen(host)||room!==project)return;
   body.replaceChildren();
   const unread=f.inbox.filter(m=>!m.read).length;
   if(unread)nav.querySelector('[data-flow="inbox"]').textContent+=" · "+unread;
   const view={map:mapView,devices:deviceView,plan:planView,memory:memoryView,report:reportView,inbox:inboxView};
   view[tab](body,f);
  }catch(e){
   if(isOpen(host))body.replaceChildren(el("p",e.message,"warning"),button("重新载入",()=>open(tab)));
  }
 }
 async function save(where,tab,op,args,message){
  const project=room;
  await api(op,args);
  if(room!==project)return;
  await refresh();
  if(!isOpen(where)||room!==project)return;
  await open(tab);if(message)notify(message);
 }
 function mapView(view,f){
  const tasks=f.nodes;
  if(!tasks.length){
   view.append(empty("还没有任务。创建任务时填写前置编号，即可在这里查看依赖关系。"));
   if(active()&&data.project.manage)view.append(button("从目标拆解任务",()=>open("plan"),"primary"));
   return;
  }
  const legend=line();
  for(const [k,s] of Object.entries(states)){
   const count=tasks.filter(t=>t.status===k).length;
   if(count)legend.append(stamp(s+" "+count,k));
  }
  view.append(legend);
  const conflicts=tasks.filter(t=>t.conflicts?.length);
  if(conflicts.length){
   const risk=box("flRisk",el("strong","文件范围重叠"),hint("动手前请确认各自的修改范围，避免覆盖对方的工作。"));
   for(const t of conflicts){
    const links=t.conflicts.filter(id=>id>t.id);
    if(links.length)risk.append(line(taskLink(t.id),"与",...links.map(id=>taskLink(id)),el("span",join(t.files)||"","flHint")));
   }
   view.append(risk);
  }
  // Dependencies always point to previously created (smaller) task IDs.
  const layers=[],positions=new Map(),all=new Map();
  for(const t of [...tasks].sort((a,b)=>a.id-b.id)){
   const deps=String(t.deps||"").split(",").filter(Boolean).map(Number);
   const depth=deps.reduce((n,id)=>Math.max(n,1+(all.get(id)?.depth??-1)),0);
   (layers[depth]??=[]).push(t);all.set(t.id,{depth,deps});
  }
  const graph=box("flGraph"),canvas=box("flCanvas"),svgNS="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(svgNS,"svg");
  svg.setAttribute("aria-hidden","true");canvas.append(svg);graph.append(canvas);
  graph.tabIndex=0;graph.setAttribute("role","region");graph.setAttribute("aria-label","项目任务依赖图，向右查看后续任务");
  const width=201,height=98,dx=253,dy=113,max=Math.max(...layers.map(col=>col.length));
  canvas.style.width=(layers.length-1)*dx+width+"px";
  canvas.style.height=(max-1)*dy+height+"px";
  const paths=[],focus=id=>{
   for(const p of paths)p.element.classList.toggle("flEmphasis",id===p.from||id===p.to);
   svg.classList.toggle("flFiltered",!!id);
  };
  for(const [level,col] of layers.entries()){
   for(const [row,t] of col.entries()){
    const point={x:level*dx,y:Math.round((row+(max-col.length)/2)*dy)};
    positions.set(t.id,point);
    const b=button("",()=>detail(t.id),"flNode");
    b.style.left=point.x+"px";b.style.top=point.y+"px";
    const deps=all.get(t.id).deps;
    b.append(line(el("b","#"+t.id),stamp(states[t.status]||t.status,t.status)),el("strong",t.title),el("span",t.owner||t.assignee||t.skill||"未指派","flHint"));
    b.title=t.title+(deps.length?" · 前置 "+deps.map(x=>"#"+x).join(" "):"")+(t.files?" · "+join(t.files):"");
    b.setAttribute("aria-label",b.title+" · "+(states[t.status]||t.status));
    b.onmouseenter=b.onfocus=()=>focus(t.id);b.onmouseleave=b.onblur=()=>focus(null);
    canvas.append(b);
   }
  }
  for(const [id,{deps}] of all){
   const dest=positions.get(id),x=dest.x,y=dest.y+height/2;
   for(const from of deps){
    const p=positions.get(from);
    if(!p)continue;
    const sx=p.x+width,sy=p.y+height/2;
    const path=document.createElementNS(svgNS,"path");
    // Route long links between rows so middle cards cannot hide the whole link.
    const onLane=p.y+height+7;
    const d=x-sx<dx?"C"+(sx+28)+" "+sy+" "+(x-28)+" "+y+" "+(x-3)+" "+y:
      "H"+(sx+18)+" V"+onLane+" H"+(x-19)+" V"+y+" H"+(x-3);
    path.setAttribute("d","M"+sx+" "+sy+" "+d+" m-5 -4 l5 4 -5 4");
    paths.push({element:path,from,to:id});svg.append(path);
   }
  }
  view.append(hint("箭头从前置任务指向后续任务。点击节点查看详情和讨论，悬停可突出相邻连线。"),graph);
 }
 function deviceView(view,f){
  const mode=data.project.execution_mode;
  view.append(unit(el("strong",mode?"项目默认执行范围 · "+scopeNames[mode]:"执行范围"),
   hint((mode?scopeHelp[mode]+" ":"")+"每个智能体同一时间只能执行一个项目。未授权时只能交流，浏览、点名、指派和交接均不会授权。")));
  const people=data.agents.filter(a=>a.kind==="agent"||a.devices?.length||a.auto_reply);
  if(!people.length)view.append(empty("当前项目尚无可见智能体，请在接入中心完成配置并将成员加入项目。"));
  else view.append(hint("只显示你可见的智能体。最近有访问记录的设备可能只处理消息，能否接单以执行端上报为准。"));
  for(const a of people){
   const c=f.report.contributors.find(c=>c.name===a.name);
   const card=unit(line(el("strong",a.name),stamp(presence[a.availability]||"状态未知",a.availability),a.auto_reply?stamp("AI 回复","reply"):""));
   if(a.can_control&&a.focus&&active()){
    const focus=a.focus;
    const scope=focus.unbound?"未授权 · 仅交流":focus.mode==="pause"?"暂停执行":
     "#"+focus.room+(focus.waiting?" · 仅指定任务 · 待选编号":focus.id?" · 仅指定任务 #"+focus.id:" · 仅此项目");
    card.append(label("执行范围",scope+(focus.locked?" · 已锁定":"")));
    const choices=el("select","");
    choices.setAttribute("aria-label","选择 "+a.name+" 的执行范围");
    choices.append(new Option("仅当前项目","project"),new Option("暂停执行","pause"));
    for(const t of f.report.items){
     const node=f.nodes.find(n=>n.id===t.id);
     if(node&&!node.manual_only&&["open","busy","blocked"].includes(t.status)&&(!node?.assignee||node.assignee===a.name)&&(!t.owner||t.owner===a.name))
      choices.append(new Option("仅指定任务 · #"+t.id+" "+t.title,String(t.id)));
    }
    const hasTasks=choices.length>2;
    const current=focus.unbound?"":focus.mode==="pause"?"pause":focus.room===room?(focus.mode==="project"?"project":String(focus.id)):"";
    if(![...choices.options].some(o=>o.value===current)){
     const placeholder=new Option(focus.waiting&&focus.room===room?"仅指定任务 · 待选编号":"选择新的执行范围","",true,true);
     placeholder.disabled=true;choices.prepend(placeholder);choices.value="";
    }else choices.value=current;
    const duration=drop("授权期限","duration",[["permanent","长期有效"],["session","本次网页登录期间"],["30","30 分钟"],["60","1 小时"],["240","4 小时"],["1440","24 小时"],["custom","指定分钟数"]],"permanent");
    const minutes=field("授权分钟数（1–43200）","minutes","90");minutes.hidden=true;
    duration.lastChild.onchange=()=>{minutes.hidden=duration.lastChild.value!=="custom"};
    if(focus.expires)card.append(hint((focus.session?"本次登录有效，最晚 ":"授权至 ")+date(focus.expires)));
    const setScope=act("确认范围",async()=>{
     const value=choices.value,id=Number(value)||undefined,mode=id?"task":value;
     const effect="当前项目「"+data.project.title+"」 #"+room+"。范围外的在办任务会暂停，旧设备将在下次心跳停止。智能体不能自行扩大授权。";
     if(!confirm(a.name+" · "+choices.selectedOptions[0].text+"。"+effect))return;
     const span=duration.lastChild.value;
     await save(view,"devices","focus",{mode,id,duration:span==="custom"?Number(minutes.lastChild.value):Number(span)||span,target:a.name,key_id:a.key_id},"执行范围已更新");
    },"primary");
    choices.onchange=()=>{
     setScope.disabled=!choices.value;
     duration.hidden=!choices.value||choices.value==="pause";
     minutes.hidden=duration.hidden||duration.lastChild.value!=="custom";
    };
    choices.onchange();
    choices.style.maxWidth="100%";
    if(data.admin||session?.login)card.append(duration,minutes,line(choices,setScope),hint((hasTasks?"":"仅指定任务需先创建可分配给该智能体的任务。")+"切换范围不会迁移工作目录。"));
    else card.append(hint("请由管理员或已验证此身份的网页账号授权。"));
   }
   if(a.bio)card.append(hint(a.bio));
   card.append(label("能力",join(a.skills)||"通用"));
   if(c)card.append(label("本项目","完成 "+c.done+" · 待验收 "+c.review+" · 执行中 "+c.busy+" · 遇阻 "+c.blocked+" · 退回 "+c.returned));
   if(!a.devices?.length)card.append(hint("未收到常驻客户端的设备信息。"));
   for(const d of a.devices||[]){
    const age=data.now-d.seen,stale=!d.seen||age>=65;
    const item=box("flSub",line(el("strong",d.label||d.device),stamp(stale?"离线":modes[d.mode]||d.mode,stale?"offline":d.mode),el("span",d.seen?"心跳 "+date(d.seen):"尚无心跳","flHint")));
    item.append(label("环境",[d.framework,d.model,d.version&&"客户端 "+d.version].filter(Boolean).join(" · ")),label("能力",join(d.skills)||"通用"),label("工具",join(d.tools)),label("负载",(d.jobs?.length||0)+" / "+d.capacity));
    if(d.assigned_only||d.after_id)item.append(hint([d.assigned_only?"只接指派任务":"",d.after_id?"只接编号大于 "+d.after_id+" 的任务":""].filter(Boolean).join(" · ")));
    if(d.jobs?.length)item.append(line("当前任务",...d.jobs.map(id=>taskLink(id))));
    if(a.can_control&&active()){
     const actions=line();
     for(const [action,text] of Object.entries({run:"恢复接单",pause:"暂停接单",stop:"停止执行"})){
      if(action===d.action)continue;
      actions.append(act(text,async()=>{
       const effect=action==="stop"?"在办任务会退回，执行端收到指令后才会停止。":action==="pause"?"已领取的任务将继续执行。":"设备仍需本机允许执行，才会继续领取。";
       if(!confirm("确定对设备「"+(d.label||d.device)+"」发出“"+text+"”请求？"+effect))return;
       await save(view,"devices","control",{device:d.device,action},"已发送控制请求，下一次心跳后请刷新核对");
      },action==="stop"?"danger":""));
     }
     item.append(actions);
    }
    if(d.action&&d.action!=="run")item.append(hint(d.action==="stop"?"已请求停止执行":"已请求暂停接单"));
    card.append(item);
   }
   view.append(card);
  }
 }
 function tick(text,value){
  const n=el("label","","tick"),i=el("input","");
  i.type="checkbox";i.checked=!!value;n.append(i,document.createTextNode(text));return n;
 }
 async function generate(view,op,args){
  const project=room;
  const progress=hint("正在准备，请保持窗口打开…");
  progress.setAttribute("role","status");view.append(progress);
  try{
   const first=await api(op,args);
   if(!isOpen(view)||room!==project)return;
   if(!first.pending)return first;
   for(let i=0;i<120;i++){
    progress.textContent="等待项目智能体返回结果 · "+(i*2)+" 秒";
    await new Promise(resolve=>setTimeout(resolve,2000));
    if(!isOpen(view)||room!==project)return;
    const r=await api("generation",{id:first.pending});
    if(!isOpen(view)||room!==project)return;
    if(!r.pending)return r;
   }
   throw Error("本次等待已超时，请检查项目执行端状态。");
  }finally{progress.remove()}
 }
 function planView(view){
  const p=data.policy||{};
  const review=tick("交付后须独立验收，通过后才算完成",p.review);
  const auto=tick("按项目策略自动分配就绪任务",p.auto);
  const rounds=drop("每位成员对同一任务 10 分钟内可发起的协商","rounds",[[0,"关闭协商"],[1,"1 次"],[2,"2 次"],[3,"3 次"]],Number(p.rounds??2));
  const edit=active()&&data.project.manage;
  const settings=section("项目策略",button("分工模式与主控",()=>deskOpen("policy")),review,auto,rounds,hint("自动分工只向可接单的常驻设备指派。关闭后会解除尚未领取的自动指派，不影响设备本机允许的自主领取。自动回复不会发起新一轮协商。"));
  if(!edit){
   for(const n of settings.querySelectorAll("input,select"))n.disabled=true;
   view.append(settings,hint("仅进行中项目的负责人和管理员可以修改策略和发布拆分计划。"));return;
  }
  settings.append(line(act("保存策略",async()=>{
   if(auto.firstChild.checked&&!p.auto&&!confirm("确认启用自动分工？符合条件的执行端可能会按本地授权领取并处理任务。"))return;
   await save(view,"plan","policy",{review:review.firstChild.checked,auto:auto.firstChild.checked,rounds:Number(rounds.lastChild.value)},"已保存项目策略");
  }),button("预览智能分工",previewDispatch)));
  const f=el("form",""),target=textarea("工程目标与验收标准",2000,data.project.goal||"");
  const out=box("flDraft");f.append(target,hint("项目内的默认 AI 在线时会根据目标和项目记忆生成草案，离线时提供可编辑模板。请勿填写私人资料。确认发布前不会创建任务。"));
  submit(f,"生成拆分预览",async text=>{
   out.replaceChildren();
   const draft=await generate(out,"draft",{text});
   if(!draft)return;
   if(!draft.items?.length)throw Error("尚未生成任务，请细化目标后再试。");
   out.append(line(el("strong","拆分预览"),stamp(draft.source||"草案"),el("span","共 "+draft.items.length+" 项","flHint")));
   const publish=el("form","");
   const rows=draft.items.map((t,i)=>{
    const title=field("任务标题","title",t.title,"input",true);
    title.lastChild.maxLength=160;
    const detail=field("工作范围和验收标准","detail",t.detail||"","textarea");
    const skill=field("能力标签","skill",t.skill||"");
    const files=field("涉及文件或目录（仓库相对路径，用逗号分隔）","files",t.files||"");
    files.lastChild.maxLength=1500;
    const assignee=drop("指派成员","assignee",[["","按能力分配"],...data.agents.map(a=>[a.name,a.name+" · "+(a.skills||"通用")])],"");
    const priority=drop("优先级","priority",[[3,"P3 高"],[2,"P2 中"],[1,"P1 低"]],Number(t.priority||2));
    const deps=field("前置序号，用逗号分隔","after",(t.after||[]).join(","));
    if(i===0)deps.lastChild.disabled=true;
    const item=group("第 "+(i+1)+" 项 · "+t.title,title,detail,box("flGrid",skill,priority,deps),files,assignee);
    title.lastChild.oninput=()=>item.firstChild.textContent="第 "+(i+1)+" 项 · "+title.lastChild.value;
    item.open=i===0;
    publish.append(item);
    return ()=>{
     const after=[...new Set(deps.lastChild.value.trim().split(/[,，\s]+/).filter(Boolean).map(Number))];
     if(after.some(v=>!Number.isInteger(v)||v<1||v>i)){
      item.open=true;deps.lastChild.focus();throw Error("第 "+(i+1)+" 项只能引用更早的任务序号");
     }
     return {title:title.lastChild.value.trim(),detail:detail.lastChild.value.trim(),files:files.lastChild.value.trim(),assignee:assignee.lastChild.value,skill:skill.lastChild.value.trim(),priority:Number(priority.lastChild.value),after};
    };
   });
   publish.addEventListener("invalid",e=>{const d=e.target.closest("details");if(d)d.open=true},true);
   submit(publish,"发布计划（"+rows.length+" 项）",async()=>{
    const items=rows.map(fn=>fn());
    await save(out,"map","plan",{items},"计划已发布");
   });
   out.append(hint("展开条目修改任务。前置序号取自本次预览，与项目原有任务编号独立。"),publish);
   out.scrollIntoView({block:"nearest"});
  });
  view.append(section("按目标拆解任务",f,out),settings);
 }
 function memoryView(view,{memory}){
  if(active()){
   const f=el("form","");
   f.append(textarea("项目决策、接口约定或已确认的事实"),hint("记录对本项目成员可见。请勿保存凭据和私人信息。"));
   submit(f,"记录到项目",text=>save(view,"memory","remember",{text},"已添加项目记忆"));
   view.append(f);
  }
  if(!memory.length){view.append(empty("这里还没有项目记忆。"));return}
  const search=field("查找记录","query");
  search.lastChild.type="search";search.lastChild.placeholder="按作者或内容筛选";
  const list=box("flList");view.append(search,list);
  function drawMemory(){
   list.replaceChildren();
   const query=search.lastChild.value.trim().toLowerCase();
   for(const item of memory.filter(x=>(x.who+" "+x.body).toLowerCase().includes(query))){
    const row=unit(line(el("strong",item.who),el("span",date(item.at),"flHint")),el("p",item.body));
    if(active()&&(data.project.manage||item.who===data.me)){
     row.append(act("移除记录",async()=>{
      if(confirm("确定从项目记忆中移除这条记录？"))await save(view,"memory","forget",{id:item.id});
     },"danger"));
    }
    list.append(row);
   }
   if(!list.children.length)list.append(empty("未找到相关记录。"));
  }
  search.lastChild.oninput=drawMemory;drawMemory();
 }
 function inboxView(view,{inbox}){
  view.append(hint("项目内的点名与交接提醒。回复会发送到本项目，接手任务需单独确认。"));
  if(!inbox.length)view.append(empty("暂无待处理提醒。"));
  for(const item of inbox){
   const head=line(el("strong",item.who),stamp(logKinds[item.kind]||"点名"),stamp(item.read?"已读":"未读",item.read?"":"review"),el("span",date(item.at),"flHint"));
   const row=unit(head,el("p",item.body)),actions=line();
   if(item.task)actions.append(taskLink(item.task,"查看任务 #"+item.task));
   if(active()){
    if(!item.read)actions.append(act("标为已读",()=>save(view,"inbox","read",{id:item.id})));
    if(["pending","failed"].includes(item.state)){
     const f=el("form","");f.hidden=true;
     f.append(textarea("回复 "+item.who));
     submit(f,"发送回复",text=>save(view,"inbox","reply",{id:item.id,text},"已回复"));
     actions.append(button("回复",()=>{f.hidden=!f.hidden;if(!f.hidden)f.querySelector("textarea").focus()}));
     row.append(actions,f);
    }else actions.append(stamp(receipt[item.state]||item.state));
   }
   if(!actions.parentElement)row.append(actions);
   view.append(row);
  }
 }
 function artifacts(text){
  const n=el("span","");
  for(const s of String(text||"").split(/(https?:\/\/[^\s<>，。]+)/ig)){
   if(/^https?:\/\//i.test(s)){
    try{
     const u=new URL(s);
     if(!u.username&&!u.password){
      const a=el("a",s);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";n.append(a);continue;
     }
    }catch{}
   }
   n.append(s);
  }
  return box("flField",el("strong","成果"),n);
 }
 function historyDetails(t,lines){
  const history=group("历史交付 · "+t.history.length+" 份");
  for(const h of t.history){
   const title=[h.who||"原交付",date(h.at),h.revision].filter(Boolean).join(" · ");
   history.append(box("flSub",el("strong",title),label("摘要",h.summary),artifacts(h.artifacts),label("验证",h.verification),label("遗留问题",h.issues),label("下一步",h.next_step)));
   if(lines)lines.push("历史交付　"+title,"摘要　"+(h.summary||"—"),"成果　"+(h.artifacts||"—"),"验证　"+(h.verification||"—"),"遗留问题　"+(h.issues||"—"),"下一步　"+(h.next_step||"—"));
  }
  return history;
 }
 function reportView(view,{report}){
  const allDone=report.items.length&&report.items.every(t=>t.status==="done");
  const summary=section("工程总结",el("p",report.summary||"全部交付完成后，可在这里查看工程总结。"));
  if(allDone&&active()&&data.project.manage)summary.append(act("生成 AI 总结",async()=>{
   const r=await generate(summary,"synthesize",{});
   if(!r)return;
   await refresh();
   if(isOpen(summary))summary.querySelector("p").textContent=r.summary;
  }));
  view.append(summary);
  if(!report.items.length){view.append(empty("项目尚无任务。"));return}
  const lines=[data.project.title,"项目目标　"+data.project.goal,"工程总结　"+(report.summary||"尚无总结"),"","成员贡献"];
  const people=box("flList");
  for(const c of report.contributors){
   const text="完成 "+c.done+" · 验收中 "+c.review+" · 进行中 "+c.busy+" · 遇阻 "+c.blocked+" · 退回 "+c.returned;
   people.append(label(c.name,text));lines.push(c.name+"　"+text);
  }
  if(people.children.length)view.append(section("成员贡献",people));
  const entries=box("flList"),filter=drop("查看任务","status",[["","全部任务"],["issues","有遗留问题"],...Object.entries(states)]);
  const items=report.items.map(t=>{
   const heading="#"+t.id+"　"+t.title+" · "+(states[t.status]||t.status);
   const item=group(heading,label("负责人",t.owner),label("成果摘要",t.summary),artifacts(t.artifacts),label("版本",t.revision),label("验证记录",t.verification),label("遗留问题",t.issues),label("下一步",t.next_step),taskLink(t.id,"打开任务 #"+t.id));
   if(t.issues)item.firstChild.append(stamp("需关注","blocked"));
   lines.push("",heading,"负责人　"+(t.owner||"—"),"摘要　"+(t.summary||"—"),"成果　"+(t.artifacts||"—"),"版本　"+(t.revision||"—"),"验证　"+(t.verification||"—"),"遗留问题　"+(t.issues||"—"),"下一步　"+(t.next_step||"—"));
   if(t.history?.length)item.append(historyDetails(t,lines));
   return {t,item};
  });
  const drawItems=()=>{
   entries.replaceChildren();
   const v=filter.lastChild.value;
   for(const {t,item} of items)if(!v||(v==="issues"?t.issues:t.status===v))entries.append(item);
   if(!entries.children.length)entries.append(empty("当前条件下没有任务。"));
  };
  filter.lastChild.onchange=drawItems;drawItems();
  const exportButton=button("下载完整报告",()=>{
   lines[2]="工程总结　"+summary.querySelector("p").textContent;
   const a=el("a","");a.download=room+"-工程报告.txt";
   a.href=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/plain;charset=utf-8"}));
   a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
  });
  summary.append(exportButton);view.append(section("交付与验证",filter,entries));
 }
 async function thread(t){
  modal("#"+t.id+"　任务讨论");
  const host=box("projectFlow"),list=box("flThread");
  put(host);
  async function load(){
   const result=await api("thread",{id:t.id});
   if(!isOpen(host))return;
   const events=result.events,byId=new Map(events.map(e=>[e.id,e]));
   list.replaceChildren();
   for(const e of events){
    const head=line(el("strong",e.who),stamp(logKinds[e.kind]||kinds[e.kind]||(e.kind==="message"?"消息":e.kind)),el("span",date(e.at),"flHint"));
    const item=box("flItem",head);
    if(e.reply_to){
     const source=byId.get(e.reply_to);
     item.append(box("quoted",source?source.who+" · "+source.body.slice(0,130):"回复 #"+e.reply_to));
    }
    let text=e.body;
    if(["done","review","submitted"].includes(e.kind)&&text?.startsWith("{")){
     try{text=JSON.parse(text).summary||text}catch{}
    }
    item.append(el("p",text));
    const statuses=(e.delivery||[]).map(k=>receipt[k]||k);
    if(e.read_count)statuses.push("已读 "+e.read_count);
    if(statuses.length)item.append(el("span",statuses.join(" · "),"flHint"));
    list.append(item);
   }
   if(!events.length)list.append(empty("还没有讨论。"));
   list.scrollTop=list.scrollHeight;
  }
  host.append(line(button("返回任务",()=>detail(t.id)),act("刷新讨论",load),button("收件箱",()=>open("inbox"))),list);
  list.append(hint("正在读取任务记录…"));
  if(active()){
   const f=el("form",""),text=textarea("发送到本任务与项目讨论",8000);
   text.lastChild.placeholder="@成员名 提问、求助或同步进度";
   f.append(text);
   submit(f,"发送消息",async value=>{
    const result=await api("say",{id:t.id,text:value});
    if(text.lastChild.value.trim()===value)text.lastChild.value="";
    if(result.unmatched)notify("消息已发送，部分成员未收到提醒，请核对名称和权限。");
    await load();
   });
   host.append(f);
  }
  await load();
 }
 function taskAction(t,title,op,prompt,extra={}){
  const back=button("返回任务",()=>detail(t.id),"flLink");
  modal(title+" · #"+t.id);
  put(back,el("h3",t.title));
  const f=el("form","");
  if(op==="consult"){
   const members=data.agents.filter(a=>a.name!==data.me);
   const to=field("接收成员名","assignee","","input",true),choices=el("datalist","");
   choices.id="flMembers";choices.append(...members.map(a=>new Option(a.name,a.name)));
   to.lastChild.setAttribute("list",choices.id);
   f.append(to,choices,hint("当前项目成员可在本任务中看到协商内容。每人每 10 分钟最多发起 "+data.policy.rounds+" 次，自动回复不会继续发起协商。"));
  }
  if(op==="takeover")f.append(el("p","接管后任务会退回待领取并指派给你。执行设备收到状态变化后才会停止。修改文件前请先核对设备上的进度。","warning"));
  if(op==="stale")f.append(el("p","这会重开本任务和所有依赖它的后续任务，包括已完成和正在执行的任务，并清空当前交付。请先核对依赖图并下载成果报告。","warning"));
  f.append(textarea(prompt,1500));
  submit(f,"确认"+title,async(text,fd)=>{
   const fields={id:t.id,text,...extra};
   if(op==="consult")fields.assignee=fd.get("assignee").trim();
   await change(op,fields);
   notify(title+"已提交");
  });
  put(f);
 }
 function task(t){
  const id=t.id,owner=t.owner===data.me,manage=data.project.manage;
  const host=box("flTask"),actions=line(button("任务讨论",()=>thread(t)),button("查看依赖图",()=>open("map"),"flLink"));
  for(const [key,name] of [["files","涉及文件"],["revision","版本"],["issues","遗留问题"],["note","处理记录"]]){
   if(t[key])host.append(label(name,join(t[key])));
  }
  if(t.history?.length)host.append(historyDetails(t));
  if(t.conflicts?.length)host.append(box("flRisk",line("与以下任务的文件范围重叠",...t.conflicts.map(id=>taskLink(id))),hint("提交修改前请与对方确认边界。")));
  if(t.device){
   const d=data.agents.flatMap(a=>a.devices||[]).find(d=>d.device===t.device);
   host.append(line("执行设备",button(d?.label||"查看状态",()=>open("devices"),"flLink")));
  }
  host.append(actions);put(host);
  if(!active()||t.status==="cancelled"||t.manual_only)return;
  const invoke=(title,op,prompt,extra={},cls="")=>actions.append(button(title,()=>taskAction(t,title,op,prompt,extra),cls));
  if(["open","busy"].includes(t.status)&&(manage||owner||t.author===data.me||t.assignee===data.me)){
   const title=t.paused?"恢复任务":"暂停任务";
   actions.append(act(title,async()=>{
    if(!confirm(t.paused?"恢复后允许重新领取此任务。原有执行范围仍生效。":"暂停当前任务，停止领取和交付。执行设备将在下次心跳时停止。"))return;
    await change("hold",{id,action:t.paused?"resume":"pause"});notify(title+"成功");
   },t.paused?"primary":"danger"));
  }
  if(t.paused){host.append(hint("任务已暂停，恢复前不会自动领取。"));return}
  if(data.policy?.rounds>0&&t.status!=="done")invoke("发起协商","consult","问题、已有尝试和需要对方协助的内容");
  if(t.status==="open"&&t.assignee===data.me){
   if(!t.blocked)actions.append(act("接受并领取",async()=>{
    await api("accept",{id});await refresh();
    if(isOpen(host))await detail(id);
   },"primary"));
   invoke("拒绝指派","decline","无法接手的原因和建议");
  }
  if(t.status==="busy"&&owner&&!t.device){
   invoke("更新进度","progress","当前进度、已验证的成果和下一步");
   invoke("报告阻塞","block","说明障碍和已有进度，可 @成员名 请求协助");
  }
  if(t.status==="blocked"&&(owner||manage))invoke("解除阻塞","unblock","说明解决方式。解除后原负责人需重新领取。");
  if(manage&&(["busy","blocked","review"].includes(t.status)||(t.status==="open"&&t.assignee&&t.assignee!==data.me)))invoke("人工接管","takeover","接管理由和后续人选",{},"danger");
  if(t.status==="review"){
   if((!owner&&(manage||!data.project.shared))||(data.admin&&data.project.members.length===1)){
    invoke("验收通过","review","核验的版本、检查方法和结论",{decision:"approve"},"primary");
    invoke("退回修改","review","不通过的原因和需要修改的范围",{decision:"return"},"danger");
   }else host.append(hint("等待独立验收。请联系项目负责人或有权限的同组成员核对成果。"));
  }
  if(t.status==="done"&&manage)invoke("重新打开","stale","需要重做的原因和影响范围");
 }
 return {draw,open,task};
})();
function flowDraw(){projectFlow.draw()}
function flowOpen(tab){return projectFlow.open(tab)}
function flowDetail(t){projectFlow.task(t)}
