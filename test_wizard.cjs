const {chromium}=require("playwright"),fs=require("fs"),assert=require("node:assert/strict"),crypto=require("crypto");
const [owner]=JSON.parse(fs.readFileSync(0,"utf8")),url=process.argv[2];
assert.equal(new URL(url).hostname,"127.0.0.1");
(async()=>{
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1320,height:900}}),errors=[];
  p.setDefaultTimeout(5000);p.on("pageerror",e=>errors.push(e.message));
  const button=name=>p.getByRole("button",{name,exact:true}).click();
  const next=()=>button("下一步");
  const key=crypto.randomBytes(32).toString("hex");
  const h=crypto.createHash("sha256").update(key).digest("hex");
  await p.goto(url+"#pair="+h);await p.click("#tabKey");await p.fill("#secret",owner);await p.click("#authSubmit");
  await p.getByText("授权新电脑",{exact:true}).waitFor();
  assert(!p.url().includes(h));
  await p.fill("#content [name=name]","新电脑");
  await p.selectOption("#content [name=room]","docs");
  await p.check("#content [name=verified]");await button("批准配对");
  await p.waitForSelector("#modal",{state:"hidden"});
  const res=await p.request.post(url+"api",{data:{op:"pair_redeem",proof:key}});
  assert.equal((await res.json()).name,"新电脑");
  await p.click("#newRoom");await p.fill(".editor [name=title]","资料复核");
  await p.selectOption(".editor label:has-text('项目模板') select","report");
  await next();await p.getByLabel("选择 设计组").check();await p.getByLabel("选择 开发组").check();
  await p.screenshot({path:".audit/v5/members.png"});
  await next();assert.equal(await p.inputValue("[name=collaboration]"),"semi");
  await p.selectOption("[name=collaboration]","auto");
  await p.selectOption("[name=leader]","设计组");
  await p.setViewportSize({width:375,height:820});
  assert(await p.locator("#modal").evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  await next();await p.check("[name=auto_consent]");await p.screenshot({path:".audit/v5/confirm.png"});
  p.on("dialog",d=>d.accept());await button("创建并进入");
  await p.locator(".runStatus").getByText(/等待启动/).waitFor();
  await p.setViewportSize({width:1320,height:900});await p.reload();await p.waitForSelector(".runStatus");
  await p.screenshot({path:".audit/v5/auto.png"});
  for(const name of ["members","memory","archive"]){
   await p.click('[data-view="'+name+'"]');
   await p.waitForSelector(".dhBody");await p.reload();await p.waitForSelector(".dhBody");
   assert(p.url().includes("/"+name+"/"));
  }
  await p.goto(url+"chat/?room=demo");await p.fill("#searchChat","小屏幕");await p.locator("#sync").getByText(/匹配/).waitFor();
  assert.equal(await p.locator("#messages .msg").count(),1);
  assert.deepEqual(errors,[]);console.log("PASS QR approval, four steps, mobile preview, opt-in auto, archive, members, memory, history search");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
