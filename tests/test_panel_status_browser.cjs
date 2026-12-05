// Open only an ephemeral MockAdapter server. Never navigate to the station ports.
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const {spawn} = require('node:child_process'), {once} = require('node:events');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const fixture = spawn(path.join(root,'.venv/bin/python'), ['-u','-c', `
import tempfile,threading,sys
from pathlib import Path
from franka_player.core import Console
from franka_player.server import Server,handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
with tempfile.TemporaryDirectory() as tmp:
    runtime=StationRuntime(MockAdapter(),Path(tmp)/'runtime', initial_position_path=Path(tmp)/'fixed.json')
    runtime.capture_initial_position(True)
    console=Console(Path(tmp)/'console')
    s=Server(('127.0.0.1',0), hardware_handler(handler(console), runtime))
    t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
    print(s.server_port,flush=True)
    try: sys.stdin.readline()
    finally:
        s.shutdown();s.server_close();runtime.close();console.shutdown()
    assert not runtime.jobs and runtime.adapter.executions==0
`], {cwd:root,stdio:['pipe','pipe','inherit']});
(async()=>{
  let browser;
  try {
    const first=await fixture.stdout[Symbol.asyncIterator]().next();
    assert.ok(!first.done,'Mock station failed to start');
    const port=Number(first.value.toString().trim());
    assert.ok(port>1024 && port!==8770 && port!==8771);
    const base='http://127.0.0.1:'+port;
    browser=await chromium.launch({headless:true});
    const page=await browser.newPage();
    page.setDefaultTimeout(8000);
    const errors=[], posts=[], frames=[];
    let phase=null,failExperiment=false,failRuntime=false, heldResponse, timedOut=0, polls=0;
    page.on('pageerror',err=>errors.push(err.message));
    await page.addInitScript(()=>{
      // Shorten only test deadlines so a hanging response exercises the real abort.
      const timeout=AbortSignal.timeout.bind(AbortSignal);
      AbortSignal.timeout=ms=>timeout(ms===15000?1800:ms);
    });
    await page.route('**/*',async route=>{
      const req=route.request(), u=new URL(req.url());
      if (u.origin!==base) return route.abort();
      if (req.method()!=='GET') {
        posts.push([u.pathname, req.postDataJSON()]);
        if (u.pathname.endsWith('/experiment/capture-next-position')) return route.continue();
        return route.fulfill({json:{ok:true,state:{operating_mode:'Execution',brake_state:'Unlocked',fci:'Active',has_control:true}}});
      }
      if (u.pathname.endsWith('/services')) return route.fulfill({json:{model:{},perception:{}}});
      if (u.pathname.endsWith('/stream')) frames.push(u.searchParams.toString());
      if (u.pathname.endsWith('/experiment/state')) {
        polls++;
        if (failExperiment) {heldResponse=route;timedOut++;return;}
        if (phase) {
          const response=await route.fetch(), e=await response.json();
          Object.assign(e,{session_id:'fixture',status:phase,busy:true,desk_busy:true,
            versions:[{version:'v00',status:'dispatched',reason:'Simulated program'}]});
          return route.fulfill({response,json:e});
        }
      }
      if (u.pathname.endsWith('/hardware/state') && failRuntime)
        return route.fulfill({status:503,json:{error:'status_sample_busy'}});
      await route.continue();
    });
    await page.goto(base+'/hardware#experiment-panel');
    const wait=fn=>page.waitForFunction(fn);
    await wait(()=>document.querySelector('#exp-start').disabled===false &&
      document.querySelector('#backend').textContent.includes('Simulation'));
    assert.equal(frames.length,0);
    const saveStart = page.locator('#exp-next-position-save');
    assert.match(await page.locator('#exp-next-position').textContent(), /uses the fixed start/);
    await saveStart.click();
    await wait(()=>/One-time start.*[0-9a-f]{12}$/.test(document.querySelector('#exp-next-position').textContent));
    // A status timeout must not overwrite the receipt/error from an operator call.
    await page.evaluate(()=>notice('已保存的动作回执 / Existing action receipt'));
    failExperiment=true;
    await wait(()=>document.querySelector('#exp-sample-status').textContent.includes('Last known'));
    assert.match(await page.locator('#exp-desk-guidance').textContent(),/运动/);
    assert.equal(await page.locator('#exp-start').isDisabled(),true);
    assert.match(await page.locator('#notice').textContent(),/Existing action receipt/);
    assert.equal(timedOut,1);
    assert.match(await page.locator('#poll-timing').textContent(),/experiment\/state  timeout/);
    failExperiment=false;
    if (heldResponse) await heldResponse.abort().catch(()=>{});
    await wait(()=>!document.querySelector('#exp-sample-status').textContent && !document.querySelector('#exp-start').disabled);
    failRuntime=true;
    await wait(()=>document.querySelector('#runtime-read-status').textContent.includes('Snapshot busy'));
    assert.equal(await page.locator('#manual-gripper').isDisabled(),true);
    failRuntime=false;
    await wait(()=>!document.querySelector('#runtime-read-status').textContent && !document.querySelector('#manual-gripper').disabled);
    assert.match(await page.locator('#notice').textContent(),/Existing action receipt/);
    phase='executing';
    await wait(()=>document.querySelector('#exp-versions').textContent.includes('v00'));
    assert.equal(await saveStart.isVisible(),false);
    const versionText=await page.locator('#exp-versions').textContent();
    failExperiment=true;
    await wait(()=>document.querySelector('#exp-sample-status').textContent.includes('Last known'));
    assert.equal(await page.locator('#exp-versions').textContent(),versionText);
    assert.equal(await page.locator('#exp-pause').isEnabled(),true);
    failExperiment=false;phase=null;
    if (heldResponse) await heldResponse.abort().catch(()=>{});
    await wait(()=>!document.querySelector('#exp-sample-status').textContent && !document.querySelector('#exp-start').disabled);
    await page.click('[data-panel="observe-panel"]');
    await wait(()=>[...document.querySelectorAll('#cameras img[data-depth="0"]')].every(i=>i.naturalWidth>0));
    assert.ok(frames.length>=2 && frames.every(s=>s.includes('single=1') && s.includes('depth=0')));
    await page.locator('#cameras details summary').first().click();
    await wait(()=>document.querySelector('#cameras img[data-depth="1"]').naturalWidth>0);
    await page.click('[data-panel="experiment-panel"]');
    assert.equal(await page.locator('#cameras img[src]').count(),0);
    await page.waitForTimeout(400);
    const count=frames.length;
    await page.waitForTimeout(350);
    assert.equal(frames.length,count);
    assert.deepEqual(posts.filter(([p,b])=>!(p.endsWith('/desk-operation') && b.action==='status')),
      [['/api/hardware/experiment/capture-next-position',{confirmed:true}]]);
    assert.match(await page.locator('#poll-timing').textContent(), /state  503/);
    assert.deepEqual(errors,[]);
    assert.ok(polls>=3);
    console.log('Browser verified experiment progress recovery, operator receipt isolation, snapshot contention, and visible-only JPEG previews.');
  } finally {
    if(browser)await browser.close();
    const done=fixture.exitCode===null?once(fixture,'exit'):Promise.resolve([fixture.exitCode]);fixture.stdin.end();
    const [rc]=await done;assert.equal(rc,0);
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
