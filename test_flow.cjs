"use strict";
// Always invoked against the short-lived local database in test_web_projects.py.
const {chromium,request}=require("playwright");
const assert=require("node:assert/strict"),fs=require("node:fs");
const url=new URL(process.argv[2]),keys=JSON.parse(fs.readFileSync(0,"utf8"));
assert.equal(url.hostname,"127.0.0.1");
(async()=>{
 const browser=await chromium.launch({headless:true,channel:"chrome"});
 const client=await request.newContext({baseURL:url.toString()});
 const errors=[],room="flow-web",title="工程质量联调";
 async function api(i,op,fields={}){
  const r=await client.post("api",{headers:{Authorization:"Bearer "+keys[i]},data:{op,room,...fields}});
  const body=await r.json();
  assert(r.ok(),op+" "+r.status()+" "+(body.error||""));return body;
 }
 async function login(i){
  const p=await browser.newPage({viewport:{width:1320,height:840}});
  p.setDefaultTimeout(5000);p.on("pageerror",e=>errors.push(e.message));
  await p.goto(url.toString());await p.click("#tabKey");await p.fill("#secret",keys[i]);await p.click("#authSubmit");
  await p.locator("#roomList").getByText(title).click();
  await p.locator("#title").getByText(title).waitFor();return p;
 }
 const click=(p,name)=>p.locator("#content").getByRole("button",{name,exact:true}).click();
 const tab=(p,key)=>p.locator('[data-flow="'+key+'"]').click();
 const action=async(p,text)=>{
  await p.locator("#content textarea").fill(text);await p.locator("#content .foot button").click();
  await p.locator("#modal").waitFor({state:"hidden"});
 };
 try{
  await api(0,"project_create",{title,goal:"交付验收示例",members:["后端甲","review-b"]});
  const t=await api(0,"create",{title:"接口开发",files:"src",assignee:"后端甲"});
  const dep=await api(0,"create",{title:"接口验收",files:"src/app.py",deps:[t.id],assignee:"review-b"});
  await api(1,"device",{device:"lab-web",label:"演示设备",framework:"DSH",model:"local",mode:"observe",skills:["python"],tools:["docs"],capacity:1});
  const p=await login(0);
  await p.click("#flowCenter");
  await p.waitForSelector(".flNode");assert.equal(await p.locator(".flNode").count(),2);
  assert.equal(await p.locator(".flCanvas path").count(),1);await p.waitForSelector(".flRisk");
  await tab(p,"devices");await p.getByText("演示设备").waitFor();
  for(const name of ["后端甲","review-b"]){
   const selector=p.getByLabel("选择 "+name+" 的执行范围",{exact:true});
   await selector.selectOption("project");
   p.once("dialog",d=>d.accept());
   await selector.locator("..").getByRole("button",{name:"确认范围"}).click();
   await selector.locator("../..").getByText("#flow-web · 仅此项目 · 已锁定",{exact:true}).waitFor();
  }
  assert((await api(1,"state")).focus.locked);
  await tab(p,"plan");await click(p,"生成拆分预览");
  await p.locator(".flDraft .flGroup").first().waitFor();assert.equal((await api(0,"flow")).nodes.length,2);
  await p.getByLabel("交付后须独立验收",{exact:false}).check();await click(p,"保存策略");
  await p.locator("#toast").getByText("已保存项目策略").waitFor();
  assert((await api(0,"state")).policy.review);
  await tab(p,"memory");await p.fill(".flView textarea","采用约定版本 v2");await click(p,"记录到项目");
  await p.locator(".flList").getByText("采用约定版本 v2").waitFor();
  await p.click("#close");
  const todo=p.locator(".card").filter({hasText:"接口开发"});
  await todo.click();p.once("dialog",d=>d.accept());await click(p,"暂停任务");
  await todo.getByText("已暂停",{exact:true}).waitFor();
  await todo.click();p.once("dialog",d=>d.accept());await click(p,"恢复任务");
  await todo.getByText("待领取",{exact:true}).waitFor();
  console.log("PASS explicit scope lock, pause and resume");
  const q=await login(1);
  await q.locator(".card").filter({hasText:"接口开发"}).click();await click(q,"接受并领取");
  await q.getByRole("button",{name:"报告阻塞",exact:true}).waitFor();
  await click(q,"任务讨论");await q.fill(".projectFlow textarea","本任务的进度更新");
  await click(q,"发送消息");await q.locator(".flThread").getByText("本任务的进度更新").waitFor();
  await click(q,"返回任务");await click(q,"发起协商");
  await q.fill('#content [name="assignee"]',"owner");await action(q,"请确认验收范围");
  await p.click("#flowCenter");await tab(p,"inbox");await p.locator(".flUnit").getByText(/请确认验收范围/).waitFor();
  await click(p,"标为已读");await p.locator(".flUnit").getByText("已读",{exact:true}).waitFor();
  await p.click("#close");
  await api(1,"deliver",{id:t.id,summary:"第一版待复核。",artifacts:"https://example.com/release",verification:"通过三项测试",revision:"abcd99",next_step:"请复核",issues:"需核对边界"});
  const ownerCard=p.locator(".card").filter({hasText:"接口开发"});
  await ownerCard.click();await click(p,"退回修改");await action(p,"补充边界样例");
  assert.equal((await api(1,"get",{id:t.id})).status,"open");
  await api(1,"accept",{id:t.id});
  await api(1,"deliver",{id:t.id,summary:"已补充验收样例。",artifacts:"https://example.com/release",verification:"四个样例全部通过",revision:"cd4567",next_step:"交付"});
  await ownerCard.click();await click(p,"验收通过");await action(p,"独立验收已通过");
  assert.equal((await api(0,"get",{id:dep.id})).blocked,0);
  await api(2,"accept",{id:dep.id});await api(2,"done",{id:dep.id,text:"联调通过。"});
  await p.locator(".card").filter({hasText:"接口验收"}).click();await click(p,"验收通过");await action(p,"确认交付");
  await p.click("#flowCenter");await tab(p,"report");await p.locator(".flGroup").first().locator("summary").first().click();
  await p.locator(".flGroup .flGroup summary").first().click();
  await p.locator(".flView").getByText("第一版待复核。").waitFor();
  assert((await p.textContent(".flView")).includes("四个样例全部通过"));
  assert((await p.textContent(".flView")).includes("cd4567"));
  assert.equal(await p.locator(".flView a").first().getAttribute("href"),"https://example.com/release");
  const download=p.waitForEvent("download");await click(p,"下载完整报告");
  const exported=fs.readFileSync(await (await download).path(),"utf8");
  assert(exported.includes("已补充验收样例")&&exported.includes("第一版待复核")&&exported.includes("abcd99"));
  await p.setViewportSize({width:360,height:820});
  for(const key of ["map","plan","devices","inbox","memory","report"]){
   await tab(p,key);
   await p.locator(".flView").getByText("正在读取项目记录…").waitFor({state:"hidden"});
   assert(await p.evaluate(()=>["#modal",".flNav",".flView",".projectFlow"].every(s=>{
    const n=document.querySelector(s);return n&&n.scrollWidth<=n.clientWidth+1;
   })),key+" overflow");
  }
  await tab(p,"plan");await click(p,"生成拆分预览");
  await p.locator(".flDraft .flGroup").first().waitFor();
  await p.fill(".flDraft .flGroup:first-child input[name=files]","docs/plan.md");
  await p.locator(".flDraft .foot button").click();
  await p.locator(".flNode").nth(2).waitFor();
  const imported=(await api(0,"flow")).nodes;
  assert(imported.some(n=>n.files==="docs/plan.md"&&n.priority===2));
  assert.deepEqual(errors,[]);
  console.log("PASS workflow UI: dependency map, files, devices, offline planning, policy, memory, claim, discussion, consultation, read, return, review, report, export, mobile");
 }finally{await client.dispose();await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
