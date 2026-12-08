// Exercise the shipped form bindings without opening a device connection.
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const assert = require('node:assert/strict');
const asset = name => fs.readFileSync(path.join(__dirname, '../robol2l_deploy/web', name), 'utf8');
const html = asset('index.html'), js = asset('app.js');
assert.ok(html.indexOf('id="gripper-control"') < html.indexOf('<section class="page-panel"'));
const input = {value: '', get valueAsNumber() {return this.value === '' ? NaN : Number(this.value);}};
const elements = {'manual-width': input, 'manual-gripper': {}, 'gripper-control': {},
                  'gripper-read': {}, 'action-result': {}, 'gripper-value': {textContent:'7.98 cm'}};
const buttons = ['8','0'].map(manualWidth => ({dataset:{manualWidth}})), sent = [];
const ctx = {document:{querySelectorAll:()=>buttons}, $:id=>elements[id], act:f=>f,
             call:async op=>assert.equal(op,'get_robot_state'),
             manualAction:(action,args)=>sent.push([action,args.position])};
vm.runInNewContext(js.slice(js.indexOf('function submitGripperWidth'),js.indexOf("$('preview-offset').onclick")),ctx);
const send = () => elements['gripper-control'].onsubmit({preventDefault(){}});
assert.equal(sent.length,0);
for (const bad of ['','NaN','-0.1','8.01']) {input.value=bad;assert.throws(send,/0 to 8 cm/);}
input.value='3.5';send();
buttons.forEach(b=>b.onclick());
elements['manual-gripper'].disabled=true;send();
assert.deepEqual(sent,[['gripper',3.5/8],['gripper',1],['gripper',0]]);
console.log('Global gripper form, decimal cm, presets, invalid values and disabled dispatch passed.');

const display = {}, ui = vm.createContext({$:id=>display[id] ||= {}, show(){}, notice(){}, planHandle:null});
vm.runInContext(js.slice(js.indexOf('function errorText('),js.indexOf('function notice(')) +
                js.slice(js.indexOf('function acceptJob('),js.indexOf('async function call(')), ui);
ui.acceptJob({operation:'manual:gripper', result:{ok:true, execution:{diagnostics:{target_width_mm:35,actual_width_mm:34.8}}}});
assert.match(display['action-result'].textContent,/3\.50 cm.*3\.48 cm/);
assert.equal(display['gripper-value'].textContent,'3.48 cm');
ui.acceptJob({operation:'manual:review-gripper', result:{ok:true, synthetic:true}});
assert.match(display['action-result'].textContent,/Simulated/);
assert.doesNotMatch(display['action-result'].textContent,/undefined|NaN|target reached/i);
ui.acceptJob({operation:'manual:gripper', status:'failed', dispatch:'not_sent', error:'Net Exception'});
assert.match(display['action-result'].textContent,/not sent.*No motion was retried/);
ui.acceptJob({operation:'manual:gripper', status:'failed', dispatch:'not_sent', error:'manual_hand_blocked_robot_mode_user_stopped'});
assert.match(display['action-result'].textContent,/not sent.*user stop.*In Programming/i);
assert.doesNotMatch(display['action-result'].textContent,/Operation failed|device fault/i);
assert.equal(ui.errorText('safety_interlock: robot_not_idle'),'Arm is not idle');
ui.acceptJob({operation:'manual:gripper', status:'completed', dispatch:'sent', result:{ok:false,execution:{diagnostics:{outcome:'unknown'}}}});
assert.match(display['action-result'].textContent,/outcome unknown/i);
ui.acceptJob({operation:'manual:gripper',status:'completed',dispatch:'not_sent',result:{ok:false,error:{message:'preflight failed'}}});
assert.match(display['action-result'].textContent,/not sent.*preflight failed/);

const sample=(mode,age=1,errors=false)=>({error:'safety_interlock: robot_not_idle',
  error_details:{details:{robot_state:{mode_name:mode,has_errors:errors,timestamp_s:100-age}}}});
assert.match(ui.deviceReadLabel(sample('reflex'),'Programming',100),/Controller reports an error/);
assert.match(ui.deviceReadLabel(sample('user_stopped'),'Execution',100),/User stop reported/);
assert.match(ui.deviceReadLabel(sample('move'),'Execution',100),/Arm in motion/);
assert.doesNotMatch(ui.deviceReadLabel(sample('reflex',11),'Execution',100),/Controller reports an error/);
assert.match(ui.deviceReadLabel({error:'station_busy'},null),/Device busy/);
assert.doesNotMatch(ui.deviceReadLabel({error:'missing telemetry'},null),/Controller fault|Operation failed/);
