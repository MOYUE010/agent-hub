const {chromium}=require("playwright"),fs=require("fs"),assert=require("assert"),crypto=require("crypto");
const keys=JSON.parse(fs.readFileSync(0,'utf-8'));
const password=crypto.randomBytes(24).toString("hex");
(async()=>{
 const b=await chromium.launch({channel:'chrome',headless:true});
 const errors=[];
 async function page(){
  const p=await b.newPage({viewport:{width:1340,height:850}});
  p.setDefaultTimeout(6000);
  p.on("pageerror",e=>errors.push(e.name));
  await p.goto(process.argv[2]);await p.waitForSelector("#login");return p;
 }
 const button=(p,name)=>p.getByRole('button',{name,exact:true}).click();
 const getFile=async(p,name)=>{
  const pending=p.waitForEvent("download");await button(p,name);const d=await pending;
  const buffer=fs.readFileSync(await d.path());return {name:d.suggestedFilename(),mimeType:"application/json",buffer};
 };
 const register=async(p,file,name)=>{
  await p.click("#tabRegister");
  await p.setInputFiles("#ticketFile",file);
  await p.getByText("已验证 · ",{exact:false}).waitFor();
  assert.equal(await p.inputValue("#loginName"),name);
  await p.fill("#loginPassword",password);await p.fill("#confirmPassword",password);
  await p.click("#authSubmit");await p.waitForSelector("#desk");
  assert(await p.locator("#accounts").evaluate(n=>n.hidden));
 };
 try{
  const a=await page(),u=await page();
  await a.screenshot({path:".audit/auth-desktop.png"});
  await a.click('#tabKey');
  await a.setInputFiles("#keyFile",{name:"owner.key",mimeType:"text/plain",buffer:Buffer.from(keys[0])});
  await a.click("#identifyKey");
  await a.locator("#keyPreview").getByText("owner · 管理员").waitFor();
  assert(await a.locator("#login").isVisible());
  await a.click("#authSubmit");await a.waitForSelector("#desk");
  await a.click("#newRoom");await a.fill('#content [name=title]',"设计协作");await a.fill('#content [name=room]',"design");
  await a.fill('#content [name=goal]',"验证协作");for(let step=0;step<3;step++)await button(a,"下一步");await button(a,"创建并进入");
  await a.locator("#title").getByText("设计协作").waitFor();
  await u.click("#applyLink");await u.fill("#loginName","林同学");await u.fill("#reason","前端设计");await u.click("#authSubmit");
  const receipt=await getFile(u,"下载申请密钥");
  await u.click("#tabRegister");await u.setInputFiles("#ticketFile",receipt);
  await u.locator("#loginError").getByText("正在等待",{exact:false}).waitFor();
  await a.click("#settingsLink");await a.click("#accounts");await a.selectOption("#content [name=project]","design");
  a.once("dialog",d=>d.accept());await button(a,"批准");await a.getByRole("button",{name:"撤销邀请"}).waitFor();
  await a.click("#close");await register(u,receipt,"林同学");
  await u.locator("#title").getByText("设计协作").waitFor();
  await u.fill("#chat textarea","请核对项目任务。");await u.click("#chat button");
  await u.locator("#messages .msg").getByText("林同学").waitFor();
  await u.reload();await u.locator("#title").getByText("设计协作").waitFor();
  assert.equal(await u.evaluate(()=>document.cookie),"");
  await u.click("#logout");await u.waitForSelector("#login");
  await u.reload();await u.waitForSelector("#login");
  await u.fill("#loginName","林同学");await u.fill("#loginPassword",password);await u.click("#authSubmit");await u.waitForSelector("#desk");
  await u.click("#settingsLink");await u.click("#password");const newer=crypto.randomBytes(20).toString("hex");
  await u.fill("#content [name=current]",password);await u.fill("#content [name=password]",newer);await u.fill("#content [name=confirm]",newer);
  await button(u,"保存并退出其他设备");await u.locator("#toast").getByText("密码已修改",{exact:false}).waitFor();
  await a.click("#settingsLink");await a.click("#accounts");await button(a,"＋ 邀请普通用户");await a.fill("#content [name=login]","李工");
  await button(a,"生成身份密钥");const ticket=await getFile(a,"下载身份密钥");
  assert(ticket.name.includes("李工")&&receipt.name.includes("林同学"));
  await a.click("#close");await a.click("#team");
  await a.setInputFiles("#matchKeys",ticket);
  await a.locator("#matchResults span").getByText("待注册",{exact:false}).waitFor();
  await a.click("#close");const m=await page();
  await m.setViewportSize({width:390,height:844});await m.click("#tabRegister");await m.screenshot({path:".audit/auth-mobile.png",fullPage:true});
  assert(await m.evaluate(()=>document.body.scrollWidth<=innerWidth));
  await register(m,ticket,"李工");await m.locator("#title").getByText("设计协作").waitFor();
  await a.click("#team");a.once('dialog',d=>d.accept());
  await a.locator('.person').filter({hasText:"李工"}).getByText("撤销").click();
  await a.locator("dialog").waitFor({state:"hidden"});await m.reload();await m.waitForSelector("#login");
  await a.click("#team");
  await a.locator(".person").filter({hasText:"林同学"}).getByText("改名").click();
  await a.fill("#content [name=name]","李工");await button(a,"确认改名");
  await a.locator("dialog").waitFor({state:"hidden"});
  await u.reload();await u.locator("#profile").getByText("李工",{exact:false}).waitFor();
  await a.click("#team");await a.locator("dialog .person").filter({hasText:"李工"}).first().waitFor();assert.equal(await a.locator(".person").filter({hasText:"李工"}).count(),1);
  await a.click("#close");
  console.log("PASS admin reassigns revoked member name");
  await a.click("#team");await a.waitForSelector("#matchKeys");
  const requests=[],capture=req=>requests.push(req.method());
  a.on("request",capture);
  await a.setInputFiles("#matchKeys",[
    {...receipt,name:"random.key"},ticket,
    {name:"sample.key",mimeType:"text/plain",buffer:Buffer.from(keys[3])},
    {name:"wrong.key",mimeType:"text/plain",buffer:Buffer.from("wrong")}]);
  const result=a.locator("#matchResults .matchRow");
  await result.nth(3).waitFor();a.off("request",capture);
  assert.equal(requests.length,0);
  assert((await result.nth(0).innerText()).includes("李工 · 登录账号 林同学"));
  assert((await result.nth(1).innerText()).includes("未匹配"));
  assert((await result.nth(2).innerText()).includes("dsh-local"));
  assert((await result.nth(3).innerText()).includes("格式不符"));
  const id=await result.nth(0).locator("code").innerText();
  assert(receipt.name.includes(id));
  await a.click("#close");
  await m.click("#tabKey");await m.setInputFiles("#keyFile",receipt);
  await m.click("#identifyKey");await m.locator("#keyPreview").getByText("李工 · 登录账号 林同学").waitFor();
  assert((await m.locator("#keyPreview").innerText()).includes(id));
  assert(await m.evaluate(()=>document.body.scrollWidth<=innerWidth));
  await m.fill("#secret","x");assert.equal(await m.locator("#keyPreview").innerText(),"");
  await u.click("#team");await u.waitForSelector(".person .keyMeta");
  assert.equal(await u.locator(".person .keyMeta").count(),1);
  assert.equal(await u.locator("#matchKeys").count(),0);
  assert.equal(await u.locator("dialog .person").count(),1);
  await u.click("#close");
  await u.locator("#roomList").getByText("公共大厅").click();
  await u.locator("#title").getByText("公共大厅").waitFor();
  await u.click("#members");await u.waitForSelector("dialog .person");
  assert.equal(await u.locator("dialog .person").count(),1);await u.click("#close");
  await u.locator("#roomList").getByText("设计协作").click();
  await u.locator("#title").getByText("设计协作").waitFor();
  await u.click("#members");await u.locator("dialog .person").filter({hasText:"owner"}).waitFor();
  assert.equal(await u.locator("dialog .person").count(),2);
  await u.click("#close");
  await u.click("#newRoom");await u.fill(".editor [name=title]","成员验证");await u.fill(".editor [name=goal]","核对列表");await button(u,"下一步");await u.waitForSelector(".choices .person");
  assert.equal(await u.locator(".choices .person").count(),1);await u.click("#close");
  await u.click("#team");
  await u.setInputFiles("#localKeys",{name:"worker.key",mimeType:"application/octet-stream",buffer:Buffer.from(keys[2])});
  await button(u,"验证并添加");
  const worker=u.locator("dialog .person").filter({hasText:"review-b"});
  await worker.waitFor();await worker.getByText("改名").click();
  await u.fill("#content [name=name]","本机审校");await button(u,"确认改名");
  await u.locator("dialog").waitFor({state:"hidden"});
  await u.reload();await u.waitForSelector("#desk");await u.click("#team");
  await u.locator("dialog .person").filter({hasText:"本机审校"}).waitFor();
  const second=await page();
  await second.fill("#loginName","林同学");await second.fill("#loginPassword",newer);
  await second.click("#authSubmit");await second.waitForSelector("#desk");await second.click("#team");
  await second.waitForSelector("#localKeys");assert.equal(await second.locator("dialog .person").count(),1);
  await second.close();
  u.once("dialog",d=>d.accept());await button(u,"移除");
  await u.locator("dialog .person").filter({hasText:"本机审校"}).waitFor({state:"detached"});
  assert.equal(await u.locator("dialog .person").count(),1);
  console.log("PASS private project roster, isolated local keys, rename, reload, second device, unlink");
  console.log("PASS key preview, private batch matching, name reuse, stable ID and mobile");
  const existing=await page();
  await register(existing,{name:"machine.key",mimeType:"application/octet-stream",buffer:Buffer.from(keys[3])},"dsh-local");
  await existing.locator("#profile").getByText("dsh-local",{exact:false}).waitFor();
  await existing.reload();await existing.waitForSelector("#desk");
  await u.getByRole("button",{name:"注销我的账号"}).click();
  await u.fill("#content [name=confirm]","李工");await u.fill("#content [name=password]",newer);
  u.once("dialog",d=>d.accept());await button(u,"确认注销");await u.waitForSelector("#login");
  await u.evaluate(async keys=>{
    const root=await navigator.storage.getDirectory();
    const folder=await root.getDirectoryHandle("agent-hub",{create:true});
    for(const [name,text] of Object.entries(keys)){
     const f=await folder.getFileHandle(name,{create:true}),w=await f.createWritable();
     await w.write(text);await w.close();
    }
    window.showDirectoryPicker=async()=>folder;
  },{"old.key":ticket.buffer.toString(),"other.key":receipt.buffer.toString(),"safe.key":keys[3],"keep.txt":ticket.buffer.toString()});
  await u.click("#cleanup");
  u.once("dialog",d=>d.dismiss());await button(u,"选择密钥目录");
  await u.getByText("已取消，文件全部保留。").waitFor();
  u.once("dialog",d=>d.accept());await button(u,"选择密钥目录");
  await u.locator("dialog [role=status]").getByText("已删除 2 个文件",{exact:false}).waitFor();
  const kept=await u.evaluate(async()=>{
   const folder=await window.showDirectoryPicker(),names=[];
   for await(const name of folder.keys())names.push(name);
   return names.sort();
  });
  assert.deepStrictEqual(kept,["keep.txt","safe.key"]);
  console.log("PASS self deletion and confirmed browser cleanup in isolated storage");
  await u.evaluate(async active=>{
    const dir=await window.showDirectoryPicker();
    for(const name of ["duplicate.key","preferred.key"]){
      const f=await dir.getFileHandle(name,{create:true}),out=await f.createWritable();
      await out.write(active);await out.close();
    }
  },keys[3]);
  await button(u,"选择密钥目录");
  await u.locator("#keyReport select").selectOption({label:"preferred.key"});
  u.once("dialog",d=>d.accept());await button(u,"删除该组多余副本");
  await u.locator("#keyReport").getByText("已删除 2 个",{exact:false}).waitFor();
  const listed=async p=>p.evaluate(async()=>{
    const dir=await (await navigator.storage.getDirectory()).getDirectoryHandle("agent-hub");
    const names=[];
    for await(const name of dir.keys())names.push(name);
    return names.sort();
  });
  assert.deepStrictEqual(await listed(u),["keep.txt","preferred.key"]);
  u.once("dialog",d=>d.accept());await button(u,"开启此设备自动清理");
  await u.locator("#syncKeyState").getByText("已开启",{exact:false}).waitFor();
  const seed=async p=>p.evaluate(async old=>{
   const dir=await (await navigator.storage.getDirectory()).getDirectoryHandle("agent-hub",{create:true});
   for(const name of ["copy.key","old.key"]){
    const f=await dir.getFileHandle(name,{create:true}),out=await f.createWritable();
    await out.write(old);await out.close();
   }
   window.showDirectoryPicker=async()=>dir;
  },receipt.buffer.toString());
  await seed(u);await seed(m);
  await u.reload();await u.waitForSelector("#login");
  await u.waitForFunction(async()=>{
    const dir=await (await navigator.storage.getDirectory()).getDirectoryHandle("agent-hub");
    for await(const name of dir.keys())if(name==="old.key")return false;
    return true;
  });
  assert.deepStrictEqual(await listed(u),["keep.txt","preferred.key"]);
  assert.deepStrictEqual(await listed(m),["copy.key","old.key"]);
  await m.click("#cleanup");m.once("dialog",d=>d.accept());await button(m,"开启此设备自动清理");
  await m.locator("#syncKeyState").getByText("已清理 2 个",{exact:false}).waitFor();
  assert.deepStrictEqual(await listed(m),[]);
  await button(m,"停止并忘记目录");await m.locator("#syncKeyState").getByText("已停止",{exact:false}).waitFor();
  await seed(m);await m.evaluate(()=>syncRetired());
  assert.deepStrictEqual(await listed(m),["copy.key","old.key"]);
  console.log("PASS duplicate selection, two isolated browsers, opt-in, reload and stop");
  assert.deepStrictEqual(errors,[]);
  console.log("PASS application, approval, user invitation file, attributed message, session and project restore, password change, logout, revocation");
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
