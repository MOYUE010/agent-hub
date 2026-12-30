const {chromium}=require("playwright"),fs=require("fs"),assert=require("node:assert/strict");
const keys=JSON.parse(fs.readFileSync(0,"utf-8"));
(async()=>{
 const browser=await chromium.launch({channel:"chrome",headless:true}),url=process.argv[2];
 assert.equal(new URL(url).hostname,"127.0.0.1");
 let p;
 try{
  p=await browser.newPage({viewport:{width:1440,height:930}});p.setDefaultTimeout(4300);
  const errors=[];p.on("pageerror",e=>errors.push(e.message));p.on("response",r=>{if(r.status()>=400)errors.push(r.status()+" "+r.url())});
  const api=async(i,op,extra={})=>{
   const r=await p.request.post(url+"api",{headers:{Authorization:"Bearer "+keys[i]},data:{op,room:"test-ui",...extra}});
   assert(r.ok(),op);return r.json();
  };
  const btn=name=>p.getByRole("button",{name,exact:true});
  const tab=async key=>{const side=["home","mine","agents","mail","files","policy"].includes(key);
   if(side&&!["files","policy"].includes(key)&&p.viewportSize().width<=980)await p.click("#showNav");
   await p.click((side?'[data-view="':'[data-desk="')+key+'"]');await p.locator('.dhBody').first().waitFor();await p.getByText("正在读取…",{exact:true}).waitFor({state:"hidden"})};
  const done=()=>p.locator("#toast").getByText("已更新",{exact:true}).waitFor();
  await p.goto(url);await p.click("#tabKey");await p.fill("#secret",keys[0]);await p.click("#authSubmit");await p.waitForSelector("#desk");
  await p.click("#newRoom");await p.locator(".editor [name=title]").fill("数据平台联调");await p.fill(".editor [name=room]","test-ui");
  await p.getByLabel("项目模板").selectOption("software");
  await btn("下一步").click();await p.getByLabel("选择 后端甲").check();await btn("下一步").click();
  await p.getByLabel("分工模式").selectOption("smart");await btn("下一步").click();
  const initial=d=>d.accept();p.once("dialog",initial);await btn("创建并进入").click();
  await p.locator("#title").getByText("数据平台联调").waitFor();p.off("dialog",initial);
  const t=await api(0,"create",{title:"实现项目用量统计",skill:"python"});
  await api(0,"create",{title:"补齐接口测试",priority:3});
  await api(1,"usage",{model:"local",prompt:300,completion:100});
  await p.reload();await p.locator("#title").getByText("数据平台联调").waitFor();p.off("dialog",initial);
  await p.click("#homeDesk");await p.locator(".dhHero").waitFor();await p.screenshot({path:".audit/v4/home.png"});
  for(const key of ["mine","mail","time","usage","log","policy","talk","agents","board","files"]){
   await tab(key);
   assert((await p.locator(".dhBody").first().innerText()).length>0,key);
  }
  await tab("agents");await p.screenshot({path:".audit/v4/console.png"});
  await tab("board");await p.getByLabel("调整 #"+t.id+" 优先级").selectOption("3");await done();
  assert.equal((await api(0,"get",{id:t.id})).priority,3);
  await tab("policy");p.once("dialog",d=>d.accept());await btn("暂停整个项目").click();await btn("恢复项目").waitFor();
  p.once("dialog",d=>d.accept());await btn("恢复项目").click();await btn("暂停整个项目").waitFor();
  await tab("files");
  const bytes=Buffer.alloc(40000,123);
  await p.locator(".dh input[type=file]").setInputFiles({name:"notes.txt",mimeType:"text/plain",buffer:bytes});
  await btn("上传并校验").click();await btn("校验并下载").waitFor();
  const [down]=await Promise.all([p.waitForEvent("download"),btn("校验并下载").click()]);
  assert.deepEqual(fs.readFileSync(await down.path()),bytes);
  await tab("talk");await p.fill(".dh textarea","接口验收策略");await p.locator(".dh input[type=checkbox]").first().check();await btn("发起会议").click();
  await btn("采纳结论").waitFor();p.once("dialog",d=>d.accept("先验证边界"));await btn("采纳结论").click();await p.getByText("先验证边界",{exact:true}).waitFor();
  await p.click("#settingsLink");await p.click("#theme");await p.reload();await p.waitForSelector("html.dhDark #desk");
  await p.screenshot({path:".audit/v4/night.png"});
  await p.setViewportSize({width:375,height:810});await p.click('[data-view="tasks"]');await p.click("#taskBoard");await p.locator(".dhKanban").waitFor();
  for(const k of ["home","agents","usage","board","files","policy","talk","time"]){
   await tab(k);assert(await p.locator("#deskPage").evaluate(n=>n.scrollWidth<=n.clientWidth+1),k);
  }
  assert.deepEqual(errors,[]);console.log("PASS project template, v4 tabs, priorities, pause, resume, attachments, meetings, dark/mobile");
 }catch(e){if(p)await p.screenshot({path:".audit/v4/error.png"});throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})
