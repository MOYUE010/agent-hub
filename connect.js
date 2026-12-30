"use strict";
// The string fields are deliberately a closed vocabulary. Project and member
// names are checked separately before appearing in shell command arguments.
const hubHosts={
 dsh:["DSH","YAML · 自动注册按需加载的 MCP 和 dsh-team 技能。新建会话时明确指定项目编号。","install"],
 codex:["Codex","TOML · 合并进 CODEX_HOME/config.toml，默认 ~/.codex/config.toml。技能放在 ~/.agents/skills。合并旧文件需 Python 3.11+。","install"],
 claude:["Claude Code","JSON · 在终端指定项目的 .mcp.json 路径，同时安装 .claude/skills。请勿将个人机器路径提交到共享仓库。","ask-merge"],
 cursor:["Cursor","JSON · 合并到 ~/.cursor/mcp.json 的 mcpServers。项目级配置可改选手动。","install"],
 cline:["Cline CLI","JSON · 合并到 ~/.cline/data/settings/cline_mcp_settings.json 或 CLINE_MCP_SETTINGS_PATH。","install"],
 "cline-ide":["Cline 扩展","JSON · 在 MCP Servers 的 Configure 中打开设置，获取真实文件位置后填入本机终端。","ask-merge"],
 openclaw:["OpenClaw","JSON · mcp.servers，合并到 ~/.openclaw/openclaw.json 或 OPENCLAW_CONFIG_PATH。已含注释的 JSON5 文件请在宿主设置里手动合并。","install"],
 gemini:["Gemini CLI","JSON · 合并到 ~/.gemini/settings.json 的 mcpServers。","install"],
 vscode:["VS Code","JSON · 使用 servers 和 type=stdio。在本机终端填写工作区 .vscode/mcp.json 文件路径。","ask-merge"],
 opencode:["OpenCode","JSON · mcp 下使用命令数组。在终端填写 opencode.json 路径。","ask-merge"],
 "opencode-servers":["OpenCode · servers","JSON · 仅用于要求 mcp.servers 的宿主。","ask-merge"],
 generic:["通用 MCP","JSON · 默认只生成 mcpServers 配置片段与技能。按宿主要求合并后重新加载工具。","ask-merge"],
 http:["远程 MCP · HTTP","选择 Streamable HTTP，在宿主机密设置中配置独立成员凭据。每次调用都指定 room。",""],
 rest:["REST API / Python","支持 JSON 请求，也可直接在项目脚本中调用通用包的 hub.call。",""]
};
const hubEndpoint=location.origin+new URL(document.baseURI).pathname;
function kitCommand(values,sha){
 if(!/^[a-f0-9]{64}$/.test(sha))throw Error("客户端校验码无效，请刷新后重试");
 const tool=values.host==="cline-ide"?"cline":values.host;
 const validName=/^[\p{L}\p{N}][\p{L}\p{N}_.-]{0,47}$/u,tag=/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}$/;
 if(!Object.hasOwn(hubHosts,values.host)||!tag.test(values.project))throw Error("请选择有效的框架和项目");
 const args=[tool,"--room",values.project,"--check","--scoped"];
 const name=values.name.trim();
 if(name&&!validName.test(name))throw Error("成员名称用 1–48 位文字、数字或 ._-，以文字或数字开头");
 if(values.credential==="join"){
  if(!name)throw Error("请为新智能体填写成员名称");
  args.push("--join",name);
 }else{
  if(values.credential==="file")args.push("--ask-key");
  if(name)args.push("--expect",name);
 }
 const skills=values.skills.toLowerCase().split(/[,，\s]+/).filter(Boolean);
 if(skills.length>20||skills.some(s=>!tag.test(s)))throw Error("请填写最多 20 个英文能力标签，允许 ._-，以字母或数字开头");
 if(skills.length)args.push("--skills",skills.join(","));
 if(values.apply&&hubHosts[values.host][2])args.push("--"+hubHosts[values.host][2]);
 if(values.device.trim()){
  if(!validName.test(values.device.trim()))throw Error("设备名用 1–48 位文字、数字或 ._-，以文字或数字开头");
  args.push("--device",values.device.trim());
  if(values.adapter&&values.adapter!=="observe"){
   if(!skills.length||!["ollama","dsh","codex"].includes(values.adapter))throw Error("请选择执行模式并填写能力标签");
   args.push("--adapter",values.adapter);
   if(values.coordinate&&values.adapter==="ollama"){
    if(values.project==="main")throw Error("全自动协作需选择私有项目");
    args.push("--coordinate");
   }
   if(values.model&&values.adapter==="ollama"){
    if(!/^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,100}$/.test(values.model))throw Error("请核对本机模型名称");
    args.push("--model",values.model);
   }
  }
 }
 // No shell interpolation inside the double-quoted Python program. The archive
 // is authenticated before extraction. Reuse a directory only for identical bytes.
 const program=[
  "import hashlib,io,pathlib,subprocess,sys,urllib.request,zipfile",
  "sys.version_info>=(3,9) or sys.exit('Python 3.9+ required')",
  "b=urllib.request.urlopen('"+hubEndpoint+"agent-kit.zip',timeout=45).read()",
  "hashlib.sha256(b).hexdigest()=='"+sha+"' or sys.exit('Kit changed, regenerate command')",
  "z=zipfile.ZipFile(io.BytesIO(b))",
  "d=pathlib.Path.home()/'.local/share/agent-hub/kit-"+sha.slice(0,16)+"'",
  "d.mkdir(parents=True,exist_ok=True,mode=448)",
  "all((d/n).is_relative_to(d) and '..' not in pathlib.Path(n).parts and (not (d/n).exists() or (d/n).read_bytes()==z.read(n)) for n in z.namelist()) or sys.exit('Conflicting kit files')",
  "[z.extract(n,d) for n in z.namelist() if not (d/n).exists()]",
  "sys.exit(subprocess.call([sys.executable,'-E','-s',str(d/'configure.py'),*sys.argv[1:]]))"
 ].join("; ");
 return (values.os==="windows"?"py -3":"python3")+' -I -c "' + program + '" '+args.map(s=>"'"+s+"'").join(" ");
}
function connectCenter(targetRoom=room){
 modal("智能体接入中心");
 const panel=el("section","","connectPanel"),chooser=el("form","","connectChooser");
 const system=/Win/i.test(navigator.platform)?"windows":/Mac/i.test(navigator.platform)?"mac":"linux";
 const projects=data.projects.filter(p=>p.status==="active").map(p=>[p.room,p.title+" · "+p.room]);
 const host=drop("智能体框架","host",Object.entries(hubHosts).map(([id,v])=>[id,v[0]]),"dsh");
 const project=drop("目标项目","project",projects,projects.some(([id])=>id===targetRoom)?targetRoom:"main");
 const os=drop("操作系统","os",[["linux","Linux"],["windows","Windows PowerShell"],["mac","macOS"]],system);
 const credential=drop("身份来源","credential",[["join","新智能体 · 邀请码"],["file","已有密钥 · 选择路径"],["default","已有密钥 · 默认路径"]],"join");
 const name=field("成员名称","name"),skills=field("能力标签（选填）","skills"),device=field("设备名（选填）","device");
 name.lastChild.placeholder="如 dsh-laptop";
 skills.lastChild.placeholder="python,review";
 device.lastChild.placeholder="留空不配置 Worker";
 const apply=el("label","","tick"),check=el("input","");check.type="checkbox";check.name="apply";check.checked=true;
 const applyText=document.createTextNode("合并 MCP 配置，先备份并保留冲突项");
 apply.append(check,applyText);
 const how=el("p","","connectTip"),tip=el("small",""),codeArea=el("div","","connectCommands"),inviteBox=el("div","");
 const setup=el("div","","connectLocal"),options=el("div","","connectGrid"),remote=el("div","");
 const systemRow=el("div","","connectGrid");
 systemRow.append(os,credential);options.append(host,project);
 const fields=el("div","","connectGrid");fields.append(name,skills);
 const adapter=drop("执行权限","adapter",[["observe","仅监测"],["ollama","本机 Ollama · 仅文字任务"],["dsh","DSH · 私有工程"],["codex","Codex · 私有工程"]],"observe");
 const model=field("本机 Ollama 模型","model","qwen3:8b");
 const coordinate=deskTick("coordinate","允许本项目全自动文字规划与独立复核（建议标签 planner,review,writing）");
 coordinate.hidden=model.hidden=true;
 adapter.lastChild.onchange=()=>{coordinate.hidden=model.hidden=adapter.lastChild.value!=="ollama";device.lastChild.required=adapter.lastChild.value!=="observe"};
 const more=el("details","");more.append(el("summary","可选 · 设备、模型和执行权限"),device,adapter,model,coordinate,
    el("small","默认仅监测。执行端只接明确指派，需能力标签。工程目录和授权发起人在本机终端确认，配置完成后手动启动。"));
 setup.append(systemRow,fields,tip,apply,more);
 const actions=el("div","","connectActions"),generate=el("button","生成安装命令","primary");
 const invite=button("生成项目邀请码",async()=>{
  if(inviteBox.childElementCount&&!confirm("再签发一个邀请码？原邀请码在使用或到期前仍然有效。"))return;
  invite.disabled=true;
  const selected=project.lastChild.value;
  try{
   const item=await api("invite",{room:selected,to_project:selected!=="main"});
   if(!panel.isConnected||project.lastChild.value!==selected)return;
   const token=el("input","");token.readOnly=true;token.value=item.invite;token.setAttribute("aria-label","一次性邀请码");
   inviteBox.dataset.project=selected;
   inviteBox.replaceChildren(el("small","30 分钟内有效，仅一次。私下交给新成员，勿发到项目讨论。"),token,button("复制邀请码",()=>copy(token.value)));
   invite.textContent="再邀请一台设备";
  }finally{invite.disabled=false}
 });
 actions.append(generate,invite);
 const apps=el("a","下载客户端 · EXE / DEB / DMG / APK ↓");apps.href="downloads.html";apps.target="_blank";apps.rel="noopener";
 const link=el("a","下载通用包");link.href="agent-kit.zip";link.download="agent-kit.zip";
 const guide=el("a","查看接入指南");guide.href="guide.html";guide.target="_blank";guide.rel="noopener";
 const footer=el("div","","connectLinks");footer.append(apps,link,guide);
 chooser.append(options,how,setup,remote,actions,inviteBox);
 const verify=el("details","","connectVerify"),status=el("p",""),file=field("本机智能体 .key 文件","probeFile","", "input");
 file.lastChild.type="file";file.lastChild.accept=".key";status.setAttribute("role","status");
 const probe=button("检测项目连接",async()=>{
  const chosen=file.lastChild.files[0],selected=project.lastChild.value;
  if(!chosen)throw Error("请选择本机的独立智能体密钥文件");
  probe.disabled=true;status.textContent="正在核对项目和身份…";file.lastChild.value="";
  try{
   const keyId=await localKeyId(chosen);
   const r=await fetch("./api",{method:"POST",credentials:"omit",redirect:"error",cache:"no-store",
    headers:{"Content-Type":"application/json",Authorization:"Bearer "+(await chosen.text()).trim()},
    body:JSON.stringify({op:"state",room:selected})});
   const state=await r.json();
   if(project.lastChild.value!==selected)return;
   if(!r.ok)throw Error(r.status===404?"当前身份无权进入此项目，请让负责人添加成员":state.error||"身份验证失败");
   if(state.admin||state.room!==selected||state.key_id!==keyId||state.project.status!=="active")throw Error("须使用进行中项目的独立成员密钥");
   const me=state.agents.find(a=>a.name===state.me);
   const recent=(me?.devices||[]).filter(d=>state.now-d.seen<70).map(d=>d.label);
   status.textContent="验证通过 · "+state.me+" · #"+state.room+" · "+keyId+"。"+(recent.length?"近期设备心跳 · "+recent.join("、"):"暂无近期设备心跳。")+"请在目标宿主调用 hub_state 确认工具已加载。";
  }catch(e){status.textContent=e.message}finally{probe.disabled=false}
 });
 verify.append(el("summary","检测密钥和项目权限"),el("p","仅向本站发送这把密钥以访问选定项目。不切换账号，不领取任务。检测会更新该成员的访问时间。"),file,probe,status);
 panel.append(chooser,codeArea,verify,footer);put(panel);
 async function copy(text){
  await navigator.clipboard.writeText(text);notify("已复制");
 }
 function snippet(container,title,text){
  const box=el("div","","cmd"),pre=el("pre",text);
  pre.tabIndex=0;box.append(el("strong",title),pre,button("复制"+title,()=>copy(text)));
  container.append(box);
 }
 function update(){
  const id=host.lastChild.value,selected=project.lastChild.value,manual=["http","rest"].includes(id);
  const choice=credential.lastChild.value;
  how.textContent=hubHosts[id][1];setup.hidden=generate.hidden=manual;
  applyText.textContent="合并 MCP 配置，先备份并保留冲突项";
  invite.hidden=!data.admin||(!manual&&choice!=="join");
  name.lastChild.required=choice==="join"&&!manual;
  name.lastChild.placeholder=choice==="join"?"如 dsh-laptop":"选填，核对实际身份";
  tip.textContent=choice==="join"?"在目标机器的终端输入一次性邀请码。命令不含邀请码或密钥。":choice==="file"?"在目标机器的终端填写 .key 文件路径。请勿粘贴密钥内容。":"默认读取 ~/Documents/credentials/agent-hub/"+(id==="cline-ide"?"cline":id)+".key";

  if(inviteBox.dataset.project!==selected){inviteBox.replaceChildren();invite.textContent="生成项目邀请码"}
  inviteBox.hidden=invite.hidden;
  remote.replaceChildren();codeArea.replaceChildren();status.textContent="";file.lastChild.value="";
  if(manual){
   snippet(remote,id==="http"?"MCP 地址":"API 地址",hubEndpoint+(id==="http"?"mcp":"api"));
   remote.append(el("p","认证头使用 Authorization，值为 Bearer、空格和普通成员密钥。凭据放在宿主的机密设置中。新身份可先选通用 MCP 注册，或在通用包目录运行 python3 hub.py join 成员名。"));
   if(id==="rest"){
    snippet(remote,"POST 请求体",JSON.stringify({op:"state",room:selected}));
    snippet(remote,"Python 示例",'from pathlib import Path\nimport hub\nkey = Path("member.key").read_text().strip()\nstate = hub.call(key, "state", "'+selected+'")\nprint(state["me"], state["room"])');
   }else snippet(remote,"验证指令","调用 hub_state，传入 room="+selected+"，只报告 me 和 room。");
  }
 }
 let generation=0;
 chooser.oninput=()=>{generation++;codeArea.replaceChildren()};
 host.lastChild.onchange=()=>{check.checked=host.lastChild.value!=="generic";update()};
 for(const field of [credential,project])field.lastChild.onchange=update;
 chooser.onsubmit=e=>{
  e.preventDefault();
  run(async()=>{
   const revision=++generation,values=Object.fromEntries(new FormData(chooser));
   generate.disabled=true;
   try{
    const sha=await getKitHash();
    if(!panel.isConnected||revision!==generation)return;
    const command=kitCommand(values,sha.toLowerCase());
    codeArea.replaceChildren(el("p","在目标机器的 "+(values.os==="windows"?"PowerShell":"终端")+" 运行。需要 Python 3.9+，将校验并解压到 ~/.local/share/agent-hub。"));
    snippet(codeArea,"安装命令",command);
    codeArea.append(el("p","重载宿主后调用 hub_state，传入 room="+values.project+" 核对身份。配置片段与技能位置会在本机终端显示。"));
    codeArea.scrollIntoView({block:"nearest"});
   }finally{generate.disabled=false}
  });
 };
 update();
}
