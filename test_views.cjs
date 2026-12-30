const {chromium}=require("playwright"),fs=require("fs"),assert=require("node:assert/strict");
const [owner,other]=JSON.parse(fs.readFileSync(0,"utf8")),url=process.argv[2];
assert.equal(new URL(url).hostname,"127.0.0.1");
(async()=>{
 const b=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await b.newPage({viewport:{width:1440,height:900}}),errors=[],ops=new Set();
  p.setDefaultTimeout(4800);
  p.on("pageerror",e=>errors.push(e.message));
  p.on("response",r=>{if(r.status()>=400)errors.push(r.status()+" "+r.url())});
  p.on("request",r=>{if(r.url()===url+"api")ops.add(r.postDataJSON().op)});
  const shot=async name=>{await p.mouse.move(1,1);await p.screenshot({path:".audit/redesign/"+name+".png"})};
  const login=async (page,k)=>{
   await page.goto(url+"tasks/?room=demo");await page.click("#tabKey");await page.fill("#secret",k);await page.click("#authSubmit");await page.waitForSelector("#desk");
  };
  const at=async (path,view)=>{
   await p.waitForURL(url+path+"?room=demo");await p.waitForSelector('#desk[data-page="'+view+'"]');
   assert.equal(await p.textContent("#title"),"移动端体验优化");
  };
  await login(p,owner);await at("tasks/","tasks");
  assert.equal(await p.locator(".card").count(),4);assert(await p.isHidden("#chatPane"));
  await p.click('[data-view=chat]');await at("chat/","chat");
  await p.fill("#chat textarea","未发送的草稿");
  await p.click(".longText button");await p.locator(".longText p:not(.clamped)").waitFor();
  await p.click(".longText button");await p.click("#onlyChat");assert.equal(await p.locator(".system").count(),0);await p.click("#onlyChat");
  await p.click("#settingsLink");await at("settings/","settings");await shot("settings");
  await p.goBack();await at("chat/","chat");assert.equal(await p.inputValue("#chat textarea"),"未发送的草稿");
  await p.goForward();await at("settings/","settings");await p.reload();await at("settings/","settings");
  assert.equal(await p.locator("#settingsPage a").first().evaluate(a=>a.href),url+"downloads.html");
  await p.click('[data-view=overview]');await at("","overview");await shot("overview");
  for(const x of [1024,820,390,320]){
   await p.setViewportSize({width:x,height:820});assert(await p.evaluate(()=>document.body.scrollWidth<=innerWidth));
   if(x===390){await shot("mobile");await p.click("#showNav");await p.click("#settingsLink");await at("settings/","settings");await p.click('[data-view=tasks]');await at("tasks/","tasks")}
  }
  await p.setViewportSize({width:1440,height:900});
  await p.click('#roomList .room[title*="docs"]');await p.waitForURL(url+"tasks/?room=docs");
  await p.goBack();await at("tasks/","tasks");
  await p.goto(url+"agents/?room=demo");await at("agents/","agents");
  await p.locator(".dhBody").waitFor();
  assert.deepEqual(errors,[]);assert.deepEqual([...ops].sort(),["dashboard","state"]);
  await p.click("#scopeEntry");
  const member=p.getByLabel("选择 设计组 的执行范围",{exact:true});
  await member.waitFor();
  assert.equal(await member.inputValue(),"");
  const choices=await member.locator("option").evaluateAll(ns=>ns.map(n=>n.value));
  assert(!choices.includes("1")&&!choices.includes("unlock")&&choices.includes("3"));
  assert((await p.locator("#content").innerText()).includes("未授权 · 仅交流"));
  assert(!ops.has("focus")&&!ops.has("claim"));
  await shot("scope");
  const q=await b.newPage();q.setDefaultTimeout(5000);
  await login(q,other);await q.locator("#title").getByText("公共大厅").waitFor();assert.equal(q.url(),url);assert.equal(await q.locator(".card").count(),0);
  console.log("PASS nested paths, prefix, login & refresh, history, mobile, draft, read-only navigation, permission fallback");
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
