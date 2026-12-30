const {chromium}=require("playwright"),assert=require("assert"),fs=require("fs"),crypto=require("crypto");
const cfg=JSON.parse(fs.readFileSync(0,"utf8"));
(async()=>{
 const b=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await b.newPage({viewport:{width:1210,height:950}}),errs=[];p.setDefaultTimeout(7000);p.on("pageerror",e=>errs.push(e.message));
  await p.goto(cfg.site);await p.waitForSelector('#login .authPanel a[href="downloads.html"]');
  await p.click("#tabKey");await p.fill("#secret",cfg.owner);await p.click("#authSubmit");await p.waitForSelector("#desk");await p.click("#invite");
  await p.waitForSelector('.connectPanel a[href="downloads.html"]');
  await p.goto(cfg.site+"downloads.html");
  assert.equal(await p.locator(".links a").count(),5);
  for(const a of await p.locator(".links a").all()){
   const [d]=await Promise.all([p.waitForEvent("download"),a.click()]);
   assert.equal(d.suggestedFilename(),(await a.getAttribute("href")).split("/").pop());
   assert(fs.readFileSync(await d.path()).equals(fs.readFileSync("dist/clients/"+d.suggestedFilename())));
  }
  await p.screenshot({path:".audit/packages/downloads.png",fullPage:true});
  await p.setViewportSize({width:360,height:800});assert(await p.evaluate(()=>document.body.scrollWidth<=innerWidth));
  assert.deepEqual(errs,[]);console.log("PASS website, downloads, mobile");
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})
