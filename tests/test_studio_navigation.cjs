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
    const fs=require('node:fs'), out=process.env.STUDIO_SCREENSHOT_DIR;
    if(out) fs.mkdirSync(out,{recursive:true});
    for(const width of [1440,390,820,1920]) {
      const page=await browser.newPage({viewport:{width,height:width===390?844:960}});
      const errors=[], writes=[], frames=[];
      page.on('pageerror',err=>console.error(err.stack));page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/*',async route=>{
        const r=route.request(),u=new URL(r.url());
        if(u.origin!==base)return route.abort();
        if(u.pathname.endsWith('/stream'))frames.push(u.searchParams.get('camera'));
        if(u.pathname.endsWith('/services'))return route.fulfill({json:{perception:{},model:{}}});
        if(r.method()!=='GET' && !u.pathname.includes('/page/') &&
          !(u.pathname.endsWith('/desk-operation') && r.postDataJSON().action==='status')) {
          writes.push(u.pathname);return route.abort();
        }
        return route.continue();
      });
      const station=await page.request.get(base+'/hardware');
    assert.equal(station.url(),base+'/studio');
    assert.match(await station.text(),/data-station="operator"/);
    await page.goto(base+'/fixture-workbench');await page.waitForFunction(()=>document.querySelector('#backend').textContent.includes('Simulation'));
      await page.waitForFunction(()=>document.querySelector('#exp-desk-badge').textContent==='Available' && document.querySelector('#exp-desk-title').textContent==='No control holder');
      assert.equal(await page.locator('.page-panel:visible').getAttribute('id'),'experiment-panel');
      async function checkLayout(){
        const size=await page.evaluate(()=>({body:document.documentElement.scrollWidth,view:innerWidth}));
        assert.ok(size.body<=size.view+1,JSON.stringify({width,...size}));
      }
      async function go(id) {
        if(width<=850) await page.click('#studio-menu');
        const link=page.locator('#navigation [data-panel="'+id+'"]');
        if(await link.evaluate(e=>e.closest('details') && !e.closest('details').open))await page.click('#navigation .tools-menu>summary');
        await link.click();
        await page.locator('#'+id).waitFor({state:'visible'});
        assert.equal(await page.locator('.page-panel:visible').getAttribute('id'),id);
        assert.equal(await link.getAttribute('aria-current'),'page');
        await checkLayout();
      }
      await checkLayout();
      if(out && [390,1440].includes(width))await page.screenshot({path:path.join(out,'desk-'+width+'.png')});
      assert.ok(await page.locator('#exp-start').isDisabled());
      assert.equal(frames.length,0);
      await page.click('#studio-preview>summary');
      await page.waitForFunction(()=>document.querySelector('#studio-camera-slot img[data-camera="global"][data-depth="0"]')?.naturalWidth>0);
      assert.ok(frames.length && frames.every(n=>n==='global'));
      await page.selectOption('#studio-camera-choice','wrist');
      await page.waitForFunction(()=>document.querySelector('#studio-camera-slot img[data-camera="wrist"][data-depth="0"]')?.naturalWidth>0);
      assert.ok(await page.locator('#studio-camera-slot .camera-card[data-camera="global"]').isHidden());
      await page.click('#studio-preview>summary');
      await page.waitForFunction(()=>!document.querySelector('#cameras img[src]'));
      await page.fill('#exp-goal','draft survives navigation');
      await go('recovery-panel');
      await page.waitForFunction(()=>document.querySelector('#exp-desk-acquire').textContent.includes('Acquire control'));
      assert.ok(await page.locator('#exp-desk-controller').isDisabled());
      assert.ok(await page.locator('#exp-desk-controller').isVisible());
      if(out && width===1440)await page.screenshot({path:path.join(out,'recovery-1440.png')});
      await go('history-panel');assert.ok(await page.locator('#exp-records-search').isVisible());
      await go('setup-panel');assert.ok(await page.locator('#exp-settings>summary').isVisible());
      await go('observe-panel');assert.ok(await page.locator('#move-offset').isVisible());
      await go('cap-panel');await go('motion-panel');await go('perception-panel');await go('api-panel');await go('evidence-panel');
      await go('experiment-panel');
      assert.equal(await page.locator('#exp-goal').inputValue(),'draft survives navigation');
      await page.goBack();await page.waitForFunction(()=>!document.querySelector('#evidence-panel').hidden);
      assert.deepEqual(errors,[]);assert.deepEqual(writes,[]);
      console.log('Studio navigation verified at '+width+' px; no device commands.');
      await page.close();
    }
  } finally {
    if(browser)await browser.close();
    const done=fixture.exitCode===null?once(fixture,'exit'):Promise.resolve([fixture.exitCode]);fixture.stdin.end();
    const [rc]=await done;assert.equal(rc,0);
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
