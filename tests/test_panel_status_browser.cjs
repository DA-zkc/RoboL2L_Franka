// Open only an ephemeral MockAdapter server. Never navigate to the station ports.
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const {spawn} = require('node:child_process'), {once} = require('node:events');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const fixture = spawn(process.env.STUDIO_PYTHON || path.join(root,'.venv/bin/python'), ['-u','-c', `
import tempfile,threading,sys
from pathlib import Path
from experiment_player.core import Console
from experiment_player.server import Server,handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
with tempfile.TemporaryDirectory() as tmp:
    runtime=StationRuntime(MockAdapter(),Path(tmp)/'runtime', initial_position_path=Path(tmp)/'fixed.json')
    runtime.capture_initial_position(True)
    console=Console(Path(tmp)/'console')
    class LegacyFixture(hardware_handler(handler(console), runtime)):
        def do_GET(self):
            if self.path == '/fixture-shell.mjs':
                if not self.trusted(): return self.send(403, {'error':'origin_rejected'})
                return self.reply(200,Path('robol2l_deploy/web/workbench-shell.mjs').read_bytes(),'text/javascript')
            if self.path == '/fixture-workbench':
                if not self.trusted(): return self.send(403, {'error':'origin_rejected'})
                return self.reply(200,Path('robol2l_deploy/web/index.html').read_bytes().replace(b'<body ', b'<body id="station-widgets" ').replace(b'<html ', b'<html data-station="operator" ').replace(b'</body>',b'<script type="module" src="/fixture-shell.mjs"></script></body>'),'text/html')
            return super().do_GET()
    s=Server(('127.0.0.1',0), LegacyFixture)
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
    let fci='Inactive', mode='Execution', brakes='Unlocked', deskReply, onUnlock;
    const unlockRequest=new Promise(resolve=>{onUnlock=resolve;});
    let owned=true, recovery=null, nativeMode=null;
    let phase=null,failExperiment=false,failRuntime=false, heldResponse, timedOut=0, polls=0;
    page.on('pageerror',err=>console.error(err.stack));page.on('pageerror',err=>errors.push(err.message));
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
        if (u.pathname.includes('/page/') || u.pathname.endsWith('/experiment/capture-next-position')) return route.continue();
        if (deskReply && u.pathname.endsWith('/desk-operation') && req.postDataJSON().action==='status')
          return route.fulfill(deskReply);
        if (u.pathname.endsWith('/unlock')) {onUnlock(route);return;}
        const action=req.postDataJSON().action;
        if(action==='programming') {mode='Programming';fci='Inactive';}
        if(action==='execution') {mode='Execution';fci='Active';}
        if(action==='enable_fci') fci='Active';
        if(action==='acquire') owned=true;
        if(u.pathname.endsWith('/desk-control/release')) owned=false;
        if(action==='confirm_recovery') recovery=null;
        if(action==='controller_recover') nativeMode=null;
        return route.fulfill({json:{ok:true,state:{operating_mode:mode,brake_state:brakes,fci,recovery,
          recovery_view_id:recovery?.id,confirmable:!!recovery,start_blocker:mode!=='Execution'?'desk_execution_required':fci==='Inactive'?'desk_fci_inactive':null,has_control:owned}}});
      }
      if (u.pathname.endsWith('/agent-activity')) return route.fulfill({json:{session_id:'fixture',tool:'write_file',time:Date.now()/1000}});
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
      if (u.pathname.endsWith('/hardware/state') && nativeMode) {
        const response=await route.fetch(), json=await response.json();
        json.connection={status:'error',error_details:{message:'robot_not_idle',details:{robot_state:{
          mode_name:nativeMode,has_errors:true,timestamp_s:Date.now()/1000}}}};
        return route.fulfill({response,json});
      }
      await route.continue();
    });
    const station=await page.request.get(base+'/hardware');
    assert.equal(station.url(),base+'/studio');
    assert.match(await station.text(),/data-station="operator"/);
    await page.goto(base+'/fixture-workbench#experiment-panel');
    await page.fill('#exp-goal','mock task');await page.fill('#exp-criteria','mock criterion');
    const wait=fn=>page.waitForFunction(fn);
    await wait(()=>document.querySelector('#exp-start').disabled && document.querySelector('#exp-start-blocker').textContent.includes('FCI') && !document.querySelector('#exp-desk-execution').disabled);
    assert.equal(await page.locator('#exp-desk-execution').isEnabled(),true);
    // Change Desk just before a click, without a poll. The click may only read status.
    await page.locator('#studio-hand>summary').click();
    mode='Programming';
    await page.locator('[data-manual-width="0"]').click();
    await wait(()=>document.querySelector('#gripper-mode-hint').textContent.includes('Pilot') &&
      document.querySelector('#manual-gripper').disabled && document.querySelector('#exp-desk-programming').disabled &&
      !document.querySelector('#exp-desk-execution').disabled);
    assert.match(await page.locator('#action-result').textContent(),/Gripper command was not sent.*Programming.*Pilot/);
    assert.equal(await page.locator('[data-manual-width="8"]').isDisabled(),true);
    assert.equal(await page.locator('[data-manual-width="0"]').isDisabled(),true);
    assert.equal(await page.locator('#exp-desk-execution').isEnabled(),true);
    assert.equal(await page.locator('#exp-unlock').isDisabled(),true);
    await page.click('[data-panel="recovery-panel"]');
    brakes='Locked';
    await wait(()=>!document.querySelector('#exp-unlock').disabled);
    page.once('dialog',d=>d.accept());
    await page.locator('#exp-unlock').click();
    await wait(()=>document.querySelector('#exp-unlock-result').textContent.includes('Waiting for Desk to confirm the brake state'));
    assert.doesNotMatch(await page.locator('#exp-unlock-result').textContent(),/Grant|交接|30 秒|30 seconds|handover/);
    const pendingUnlock=await unlockRequest;
    brakes='Unlocked';
    await pendingUnlock.fulfill({json:{ok:true,synthetic:true,brake_state:brakes}});
    await wait(()=>document.querySelector('#exp-unlock-result').textContent.includes('Mock unlock only; not physical evidence'));
    mode='Execution';
    fci='Active'; // External Desk change, no operator refresh.
    await wait(()=>document.querySelector('#exp-start').disabled===false &&
      document.querySelector('#backend').textContent.includes('Simulation'));
    assert.equal(await page.locator('#exp-desk-execution').isDisabled(),true);
    assert.equal(await page.locator('#exp-desk-programming').isEnabled(),true);
    assert.equal(await page.locator('#manual-gripper').isEnabled(),true);
    assert.equal(frames.length,0);
    assert.equal(await page.locator('#exp-desk-controller').isDisabled(),true);
    const clickReady=async id=>{
      await page.waitForFunction(i=>!document.getElementById(i).disabled,id);
      page.once('dialog',d=>d.accept());
      await page.locator('#'+id).click();
    };
    const control='#exp-desk-acquire';
    await clickReady('exp-desk-programming');
    await clickReady('exp-desk-execution');
    await wait(()=>!document.querySelector('#exp-desk-programming').disabled);
    fci='Inactive';
    await wait(()=>document.querySelector('#exp-desk-execution').textContent.includes('Enable FCI') && !document.querySelector('#exp-desk-execution').disabled);
    await clickReady('exp-desk-execution');
    await wait(()=>!document.querySelector('#exp-desk-programming').disabled);
    await page.locator(control).click();
    await wait(()=>document.querySelector('#exp-desk-acquire').textContent.includes('Acquire control') && !document.querySelector('#exp-desk-acquire').disabled);
    await page.locator(control).click();
    await wait(()=>document.querySelector('#exp-desk-acquire').textContent.includes('Release control') && !document.querySelector('#exp-desk-acquire').disabled);
    nativeMode='reflex';
    await clickReady('exp-desk-controller');
    await wait(()=>document.querySelector('#exp-desk-controller').disabled && !document.querySelector('#exp-desk-acquire').disabled);
    recovery={type:'SafetyError',id:'original'};
    await page.waitForFunction(()=>!document.querySelector('#exp-desk-recovery').disabled);
    // The confirmation covered one recovery. Desk changes it before the status recheck.
    page.once('dialog',async d=>{recovery={type:'SafeInputUnacknowledged',id:'changed'};await d.accept();});
    await page.locator('#exp-desk-recovery').click();
    await wait(()=>document.querySelector('#exp-unlock-result').textContent.includes('was not sent · Device state changed'));
    await clickReady('exp-desk-recovery');
    await wait(()=>document.querySelector('#exp-desk-recovery').disabled && !document.querySelector('#exp-desk-acquire').disabled);
    await page.click('[data-panel="experiment-panel"]');
    const saveStart = page.locator('#exp-next-position-save');
    assert.match(await page.locator('#exp-next-position').textContent(), /uses the fixed start/);
    await saveStart.click();
    await wait(()=>/One-time start.*[0-9a-f]{12}$/.test(document.querySelector('#exp-next-position').textContent));
    // A status timeout must not overwrite the receipt/error from an operator call.
    await page.evaluate(()=>notice('已保存的动作回执 / Existing action receipt'));
    failExperiment=true;
    await wait(()=>document.querySelector('#exp-sample-status').textContent.includes('Last known'));
    assert.match(await page.locator('#exp-desk-guidance').textContent(),/Motion may continue/);
    assert.equal(await page.locator('#exp-start').isDisabled(),true);
    assert.match(await page.locator('#notice').textContent(),/Existing action receipt/);
    assert.equal(timedOut,1);
    assert.match(await page.locator('#poll-timing').textContent(),/experiment\/state  timeout/);
    failExperiment=false;
    if (heldResponse) await heldResponse.abort().catch(()=>{});
    await wait(()=>!document.querySelector('#exp-sample-status').textContent && !document.querySelector('#exp-start').disabled);
    // A held station lease and a real read error may both arrive as HTTP 409.
    deskReply={status:409,json:{error:'safety_interlock: station_busy',message_zh:'上一项操作仍在进行，请等待完成'}};
    await wait(()=>document.querySelector('#exp-desk-badge').textContent.includes('Busy'));
    assert.equal(await page.locator('#exp-desk-availability').getAttribute('data-tone'),'busy');
    assert.doesNotMatch(await page.locator('#exp-desk-availability').textContent(),/失败|故障|检查连接|Check connection/i);
    assert.equal(await page.locator('#exp-desk-acquire').isDisabled(),true);
    deskReply=null;
    await wait(()=>!document.querySelector('#exp-desk-acquire').disabled);
    deskReply={status:409,json:{error:'desk_connection_or_status_failed',message_zh:'Desk 连接中断'}};
    await wait(()=>document.querySelector('#exp-desk-availability').dataset.tone==='error' &&
      document.querySelector('#exp-desk-guidance').textContent.includes('Desk 连接中断'));
    deskReply=null;
    await wait(()=>!document.querySelector('#exp-desk-acquire').disabled);
    failRuntime=true;
    await wait(()=>document.querySelector('#runtime-read-status').textContent.includes('Snapshot busy'));
    assert.equal(await page.locator('#manual-gripper').isDisabled(),true);
    failRuntime=false;
    await wait(()=>!document.querySelector('#runtime-read-status').textContent && !document.querySelector('#manual-gripper').disabled);
    assert.match(await page.locator('#notice').textContent(),/Existing action receipt/);
    phase='generating';
    await wait(()=>!document.querySelector('#exp-agent-activity').hidden && document.querySelector('#exp-agent-activity').textContent.includes('write_file'));
    phase='executing';
    await wait(()=>document.querySelector('#exp-agent-activity').hidden);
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
    await page.locator('#experiment-panel').waitFor({state:'visible'});
    assert.equal(await page.locator('#cameras img[src]').count(),0);
    await page.waitForTimeout(400);
    const count=frames.length;
    await page.waitForTimeout(350);
    assert.equal(frames.length,count);
    assert.deepEqual(posts.filter(([p,b])=>!p.includes('/page/') && !(p.endsWith('/desk-operation') && b.action==='status')),
      [['/api/hardware/unlock',{confirmed:true}],
       ...['programming','execution','enable_fci'].map(action=>['/api/hardware/desk-operation',{action,confirmed:true}]),
       ['/api/hardware/desk-control/release',{}],
       ...['acquire','controller_recover'].map(action=>['/api/hardware/desk-operation',{action,confirmed:true}]),
       ['/api/hardware/desk-operation',{action:'confirm_recovery',confirmed:true,recovery_view_id:'changed'}],
       ['/api/hardware/experiment/capture-next-position',{confirmed:true}]]);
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
