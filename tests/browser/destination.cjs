const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
 for(const variant of ['anchor','anchor-base','anchor-absolute','form','form-base','form-action','submitter','submitter-base','submitter-action','default-form','form-target']){
  const page=await browser.newPage();
  await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:'<meta charset="utf-8"><base href="http://fixture.example/one/"><a href="pay">Thanh toán</a><form action="pay"><input type="password"><button>Thanh toán</button></form>'}));
  await page.goto('http://fixture.example/page');
  await page.evaluate(variant=>{
   window.callbacks=null; window.dialogs=0; window.completed=0;
   window.chrome={runtime:{onMessage:{addListener(fn){window.callbacks=fn}},sendMessage:()=>Promise.resolve('Kiểm tra')}};
   if(variant==='anchor-absolute')document.querySelector('a').href='http://fixture.example/absolute';
   if(variant.startsWith('submitter'))document.querySelector('button').setAttribute('formaction','override');
   if(variant==='default-form')document.querySelector('form').removeAttribute('action');
  },variant);
  await page.addScriptTag({content:fs.readFileSync('chrome-ext/content.js','utf8')});
  await page.evaluate(()=>{
   window.callbacks({type:'guard-toggle'},null,()=>{});
   // Bubble listeners count actions that pass the capture guard without navigating.
   document.addEventListener('click',e=>{if(e.target.closest('a')){e.preventDefault();window.completed++;}});
   document.addEventListener('submit',e=>{e.preventDefault();window.completed++;});
  });
  page.on('dialog',async d=>{page._dialogs=(page._dialogs||0)+1;await d.accept()});
  const action=variant.startsWith('anchor')?page.locator('a'):page.locator('button');
  await action.click();await new Promise(r=>setTimeout(r,100)); assert.equal(page._dialogs,2);
  assert.equal(await page.evaluate(()=>window.completed),0);
  const changed=['anchor-base','form-base','form-action','submitter-base','submitter-action','form-target'].includes(variant);
  await page.evaluate(variant=>{
   if(variant.endsWith('base'))document.querySelector('base').href='http://fixture.example/two/';
   if(variant==='form-action')document.querySelector('form').action='different';
   if(variant==='submitter-action')document.querySelector('button').formAction='different';
   if(variant==='form-target')document.querySelector('form').target='_blank';
  },variant);
  await action.click();
  if(changed){await new Promise(r=>setTimeout(r,100)); assert.equal(page._dialogs,4);assert.equal(await page.evaluate(()=>window.completed),0);await action.click();}
  assert.equal(await page.evaluate(()=>window.completed),1);
  await action.click();await new Promise(r=>setTimeout(r,100)); assert.equal(page._dialogs,changed?6:4);
  assert.equal(await page.evaluate(()=>window.completed),1);
  console.log('PASS',variant);await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
