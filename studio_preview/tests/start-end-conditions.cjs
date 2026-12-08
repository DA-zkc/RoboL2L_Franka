// Browser fault injection. Every request is fulfilled locally or aborted.
// The native Mock Runtime round trips are covered separately by browser.cjs.
const {chromium}=require('playwright'), assert=require('node:assert/strict');
const fs=require('node:fs'), path=require('node:path');
const assets=path.resolve(__dirname,'../static'), origin='http://127.0.0.1:49151';
const con=[
  ['healthy',true],['fci-off',false,/Enable FCI/],['programming',false,/Switch to Execution/],
  ['brakes',false,/joint brakes/],['recovery',false,/reported recovery/],
  ['no-login',false,/no Desk credentials/],['bad-login',false,/rejected the sign-in/],
  ['desk-outage',false,/Desk state unverified/],['page-disconnected',false,/control page to reconnect/],
  ['other-holder',true],['busy',false,/Station busy/],
  ['runtime-offline',false,/Experiment status unavailable/],['start-receipt-lost',true],
  ['preflight-connection-lost',true],['end-receipt-lost',true],['legacy-busy',true],['end-stale-session',true],['fci-changes-on-confirm',true]
];
async function check(browser,name,canStart,expected,active,round){
  const ctx=await browser.newContext({serviceWorkers:'block'});
  const p=await ctx.newPage();p.setDefaultTimeout(6000);
  let run=active,ended=false,fciChanged=false,ready=false,preflightLost=false,offline=false;
  const writes=[],errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  const owner='mock-runtime', id='mock-experiment', gen=2;
  try{
    await ctx.route('**/*',async route=>{
      const r=route.request(),u=new URL(r.url()),q=u.pathname;
      if(u.origin!==origin)return route.abort();
      const reply=(v,status=200)=>route.fulfill({status,headers:{'X-Runtime-Id':owner},json:v});
      if(!q.startsWith('/api/')){
        const file=q==='/studio'?'index.html':q.slice(1);
        if(!/^(?:[\w.-]+|assets\/[\w.-]+)$/.test(file)||!fs.existsSync(path.join(assets,file)))return route.abort();
        if(q==='/studio')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(assets,file),'utf8').replace('<html lang="en">','<html lang="en" data-station="operator">')});
        return route.fulfill({path:path.join(assets,file),...(/\.m?js$/.test(q)?{contentType:'application/javascript'}:{})});
      }
      if(q==='/api/hardware/session')return reply({session_id:'mock-station',page_handoff:true});
      if(q.startsWith('/api/hardware/page/'))return name==='page-disconnected'?reply({error:'panel_release_pending'},409):reply({page:'mock-page',handoff:'mock-ticket'});
      if(q==='/api/setup'){ready=true;return reply({owner,mode:'fixture',tasks:[],profiles:{}});}
      if(q==='/api/status'){
        if(offline||preflightLost)return route.abort('connectionrefused');
        return reply({owner,generation:gen,sampled:Date.now()/1000,capabilities:{synthetic:false,busy:name==='busy',cameras:[]},
          experiment:{status:ended?'stopped':run?(active&&name==='legacy-busy'?'executing':'waiting_reset'):'idle',session_id:ended||run?id:null,attempts:run?3:0,...(name==='legacy-busy'?{}:{active_replay_id:null}),busy:active&&name==='legacy-busy'&&!ended}});
      }
      if(q==='/api/hardware/desk-operation' && r.postDataJSON()?.action==='status'){
        if(name==='desk-outage')return route.abort('connectionrefused');
        if(['no-login','bad-login'].includes(name))return reply({ok:false,error:name==='no-login'?'desk_credentials_missing':'desk_authentication_failed'});
        return reply({ok:true,state:{operating_mode:name==='programming'?'Programming':'Execution',has_control:name!=='other-holder',control_status:name==='other-holder'?'other_session':'this_session',
          start_blocker:fciChanged?'desk_fci_inactive':({'fci-off':'desk_fci_inactive',programming:'desk_execution_required',brakes:'desk_brakes_locked',recovery:'desk_recovery_pending'})[name]||null}});
      }
      if(r.method()==='POST'){
        writes.push(q);
        if(q.endsWith('/experiment/start')){run=true;if(name==='start-receipt-lost')return route.abort('connectionreset');return reply({accepted:true},202);}
        if(q.endsWith('/experiment/end')){
          assert.equal(r.postDataJSON().session_id,id);
          if(name==='legacy-busy')return reply({error:'experiment_busy'},409);
          if(name==='end-stale-session')return reply({error:'experiment_session_changed'},409);
          ended=true;if(name==='end-receipt-lost')return route.abort('connectionreset');return reply({status:'stopped'});
        }
        return reply({},400);
      }
      return reply({});
    });
    await p.goto(origin+'/studio#desk');
    const act=active?'end':'start',btn=p.locator('[data-run-action='+act+']');
    let hint,button,recovered=false;
    if(name==='runtime-offline'){
      await btn.waitFor();offline=true;
      await p.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
      await p.getByRole('heading',{name:'Experiment status unavailable'}).waitFor();
      hint=await p.locator('#task').innerText();button='absent';assert.equal(await btn.count(),0);
      offline=false;await p.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
      await p.getByRole('heading',{name:active?'Awaiting reset':'New experiment',exact:true}).waitFor();
      assert.deepEqual(writes,[]);recovered=true;
    }else{
      await btn.waitFor();
      if(!active){
        await p.locator('[data-draft=goal]').fill('Mock run');await p.locator('[data-draft=criteria]').fill('Mock receipt');
        await p.waitForFunction(()=>!document.querySelector('#start-hint').innerText.includes('Waiting for current model'));
        if(expected) await p.locator('#start-hint').filter({hasText:expected}).waitFor();
        if(canStart)await p.waitForFunction(()=>!document.querySelector('[data-run-action=start]').disabled);
        hint=await p.locator('#start-hint').innerText();
        assert.equal(await btn.isEnabled(),canStart);assert.ok(ready);
      }else{assert.ok(await btn.isEnabled());hint=await p.locator('#task-hand-status').innerText();}
      button=await btn.isEnabled()?'enabled':'disabled';
      if(button==='enabled'){
        const preflight=name==='preflight-connection-lost';
        if(preflight&&active)await p.clock.setFixedTime(new Date(Date.now()+20000));
        const lost=(active&&name==='end-receipt-lost')||(!active&&name==='start-receipt-lost');
        const stale=active&&name==='end-stale-session',race=!active&&name==='fci-changes-on-confirm';
        p.once('dialog',async d=>{if(race)fciChanged=true;if(preflight)preflightLost=true;await d.accept();});
        await btn.click();
        const legacy=active&&name==='legacy-busy';
        if(lost||stale||race||preflight||legacy){
          await p.locator('#details[open]').waitFor();hint=await p.locator('#modal-body').innerText();
          assert.match(hint,legacy?/Station busy|wait.*end/i:preflight?/Outcome unconfirmed|not sent|before send/i:lost?/Outcome unconfirmed/:stale?/experiment changed/i:/Enable FCI/);
          assert.ok(await p.locator('#modal-body a').count());
        }else await p.getByRole('heading',{name:active?'New experiment':'Awaiting reset',exact:true}).waitFor();
      }
    }
    const wanted=button==='enabled'&&name!=='preflight-connection-lost'&&(active||name!=='fci-changes-on-confirm')?['/api/hardware/experiment/'+act]:[];
    assert.deepEqual(writes,wanted);assert.deepEqual(errors,[]);
    console.log(JSON.stringify({round,name,action:act,button,writes:writes.length,hint,...(recovered?{recoveredWithoutCommand:true}:{})}));
  }finally{await ctx.close();}
}
(async()=>{const browser=await chromium.launch({args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']});try{
 for(let round=1;round<=3;round++)for(const c of con)for(const active of [false,true])await check(browser,c[0],c[1],c[2],active,round);
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
