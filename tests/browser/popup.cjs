const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
(async()=>{
 const root=path.resolve('chrome-ext');
 const context=await chromium.launchPersistentContext('',{
  channel:'chromium',headless:true,
  args:['--disable-extensions-except='+root,'--load-extension='+root]
 });
 try{
  const worker=context.serviceWorkers()[0]||await context.waitForEvent('serviceworker');
  const page=await context.newPage();
  const image='data:image/png;base64,'+fs.readFileSync('evaluation/fixtures/final-preliminary/final-06.png').toString('base64');
  await page.addInitScript(image=>{
   chrome.tabs.query=async()=>[{id:7,windowId:1,url:'https://neutral.example/review'}];
   chrome.tabs.captureVisibleTab=async()=>image;
   chrome.tabs.sendMessage=async()=>({on:false});
   window.requests=[];
   const nativeFetch=window.fetch.bind(window);
   window.fetch=async(url,options)=>{
    if(!String(url).endsWith('/v1/analyze'))return nativeFetch(url,options);
    const body=options.body;
    const image=body.get('image');
    window.requests.push({metadata:JSON.parse(body.get('metadata')),image:!!image});
    return new Response(JSON.stringify({mode:'fixture',verdict:'unknown',directives:[]}),
      {headers:{'Content-Type':'application/json'}});
   };
  },image);
  await page.goto('chrome-extension://'+new URL(worker.url()).host+'/scan.html');
  await page.locator('#capture').click();
  await page.locator('#host-context').waitFor({state:'visible'});
  async function submit(){
   await page.locator('#consent').check();
   await page.getByRole('button',{name:'Phân tích'}).click();
   await page.getByText('Mô phỏng kiểm thử',{exact:false}).waitFor();
  }
  await submit();
  let requests=await page.evaluate(()=>window.requests);
  assert.equal(requests[0].metadata.surface_type,'webpage');
  assert.equal(Object.hasOwn(requests[0].metadata,'page_host'),false);
  assert.equal(requests[0].image,true);
  await page.locator('#include-host').check();
  assert.equal(await page.locator('#consent').isChecked(),false);
  await submit();
  requests=await page.evaluate(()=>window.requests);
  assert.equal(requests[1].metadata.surface_type,'webpage');
  assert.equal(requests[1].metadata.page_host,'neutral.example');
  await page.locator('#include-host').uncheck();
  assert.equal(await page.locator('#consent').isChecked(),false);
  await page.locator('summary').click();
  await page.locator('#consent').check();
  await page.locator('#right').focus();
  await page.keyboard.press('ArrowLeft');
  assert.equal(await page.locator('#consent').isChecked(),false);
  await submit();
  requests=await page.evaluate(()=>window.requests);
  assert.equal(Object.hasOwn(requests[2].metadata,'page_host'),false);
  await page.getByRole('button',{name:'Làm lại'}).click();
  await page.locator('#message').fill('Tin nhắn tổng hợp cần kiểm tra.');
  await submit();
  requests=await page.evaluate(()=>window.requests);
  assert.equal(requests[3].metadata.surface_type,'chat');
  assert.equal(Object.hasOwn(requests[3].metadata,'page_host'),false);
  assert.equal(requests[3].image,false);
  console.log('PASS actual popup adapter multipart, screenshot surface, host consent, crop and pasted chat (fixture response)');
 }finally{await context.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
