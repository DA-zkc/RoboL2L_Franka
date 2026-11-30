// Browser regression: expand long records, scroll with the wheel, and reach the final line.
// Run with Playwright installed, or set PLAYWRIGHT_MODULE to its module path.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const root=require('node:path').resolve(__dirname,'..');
const selectors={panel:'#exp-versions-card',body:'#exp-versions-card>.exp-version-list'};
(async()=>{
 const browser=await chromium.launch({headless:true});
 for(const size of [{width:1600,height:1000},{width:1280,height:800},{width:390,height:844}]){
  const page=await browser.newPage({viewport:size});
  await page.route('**/*',r=>r.abort()); // The test cannot reach any service or device.
  const html=fs.readFileSync(root+'/robol2l_deploy/web/index.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,'').replace(/<link[^>]*rel="stylesheet"[^>]*>/g,'');
  await page.setContent(html);
  await page.addStyleTag({content:fs.readFileSync(root+'/robol2l_deploy/web/style.css','utf8')});
  await page.evaluate(()=>{
   document.body.classList.add('experiment-view');
   document.querySelectorAll('.page-panel').forEach(e=>e.hidden=e.id!=='experiment-panel');
   document.querySelector('#backend').textContent='UI 测试 · 无硬件 / Layout fixture';
   document.querySelector('#exp-now-title').textContent='等待复位 / Waiting for reset';
   document.querySelector('#exp-budget').innerHTML=Array.from({length:8},(_,i)=>`<button class="exp-slot">v0${i}</button>`).join('');
   document.querySelector('#exp-versions-empty').hidden=true;
   document.querySelector('#exp-version-count').textContent='8';
   document.querySelector('#exp-desk-state').hidden=false;
   document.querySelector('#exp-desk-state').innerHTML=['模式 / Mode','FCI','本服务控制权 / This session','制动器 / Brakes'].map(label=>`<div class="desk-metric"><span>${label}</span><strong>测试状态 / Fixture</strong></div>`).join('');
   document.querySelector('#exp-versions').innerHTML=Array.from({length:8},(_,i)=>`<details class="exp-version" data-version="v0${i}"><summary><span class="exp-version-id">v0${i}</span><span class="exp-version-sum">长版本记录测试 / Long record fixture</span></summary><div class="exp-version-body">${Array.from({length:35},(_,n)=>`<div class="exp-record"><span>POST · ${n}</span><p>这是一段用于验证滚动的测试记录。Analysis, program feedback, and evidence remain accessible.</p></div>`).join('')}<p class="record-end">v0${i} 记录结尾 / Record end</p></div></details>`).join('');
  });
  assert.equal(await page.locator('#exp-versions-card>summary').count(),0,'Version list must not have an outer disclosure');
  assert.equal(await page.locator('.exp-version:not([open])').count(),8,'Versions are individually collapsed');
  if(process.env.SCREENSHOT_DIR) await page.screenshot({path:`${process.env.SCREENSHOT_DIR}/versions-${size.width}.png`});
  await page.locator('[data-version="v00"]>summary').click();
  const before=await page.evaluate(s=>Object.fromEntries(Object.entries(s).map(([k,v])=>{const e=document.querySelector(v);return[k,{client:e.clientHeight,scroll:e.scrollHeight,top:e.scrollTop,overflow:getComputedStyle(e).overflowY}]})),selectors);
  const rect=await page.locator(selectors.panel).boundingBox();
  await page.mouse.move(rect.x+rect.width/2,rect.y+Math.min(rect.height-15,110));
  await page.mouse.wheel(0,700);
  await page.waitForTimeout(200);
  const after=await page.evaluate(s=>Object.fromEntries(Object.entries(s).map(([k,v])=>[k,document.querySelector(v).scrollTop])),selectors);
  console.log(JSON.stringify({size,before,after}));
  {
   assert(after.panel>0 || after.body>0,'Mouse wheel must scroll expanded records');
   // Collapse/reopen a nested version after scroll, then traverse all eight records.
   for(let i=0;i<12;i++){await page.mouse.wheel(0,900);await page.waitForTimeout(20);}
   await page.locator('[data-version="v07"]>summary').click();
   await page.locator(selectors.panel).scrollIntoViewIfNeeded();
   const current=await page.locator(selectors.panel).boundingBox();
   await page.mouse.move(current.x+current.width/2,current.y+Math.min(current.height-15,110));
   for(let i=0;i<14;i++){await page.mouse.wheel(0,1200);await page.waitForTimeout(20);}
   const end=page.locator('[data-version="v07"] .record-end');
   const visible=await end.evaluate(e=>{const b=e.getBoundingClientRect(),p=document.querySelector('#exp-versions-card').getBoundingClientRect();return b.top>=p.top && b.bottom<=p.bottom && b.bottom<=innerHeight});
   assert(visible,'The end of the final version must be reachable with wheel scrolling');
   // Keyboard scrolling should work when the reader is focused.
   await page.locator(selectors.panel).focus();
   await page.keyboard.press('Home');await page.waitForTimeout(100);
   await page.keyboard.press('PageDown');await page.waitForTimeout(150);
   assert(await page.locator(selectors.panel).evaluate(e=>e.scrollTop)>0,'Focused reader must support PageDown');
  }
  await page.close();
 }
 await browser.close();
 console.log('Expanded version records scroll to the end with wheel and keyboard at all three viewport sizes.');
})().catch(e=>{console.error(e);process.exit(1)});
