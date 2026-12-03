const { chromium }=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const http=require('node:http');
const {once}=require('node:events');
(async()=>{
  const ext=path.resolve(process.env.SCAMLENS_EXTENSION_DIR || 'chrome-ext');
  let captured;
  const proxy=http.createServer((req,res)=>{
    const upstream=http.request({hostname:'127.0.0.1',port:8081,path:req.url,method:req.method,headers:req.headers},response=>{
      res.writeHead(response.statusCode,response.headers);
      response.pipe(res);
    });
    upstream.on('error',()=>{res.writeHead(502);res.end();});
    if(req.url==='/v1/analyze'){
      const chunks=[];
      req.on('data',chunk=>chunks.push(chunk));
      req.on('end',()=>{captured={data:Buffer.concat(chunks),type:req.headers['content-type']};});
    }
    req.pipe(upstream);
  });
  proxy.listen(0,'127.0.0.1');
  await once(proxy,'listening');
  const ctx=await chromium.launchPersistentContext('',{channel:'chromium',headless:true,args:['--disable-extensions-except='+ext,'--load-extension='+ext]});
  try{
    const sw=ctx.serviceWorkers()[0]||await ctx.waitForEvent('serviceworker');
    for(const url of [`http://127.0.0.1:${proxy.address().port}/`,'chrome-extension://'+new URL(sw.url()).host+'/scan.html']){
      const page=await ctx.newPage();let calls=0;
      page.on('request',r=>{if(r.url().endsWith('/v1/analyze'))calls++});
      await page.setViewportSize({width:390,height:844});
      await page.goto(url);
      await page.locator('#message').fill('Chuyển tiền ngay để xác minh danh tính tài khoản.');
      await page.getByRole('button',{name:'Phân tích'}).click();
      assert.equal(calls,0);
      await page.locator('#consent').check();
      await page.getByRole('button',{name:'Phân tích'}).click();
      if (url.startsWith('http:')) {
        await page.locator('#status').filter({hasText:/^Mức rủi ro:/}).waitFor({timeout:20000});
      } else {
        await page.locator('#result-title').waitFor({timeout:20000});
        assert.equal(await page.locator('#result-mode').isHidden(),true);
      }
      assert.equal(calls,1);
      await page.getByRole('button',{name:url.startsWith('http:')?'Làm lại':'Kiểm tra nội dung khác'}).click();
      assert.equal(await page.locator('#message').inputValue(),'');
      if (url.startsWith('http:')) {
        assert.equal(await page.getByRole('link',{name:'Tải tiện ích Chrome'}).getAttribute('href'),'/downloads/extension.zip');
        await page.locator('#file').setInputFiles('evaluation/fixtures/final-preliminary/final-06.png');
        await page.locator('#preview').waitFor({state:'visible'});
        await page.locator('#consent').check();
        await page.locator('summary').click();
        await page.locator('#right').focus();
        await page.keyboard.press('ArrowLeft');
        assert.equal(await page.locator('#consent').isChecked(),false);
        assert.equal(calls,1);
        await page.locator('#consent').check();
        captured=null;
        await page.getByRole('button',{name:'Phân tích'}).click();
        await page.locator('#status').filter({hasText:/^Mức rủi ro:/}).waitFor({timeout:20000});
        const multipart=await new Response(captured.data,{headers:{'content-type':captured.type}}).formData();
        assert.equal(Object.hasOwn(JSON.parse(multipart.get('metadata')),'page_host'),false);
        const sent=await multipart.get('image').arrayBuffer();
        const dimensions=await page.evaluate(async data=>{
          const img=await createImageBitmap(new Blob([new Uint8Array(data)],{type:'image/jpeg'}));
          const size=[img.width,img.height];
          img.close();
          return size;
        },Array.from(new Uint8Array(sent)));
        assert.deepEqual(dimensions,[772,300]);
        await page.getByRole('button',{name:'Làm lại'}).click();
        console.log('PASS keyboard crop, refreshed consent and cropped multipart upload');
        await page.route('**/v1/analyze', route => route.fulfill({ status: 503, body: '{}' }));
        await page.locator('#message').fill('Thông báo thử nghiệm.');
        await page.locator('#consent').check();
        await page.getByRole('button',{name:'Phân tích'}).click();
        await page.getByText('Chưa có kết luận.',{exact:false}).waitFor();
        assert.equal(await page.locator('#inputs').isEnabled(),true);
      }
      await page.close();
      console.log('PASS consent, real inference and reset',new URL(url).protocol);
    }
    const page=await ctx.newPage();
    await page.route('**/synthetic-guard', route => route.fulfill({contentType:'text/html',body:'<!doctype html><title>Guard fixture</title>'}));
    await page.goto('http://127.0.0.1:8081/synthetic-guard');
    await page.evaluate(()=>{
      window.attempts=0;
      window.sentLabels=[];
      window.chrome={runtime:{
        onMessage:{addListener(callback){window.guardMessage=callback;}},
        sendMessage:request=>{window.sentLabels.push(request.text);return Promise.resolve('Chưa đủ bằng chứng');}
      }};
      document.body.innerHTML='<form><input type="password"><button>Thanh toán</button></form>';
      document.querySelector('form').addEventListener('submit',e=>{e.preventDefault();window.attempts++;});
    });
    await page.addScriptTag({path:path.join(ext,'content.js')});
    await page.evaluate(()=>window.guardMessage({type:'guard-toggle'},null,()=>{}));
    const button=page.getByRole('button',{name:'Thanh toán'});
    const messages=[];
    page.on('dialog', async dialog => {
      messages.push(dialog.message());
      await dialog.accept();
    });
    await button.click();
    await page.waitForFunction(()=>document.querySelector('button') && window.attempts===0);
    assert.equal(messages.length,2);
    await page.locator('input').fill('synthetic-form-secret');
    await page.locator('form').evaluate(form=>form.setAttribute('action','/changed-destination'));
    await button.click();
    assert.equal(await page.evaluate(()=>window.attempts),0);
    assert.equal(messages.length,4);
    assert.deepEqual(await page.evaluate(()=>window.sentLabels),['Thanh toán','Thanh toán']);
    await button.click();
    assert.equal(await page.evaluate(()=>window.attempts),1);
    console.log('PASS guard confirmation, no replay and one explicit form submit');
  }finally{await ctx.close();proxy.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
