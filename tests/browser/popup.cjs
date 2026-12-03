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
   window.assessment={mode:'fixture',verdict:'unknown',directives:[]};
   window.assessmentStatus=200;
   const nativeFetch=window.fetch.bind(window);
   window.fetch=async(url,options)=>{
    if(!String(url).endsWith('/v1/analyze'))return nativeFetch(url,options);
    const body=options.body;
    const image=body.get('image');
    window.requests.push({metadata:JSON.parse(body.get('metadata')),image:!!image});
    return new Response(JSON.stringify(window.assessment),
      {status:window.assessmentStatus,headers:{'Content-Type':'application/json'}});
   };
  },image);
  await page.goto('chrome-extension://'+new URL(worker.url()).host+'/scan.html');
  await page.locator('#capture').click();
  await page.locator('#host-context').waitFor({state:'visible'});
  async function submit(){
   await page.locator('#consent').check();
   await page.getByRole('button',{name:'Phân tích'}).click();
   await page.locator('#result-mode').waitFor({state:'visible'});
   assert.equal(await page.locator('#result-mode').textContent(),'Mô phỏng kiểm thử');
  }
  const edit=page.locator('#result-edit');
  const reset=page.getByRole('button',{name:'Kiểm tra nội dung khác',exact:true});
  await submit();
  let requests=await page.evaluate(()=>window.requests);
  assert.equal(requests[0].metadata.surface_type,'webpage');
  assert.equal(Object.hasOwn(requests[0].metadata,'page_host'),false);
  assert.equal(requests[0].image,true);
  assert.equal(await page.locator('#result-title').textContent(),'Chưa đủ bằng chứng');
  assert.equal(await page.locator('#result-evidence').isVisible(),false);
  assert.equal(await edit.textContent(),'Bổ sung nội dung');
  await edit.click();
  assert.equal(await page.locator('#review').isVisible(),true);
  assert.equal(await page.locator('#consent').isChecked(),false);
  await page.locator('#include-host').check();
  assert.equal(await page.locator('#consent').isChecked(),false);
  await submit();
  requests=await page.evaluate(()=>window.requests);
  assert.equal(requests[1].metadata.surface_type,'webpage');
  assert.equal(requests[1].metadata.page_host,'neutral.example');
  await edit.click();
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
  await reset.click();
  await page.locator('#message').fill('Tin nhắn tổng hợp cần kiểm tra.');
  await submit();
  requests=await page.evaluate(()=>window.requests);
  assert.equal(requests[3].metadata.surface_type,'chat');
  assert.equal(Object.hasOwn(requests[3].metadata,'page_host'),false);
  assert.equal(requests[3].image,false);
  assert.equal(await page.locator('#scan').isVisible(),false);
  assert.equal(await page.locator(':focus').getAttribute('id'),'result-title');
  await page.keyboard.press('Tab');
  assert.equal(await page.locator(':focus').getAttribute('id'),'result-edit');
  await page.keyboard.press('Tab');
  assert.equal(await page.locator(':focus').getAttribute('id'),'result-reset');
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('#message').inputValue(),'Tin nhắn tổng hợp cần kiểm tra.');
  assert.equal(await page.locator(':focus').getAttribute('id'),'message');

  await page.setViewportSize({width:320,height:600});
  await page.evaluate(()=>document.documentElement.style.fontSize='20px');
  const examples=[
   ['malicious','Rủi ro cao',[{ocr_text_anchor:'<b>Trích đoạn tổng hợp</b>',human_explanation:'Mẫu hiển thị dạng chữ.'+'T'.repeat(200)}]],
   ['suspicious','Rủi ro trung bình',[{ocr_text_anchor:'Mẫu kiểm thử',human_explanation:'Dấu hiệu được kiểm thử.'}]],
   ['safe','Rủi ro thấp',[]],
  ];
  for (const [verdict,title,directives] of examples){
   await page.evaluate(result=>{window.assessment=result;},{mode:'fixture',verdict,directives});
   await submit();
   assert.equal(await page.locator('#result-title').textContent(),title);
   assert.equal(await page.locator('#evidence-list li').count(),directives.length);
   assert.equal(await page.locator('#result-evidence').isVisible(),!!directives.length);
   assert.equal(await page.locator('#evidence-list b').count(),0);
   if(directives.length) assert.equal(await page.locator('.evidence-anchor').textContent(),directives[0].ocr_text_anchor);
   assert.equal(await page.getByRole('heading',{name:'Việc nên làm'}).isVisible(),true);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
   await edit.click();
  }
  await page.evaluate(()=>{window.assessmentStatus=503;});
  await page.locator('#consent').check();
  await page.getByRole('button',{name:'Phân tích'}).click();
  await page.getByText('Chưa có kết luận.',{exact:false}).waitFor();
  assert.equal(await page.locator('#inputs').isEnabled(),true);
  assert.equal(await page.locator('#result').isVisible(),false);
  assert.equal(await page.locator('#message').inputValue(),'Tin nhắn tổng hợp cần kiểm tra.');
  await page.evaluate(()=>{window.assessmentStatus=200;window.assessment.directives=[null];});
  await page.getByRole('button',{name:'Phân tích'}).click();
  await page.getByText('Chưa có kết luận.',{exact:false}).waitFor();
  assert.equal(await page.locator('#result').isVisible(),false);
  console.log('PASS popup adapter, screenshot/crop/host consent, keyboard edit/reset, all verdicts, plain text evidence, 320px at 125%, and retry (fixture responses)');
 }finally{await context.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
