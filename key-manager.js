"use strict";
// Only directory handles deliberately authorized on this browser are remembered.
async function managedDirectory(action="read",folder){
 const db=await new Promise((resolve,reject)=>{
  const request=indexedDB.open("agent-hub-key-cleanup",1);
  request.onupgradeneeded=()=>request.result.createObjectStore("folders");
  request.onsuccess=()=>resolve(request.result);
  request.onerror=()=>reject(request.error);
 });
 try{
  return await new Promise((resolve,reject)=>{
   const tx=db.transaction("folders",action==="read"?"readonly":"readwrite"),store=tx.objectStore("folders");
   const req=action==="read"?store.get("active"):action==="forget"?store.delete("active"):store.put(folder,"active");
   tx.oncomplete=()=>resolve(req.result);
   tx.onabort=()=>reject(tx.error||Error("无法保存目录授权"));
  });
 }finally{db.close()}
}
async function retirementList(){
 const r=await fetch("./revocations",{credentials:"omit",cache:"no-store",redirect:"error"});
 if(!r.ok)throw Error("未取得失效记录，未删除文件");
 const doc=await r.json(),valid=items=>Array.isArray(items)&&items.every(v=>typeof v==="string"&&/^[0-9a-f]{64}$/.test(v));
 if(doc.version!==1||!valid(doc.tags)||!valid(doc.expired))throw Error("失效记录不完整，未删除文件");
 return new Map([...doc.expired.map(t=>[t,"到期未使用"]),...doc.tags.map(t=>[t,"已撤销"])]);
}
async function inspectKeys(source){
 const retired=await retirementList(),groups=new Map(),invalid=[];
 async function add(name,handle){
  try{
   const file=handle.kind==="file"?await handle.getFile():handle;
   const tag=await localKeyId(file,true);
   if(!groups.has(tag))groups.set(tag,{tag,reason:retired.get(tag),files:[]});
   groups.get(tag).files.push({handle,name,tag});
  }catch{invalid.push(name)}
 }
 if(Array.isArray(source)){
  for(const file of source)await add(file.name,file);
 }else{
  if(source.name!=="agent-hub")throw Error("请选择名为 agent-hub 的专用目录");
  for await(const [name,handle] of source.entries())
   if(handle.kind==="file"&&name.endsWith(".key"))await add(name,handle);
 }
 const all=Array.from(groups.values());
 return {all,invalid,dead:all.filter(g=>g.reason).flatMap(g=>g.files),copies:all.filter(g=>!g.reason&&g.files.length>1)};
}
async function stillMatches(folder,item){
 const current=await folder.getFileHandle(item.name);
 return await current.isSameEntry(item.handle)&&await localKeyId(await current.getFile(),true)===item.tag;
}
async function removeKeys(folder,items,keeper=null){
 let count=0;
 for(const item of items){
  try{
   if(keeper&&(keeper.name===item.name||keeper.tag!==item.tag||!await stillMatches(folder,keeper)))continue;
   if(!await stillMatches(folder,item))continue;
   await folder.removeEntry(item.name);count++;
  }catch{/* Access changed, file moved or another device already synchronized. */}
 }
 return count;
}
let syncRunning=false;
function syncMessage(text){
 const state=$("syncKeyState");
 if(state)state.textContent=text;
}
async function syncRetired(){
 if(syncRunning||!window.showDirectoryPicker||!window.indexedDB)return;
 syncRunning=true;
 try{
  const folder=await managedDirectory();
  if(!folder){syncMessage("此浏览器未开启自动清理。");return}
  if(folder.name!=="agent-hub"||await folder.queryPermission({mode:"readwrite"})!=="granted"){
   syncMessage("目录授权已暂停，请重新开启。");return;
  }
  const {dead,invalid}=await inspectKeys(folder);
  const active=await managedDirectory();
  if(!active||!await active.isSameEntry(folder))return;
  const count=await removeKeys(folder,dead);
  syncMessage("已开启 · "+new Date().toLocaleTimeString()+" 已清理 "+count+" 个，跳过 "+(invalid.length+dead.length-count)+" 个。");
  if(count)notify("已清理 "+count+" 个失效密钥文件");
 }catch{syncMessage("自动核对未完成，请检查网络和目录授权。")}
 finally{syncRunning=false}
}
function reportKeys(report,result,folder){
 const {all,invalid,dead,copies}=result;
 const extra=copies.reduce((n,g)=>n+g.files.length-1,0);
 report.replaceChildren(el("strong","失效 "+dead.length+" 个 · 其他重复副本 "+extra+" 个 · 无法识别 "+invalid.length+" 个"));
 for(const group of all){
  const row=el("div","","matchRow");
  const label=group.reason||"未列入失效记录";
  row.append(el("strong",label+(group.files.length>1?" · 同一密钥 "+group.files.length+" 份":"")));
  for(const f of group.files)row.append(el("span",f.name));
  if(folder&&!group.reason&&group.files.length>1){
   const choice=drop("选择保留的文件","keep",group.files.map((f,i)=>[String(i),f.name]),"0");
   const trim=button("删除该组多余副本",async()=>{
    const keep=group.files[Number(choice.lastChild.value)],others=group.files.filter(f=>f!==keep);
    if(!confirm("保留 "+keep.name+"。以下文件可能仍被程序引用，确认删除？\n"+others.map(f=>f.name).join("\n")))return;
    trim.disabled=true;
    const n=await removeKeys(folder,others,keep);
    row.replaceChildren(el("strong","保留 "+keep.name+"，已删除 "+n+" 个，跳过 "+(others.length-n)+" 个。"));
   },"danger");
   row.append(choice,trim);
  }
  report.append(row);
 }
 if(invalid.length)report.append(el("p","未处理 · "+invalid.join("、")));
 if(!folder)report.append(el("p","多选文件仅供核对，请在文件管理器中按需清理。"));
}
function cleanupPanel(){
 modal("密钥管理");
 put(el("p","全站同步撤销和到期未使用的密钥。已注册的身份继续有效。文件名和密钥只在当前设备核对。"));
 const panel=el("section","","matchBox"),label=el("label","批量检查重复和失效文件"),files=el("input","");
 files.type="file";files.accept=".key";files.multiple=true;files.id="inspectKeys";label.htmlFor=files.id;
 const report=el("div","");report.id="keyReport";report.setAttribute("aria-live","polite");
 panel.append(label,files);put(panel);
 let revision=0;
 files.onchange=async()=>{
  const current=++revision;
  report.textContent="正在比对…";
  try{
   const result=await inspectKeys([...files.files]);
   if(current===revision)reportKeys(report,result);
  }catch(e){if(current===revision)report.textContent=e.message}
 };
 if(window.showDirectoryPicker){
  const status=el("p","");status.setAttribute("role","status");
  const choose=button("选择密钥目录",async()=>{
   const current=++revision;
   choose.disabled=true;
   try{
    const folder=await window.showDirectoryPicker({mode:"readwrite"});
    const result=await inspectKeys(folder);
    if(!status.isConnected||current!==revision)return;
    const {dead,invalid}=result;
    status.textContent="没有已确认失效的文件。";
    if(dead.length){
     if(confirm("确认删除以下已撤销或到期未使用的密钥文件？此操作无法撤销。\n"+dead.map(f=>f.name).join("\n"))){
      const n=await removeKeys(folder,dead);
      status.textContent="已删除 "+n+" 个文件，跳过 "+(invalid.length+dead.length-n)+" 个无法核对或已变化的文件。";
      reportKeys(report,await inspectKeys(folder),folder);return;
     }
     status.textContent="已取消，文件全部保留。";
    }
    reportKeys(report,result,folder);
   }catch(e){status.textContent=e.name==="AbortError"?"已取消":e.message}
   finally{choose.disabled=false}
  });
  put(el("p","选取 agent-hub 专用目录可确认删除失效文件，或选择一份保留并删除同组副本。"),choose,status);
 }
 put(report);
 if(window.showDirectoryPicker&&window.indexedDB){
  const state=el("p","正在检查授权…");state.id="syncKeyState";
  const start=button("开启此设备自动清理",async()=>{
   try{
    const folder=await window.showDirectoryPicker({mode:"readwrite"});
    if(folder.name!=="agent-hub")throw Error("请选择名为 agent-hub 的专用目录");
    if(!confirm("在此浏览器记住该目录？打开本站期间自动删除其中已撤销或到期未使用的 .key，包括同一密钥的全部失效副本。退出账号后仍可清理。"))return;
    await managedDirectory("save",folder);
    await syncRetired();
   }catch(e){state.textContent=e.name==="AbortError"?"已取消":e.message}
  },"primary");
  put(el("h3","浏览器自动清理"),el("p","授权一次后，页面打开且权限有效时约每分钟检查一次，仅处理 agent-hub 目录顶层的失效 .key。其他重复文件不会自动删除。"),
   start,button("停止并忘记目录",async()=>{await managedDirectory("forget");state.textContent="已停止并忘记目录。"}),state);
  syncRetired();
 }
 const link=el("a","下载清理工具 ↓");link.href="cleanup_keys.py";link.download="cleanup_keys.py";
 const py=/Windows/i.test(navigator.userAgent)?"py":"python3";
 put(el("h3","后台清理 · Windows / macOS / Linux"),el("p","不常开网页的设备可用 Python 3.9+。在工具所在目录执行，第一行预览，第二行每分钟清理。Ctrl+C 停止。"),
  link,el("pre",py+" cleanup_keys.py --downloads --expired\n"+py+" cleanup_keys.py --downloads --expired --apply --watch"),
  el("p","只检查个人目录 Documents/credentials/agent-hub/*.key 和 Downloads/agent-hub-*.key。每台设备单独开启。"));
}
window.addEventListener("DOMContentLoaded",()=>{
 $("cleanup").onclick=$("keyManager").onclick=cleanupPanel;
 syncRetired();
 setInterval(syncRetired,60000);
 document.addEventListener("visibilitychange",()=>{if(!document.hidden)syncRetired()});
});
