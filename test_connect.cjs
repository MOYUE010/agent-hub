const {chromium}=require("playwright"),fs=require("fs"),assert=require("assert");
const input=JSON.parse(fs.readFileSync(0,"utf8"));
(async()=>{
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1160,height:810}}),errors=[];
  page.setDefaultTimeout(5000);
  page.on("pageerror",err=>errors.push(err.message));
  await page.goto(input.url);await page.click("#tabKey");await page.fill("#secret",input.token);await page.click("#authSubmit");await page.waitForSelector("#desk");
  await page.locator("#roomList").getByText("试验台").click();
  await page.locator("#title").getByText("试验台").waitFor();
  await page.click("#invite");
  assert.equal(await page.inputValue(".connectPanel [name=project]"),"test");
  await page.getByText("生成项目邀请码",{exact:true}).click();
  await page.locator('input[aria-label="一次性邀请码"]').waitFor();
  await page.selectOption('.connectPanel [name="host"]',"codex");await page.selectOption('.connectPanel [name="credential"]',"default");
  await page.fill('.connectPanel [name="name"]',"后端甲");await page.fill('.connectPanel [name="skills"]',"python,qa");
  await page.selectOption('.connectPanel [name="os"]',"linux");
  await page.locator(".connectActions .primary").click();await page.waitForSelector(".connectCommands pre");
  const command=await page.textContent(".connectCommands pre");
  await page.click(".connectVerify summary");await page.setInputFiles('[name="probeFile"]',input.key);
  await page.getByText("检测项目连接",{exact:true}).click();
  await page.locator(".connectVerify").getByText("验证通过",{exact:false}).waitFor();
  await page.setViewportSize({width:340,height:700});assert(await page.evaluate(()=>document.querySelector("#modal").scrollWidth<=document.querySelector("#modal").clientWidth));
  await page.setViewportSize({width:1160,height:810});
  await page.selectOption('.connectPanel [name="host"]',"http");await page.getByText("MCP 地址",{exact:true}).waitFor();
  await page.selectOption('.connectPanel [name="host"]',"rest");await page.getByText("Python 示例",{exact:true}).waitFor();
  assert.deepStrictEqual(errors,[]);
  process.stdout.write(command);
 }finally{await browser.close()}
})().catch(err=>{console.error(err.message);process.exit(1)})
