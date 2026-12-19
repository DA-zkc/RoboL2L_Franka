// Resolve the older HTTP response after the new session is already visible.
const assert = require('node:assert/strict'), vm = require('node:vm'), fs = require('node:fs');
const source = name => fs.readFileSync(require('node:path').join(__dirname,'../robol2l_deploy/web',name),'utf8');
const fragment = (s, start, end) => s.slice(s.indexOf(start),s.indexOf(end,s.indexOf(start)));
const pending = [], rendered = [], nodes = {};
const ctx = vm.createContext({
  experiment:{session_id:'A',status:'error'}, refreshing:false, refreshSequence:0, deskSequence:0, pollHeaders:{}, readDelay:e=>e.message, lastExperimentPoll:0,experimentReadIssue:'', deskGrantPending:false,
  $: id => nodes[id] ||= {replaceChildren(){},hidden:true}, deskBusy:()=>false,
  clearTimeout, replayTimer:null, shown:3, render(){rendered.push(ctx.experiment.session_id);},
  loadRecords(){}, renderControls(){}, request:()=>new Promise((resolve,reject)=>pending.push({resolve,reject})),
  lastDeskState:{}, deskState:{}, deskReadAt:1, deskReadError:'previous',
  deskReadPhase:'ready', deskAutoReadAttempted:true, experimentLoaded:false, experimentStatusError:false
});
vm.runInContext(fragment(source('experiment.js'),'  async function refresh(force',"  document.addEventListener('studio-panel'"), ctx);
(async()=>{
  for (const failOld of [false,true]) {
    const older=ctx.refresh(), newer=ctx.refresh(true);
    const stale=pending.shift(), fresh=pending.shift();
    fresh.resolve({session_id:failOld?'C':'B',status:'waiting_reset'}); await newer;
    failOld ? stale.reject(Error('old timeout')) : stale.resolve({session_id:'A',status:'error'});
    await older;
    assert.deepEqual(rendered,failOld?['B','C']:['B']);
    assert.equal(ctx.experimentStatusError,false);
    assert.equal(ctx.refreshing,false);
    assert.equal(ctx.lastDeskState,null);
  }
  ctx.deskState={fci:'Active'}; ctx.lastDeskState=ctx.deskState; ctx.deskReadAt=Date.now()-60000;
  ctx.deskReadPhase='ready';
  const idle=ctx.refresh(); pending.shift().resolve({session_id:'C',status:'waiting_reset'}); await idle;
  assert.equal(ctx.deskState,null); assert.equal(ctx.deskReadPhase,'expired');
  assert.equal(ctx.lastDeskState.fci,'Active');
  const sent=[];
  const panel=vm.createContext({catalogue:{tools:[{name:'get_robot_state',motion:false}]},calling:false,updateControls(){},crypto:{randomUUID:()=> 'old'},
    request:async path=>{sent.push(path);return {jobs:{}};}, refresh:async()=>{},state:null});
  vm.runInContext(fragment(source('app.js'),'async function call(','function reference('),panel);
  await assert.rejects(panel.call('get_robot_state'),/job_no_longer_current/);
  assert.deepEqual(sent,['operator/call','state']);
  assert.equal(panel.calling,false);
  console.log('Late success, late error, and missing receipt cleared without resubmission.');
})().catch(e=>{console.error(e);process.exitCode=1;});
