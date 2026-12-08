// Exercise the shipped panel policy against Desk and native telemetry, without a device.
const fs=require('node:fs'), vm=require('node:vm'), path=require('node:path'), assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../robol2l_deploy/web/experiment.js'),'utf8');
const now=Date.now(), d={operating_mode:'Execution',fci:'Active',has_control:true,brake_state:'Unlocked',recovery:null};
const base={state:{capabilities:{motion_enabled:false,busy:false},connection:{status:'state_read',checked_at_s:now/1000,robot_state:{}}},
  experiment:{execution_fci_supported:true,desk_panel_supported:true},experimentStatusError:false,experimentLoaded:true,
  deskBusy:()=>false,runtimePollStale:false,calling:false,deskReading:false,unlockingJoints:false,monitorControlPage:false,pageLease:null,window:{studioLeaseReady:()=>false},
  lastExperimentPoll:now,lastRuntimePoll:now,Date:{now:()=>now}};
function policy(desk={}, changes={}, raw=null) {
  const c={...structuredClone(base.state),...(changes.state||{})};
  if(raw)c.connection={status:'error',error_details:{message:'robot_not_idle',details:{robot_state:{timestamp_s:now/1000,...raw}}}};
  return vm.runInNewContext(source.slice(source.indexOf('  function recoveryButtonState('),source.indexOf('  function renderRecoveryButtons('))+
    '\nrecoveryButtonState()', {...base,...changes,state:c,currentDeskReading:()=>desk===null?null:{...d,...desk}});
}
const allowed=(p)=>Object.keys(p.reason).filter(k=>!p.reason[k]).sort();
let checks=0;
function verify(p,...actions){assert.deepEqual(allowed(p),actions.sort());checks++;}
verify(policy(),'status','release','programming');
verify(policy({has_control:false}),'status','acquire','programming');
verify(policy({has_control:null}),'status','programming');
verify(policy({operating_mode:'Programming',fci:'Inactive'}),'status','release','execution');
verify(policy({fci:'Inactive'}),'status','release','programming','enable_fci');
assert.equal(policy({fci:'Inactive'}).execution,'enable_fci');
for(const brake_state of ['Locked','Mixed'])verify(policy({fci:'Inactive',brake_state}),'status','release','programming','unlock');
verify(policy({brake_state:'unknown'}),'status','release','programming');
verify(policy({operating_mode:'SafetyRecovery'}),'status','release');
for(const operating_mode of ['SelfTest','Undefined'])verify(policy({operating_mode}),'status','release');
for(const confirmable of [true,false]){
  const p=policy({brake_state:'Locked',recovery:{type:'SafetyError'},confirmable,recovery_view_id:'current'});
  verify(p,'status','release','programming',...(confirmable?['confirm_recovery']:[]));
}
verify(policy({recovery:{},confirmable:true,recovery_view_id:null}),'status','release','programming');
for(const [mode_name,has_errors,possible] of [
  ['reflex',false,true],['idle',true,true],['idle',false,false],['user_stopped',true,false],
  ['move',true,false],['guiding',true,false],['automatic_error_recovery',true,false],['other',true,false]
]){const p=policy({}, {}, {mode_name,has_errors});assert.equal(!p.reason.controller_recover,possible);checks++;}
for(const t of [now/1000-10,now/1000+5,null]) assert.ok(policy({}, {}, {mode_name:'reflex',has_errors:true,timestamp_s:t}).reason.controller_recover);
assert.ok(policy({recovery:{type:'SafetyError'}},{},{mode_name:'reflex',has_errors:true}).reason.controller_recover);
assert.ok(policy({brake_state:'Locked'},{},{mode_name:'move',has_errors:false}).reason.unlock);
verify(policy({}, {state:{capabilities:{faulted:true}}}),'status','programming','release');
verify(policy({}, {state:{capabilities:{motion_enabled:true}}}),'status','release');
verify(policy({has_control:false,brake_state:'Locked'}, {state:{capabilities:{motion_enabled:true}}}),'status','unlock');
verify(policy(null),'status');
verify(policy({}, {monitorControlPage:true,pageLease:null}),'status');
verify(policy(null,{deskReading:true}));
for (const override of [{calling:true},{runtimePollStale:true},{experimentLoaded:false},{experimentStatusError:true},
  {lastExperimentPoll:now-10000},{lastRuntimePoll:now-10000},{unlockingJoints:true},{deskBusy:()=>true},
  {state:{cap_running:true}},{state:{hand_busy:true}},{state:{capabilities:{busy:true}}}])verify(policy({},override));
console.log(checks+' recovery button scenarios passed, including stale, unavailable and future samples.');
const classify=source.slice(source.indexOf('  function setDeskReadIssue('),source.indexOf('  async function readDeskStatus('));
for(const [error,phase] of [
  [{message:'current_session_required'},'session'],[{serverCode:'experiment_session_changed'},'session'],
  [{serverCode:'desk_credentials_missing'},'sign-in'],[{serverCode:'desk_authentication_failed'},'sign-in'],
  [{serverCode:'station_busy'},'busy'],[{message:'Desk unreachable'},'error']
]){
  const ctx={error,deskState:{},deskReadPhase:'ready',deskReadError:''};
  vm.runInNewContext(classify+'\nsetDeskReadIssue(error)',ctx);
  assert.equal(ctx.deskReadPhase,phase); assert.equal(ctx.deskState,null);
  if(error.serverCode==='desk_authentication_failed')assert.match(ctx.deskReadError,/account or password/);
}
console.log('Desk status distinguishes account, session, busy and connection issues.');
