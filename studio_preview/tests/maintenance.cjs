const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const p=await browser.newPage(); const origin='http://maintenance.test';
  const writes=[];let state={explicit_save:true,camera:'已连接',robot:'已连接',still:true,quality:{corners:20},busy:false,message:'',sessions:['previous'],session:{id:'fixture',status:'collecting',fit_count:12,heldout_count:0,diversity:[.2,.16],rows:[]}};
  await p.route('**/*',route=>{
    const u=new URL(route.request().url());if(u.origin!==origin)return route.abort();
    if(u.pathname==='/api/status')return state?route.fulfill({json:state}):route.fulfill({status:503,body:''});
    if(route.request().method()==='POST'){writes.push([u.pathname,route.request().postDataJSON()]);return route.fulfill({status:202,json:{accepted:true}});}
    if(u.pathname==='/frame.jpg')return route.fulfill({status:503,body:''});
    const name={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}[u.pathname];
    if(!name)return route.abort();return route.fulfill({contentType:name.endsWith('html')?'text/html':name.endsWith('css')?'text/css':'application/javascript',body:readFileSync(join(__dirname,'../maintenance',name))});
  });
  await p.goto(origin);await p.waitForFunction(()=>!document.querySelector('[data-op=fit]').disabled);
  assert.equal(await p.locator('[data-op=validate]').isDisabled(),true);
  await p.keyboard.press('Space');assert.equal(writes.length,0);
  state.still=false;await p.waitForFunction(()=>document.querySelector('[data-op=capture]').disabled);
  state.still=true;await p.waitForFunction(()=>!document.querySelector('[data-op=capture]').disabled);
  await p.locator('[data-op=capture]').click();assert.deepEqual(writes,[['/api/capture',{role:'fit'}]]);
  state.draft_id='fresh';state.result={joint_rms_px:.42};
  await p.locator('[data-op=save]').click();assert.deepEqual(writes.at(-1),['/api/save',{session:'fixture',draft:'fresh'}]);
  assert.match(await p.locator('#fit-result').innerText(),/Unsaved fit.*0.420 px/);
  state.draft_id=null;state.session.candidate='fit.json';
  await p.waitForFunction(()=>!document.querySelector('[data-op=validate]').disabled);
  await p.locator('[data-op=validate]').click();assert.deepEqual(writes.at(-1),['/api/capture',{role:'heldout'}]);
  state=null;await p.waitForFunction(()=>document.querySelector('[data-op=fit]').disabled);
  for(const b of await p.locator('[data-op]').all())assert.equal(await b.isDisabled(),true);
  assert.equal(await p.locator('#export').isVisible(),false);
  assert.ok(!/[\u3400-\u9fff]/.test(await p.locator('body').innerText()));
  console.log('PASS · calibration capture roles, candidate gate, offline controls and English feedback');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
