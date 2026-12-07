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

  });
  const module = fs.readFileSync(root+'/robol2l_deploy/web/experiment.js','utf8');
  await page.addScriptTag({content:`
    const $=id=>document.getElementById(id);
    const el=(tag,cls,text)=>{const e=document.createElement(tag);e.className=cls||'';e.textContent=text||'';return e};
    const experiment={session_id:'fixture',attempts:8,versions:Array.from({length:8},(_,i)=>({
      version:'v0'+i,status:'finished',outcome:'task_incomplete',reason:'测试记录 / Test record'}))};
    let jumpTo=null,replaySubmitting=false;
    const bind=()=>{}, loadRecords=async()=>{}, renderControls=()=>{},notice=()=>{},refresh=async()=>{},request=async(path,body)=>{window.submitted={path,body}};
    ${module.slice(module.indexOf('  const VERDICTS'),module.indexOf('  const FIELDS'))}
    renderVersions();
    for(const body of document.querySelectorAll('.exp-version-body')){
      body.insertAdjacentHTML('beforeend','<p>Long record</p>'.repeat(55)+'<p class="record-end">Record end</p>');
    }
  `});
  const button=page.getByRole('button',{name:'复位并重跑 v01 / Reset and rerun v01'});
  const cardBounds=await page.locator('[data-version="v01"]').boundingBox();
  const buttonBounds=await button.boundingBox();
  assert(cardBounds.x+cardBounds.width-buttonBounds.x-buttonBounds.width<18 && buttonBounds.y-cardBounds.y<18,
    'The rerun button must stay at the top right of each card');
  page.once('dialog',dialog=>dialog.dismiss());
  await button.click();
  assert.equal(await page.evaluate(()=>window.submitted),undefined);
  const video = page.locator('[data-version="v01"] > summary input[type=checkbox]');
  assert.ok(await video.isVisible());
  await video.check();
  assert.equal(await page.locator('[data-version="v01"]').evaluate(e=>e.open),false);
  page.once('dialog',dialog=>dialog.accept());
  await button.click();
  assert.deepEqual(await page.evaluate(()=>window.submitted),{path:'experiment/replay',
    body:{session_id:'fixture',version:'v01',expected_attempt:8,expected_replays:0,confirmed:true,record_global:true}});
  assert.equal(await page.locator('[data-version="v01"]').evaluate(e=>e.open),false,'Replay click must leave disclosure alone');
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
   assert.equal(after.panel,0,'Heading must stay outside the scroller');
   assert(after.body>0,'Mouse wheel must scroll only the version list');
   const fixedHeading = await page.locator('.exp-version-heading').boundingBox();
   const list = await page.locator(selectors.body).boundingBox();
   assert(list.y >= fixedHeading.y + fixedHeading.height - 1,'List must be clipped below the heading');
   // Collapse/reopen a nested version after scroll, then traverse all eight records.
   for(let i=0;i<12;i++){await page.mouse.wheel(0,900);await page.waitForTimeout(20);}
   await page.locator('[data-version="v07"]>summary').click();
   await page.locator(selectors.panel).scrollIntoViewIfNeeded();
   const current=await page.locator(selectors.panel).boundingBox();
   await page.mouse.move(current.x+current.width/2,current.y+Math.min(current.height-15,110));
   for(let i=0;i<14;i++){await page.mouse.wheel(0,1200);await page.waitForTimeout(20);}
   const end=page.locator('[data-version="v07"] .record-end');
   const visible=await end.evaluate(e=>{const b=e.getBoundingClientRect(),p=document.querySelector('#exp-versions-card').getBoundingClientRect();return b.top>=p.top && b.bottom<=p.bottom && b.bottom<=innerHeight});
   if(!visible){await page.screenshot({path:'/tmp/franka-scroll-failure.png'});console.log(await end.evaluate(e=>({end:e.getBoundingClientRect().toJSON(),panel:document.querySelector('#exp-versions-card').getBoundingClientRect().toJSON(),list:document.querySelector('#exp-versions').parentElement.getBoundingClientRect().toJSON()})));}
   assert(visible,'The end of the final version must be reachable with wheel scrolling');
   // Keyboard scrolling should work when the reader is focused.
   await page.locator(selectors.body).focus();
   await page.keyboard.press('Home');await page.waitForTimeout(100);
   await page.keyboard.press('PageDown');await page.waitForTimeout(150);
   assert(await page.locator(selectors.body).evaluate(e=>e.scrollTop)>0,'Focused reader must support PageDown');
  }
  await page.close();
 }
 await browser.close();
 console.log('Expanded version records scroll to the end with wheel and keyboard at all three viewport sizes.');
})().catch(e=>{console.error(e);process.exit(1)});
