// Run the actual reset controls against fake DOM/state; no hardware or browser service.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname, '../robol2l_deploy/web/experiment.js'), 'utf8');
const controls = source.slice(source.indexOf('  function renderControls()'), source.indexOf('  // Follow the live status'));

function render(overrides = {}, runtime = {}) {
  const nodes = Object.fromEntries(['exp-goal','exp-criteria','exp-speed','exp-reset-speed'].map((id,i)=>[id,{value:['task','criterion','.05','.3'][i]}]));
  const context = {
    experiment: {status: 'waiting_reset', session_id: 'mock', initial: {}, attempts: 1,
      authorized_reset_supported: true, gripper_reset_supported: true, ...overrides},
    experimentLoaded: true, experimentStatusError: false, unlockingJoints: false,
    releasingGripper: false, referenceFormBusy: false, deskState: null,
    $: id => nodes[id] ||= {querySelectorAll: () => []},
    renderRecordCameras() {}, renderSkillChoice() {}, renderPresets() {}, renderInitialPosition() {},
    renderRecoveryButtons() {}, renderDeskPanel() {}, renderStageFocus() {}, currentDeskReading: () => null,
    assistanceRequest: () => null, deskBusy: () => false, releaseUnavailable: () => '',
    runtimePollStale: false, calling: false, state: {capabilities: {motion_enabled: false}},
    sampleTime: () => '', lastExperimentPoll: 0, ...runtime
  };
  vm.createContext(context);
  vm.runInContext(controls + '\nrenderControls();', context);
  return nodes;
}

let nodes = render();
assert.equal(nodes['exp-confirm'].disabled, false);
assert.equal(nodes['exp-return'].disabled, false);
assert.match(nodes['exp-confirm'].textContent, /机械臂和夹爪/);
assert.match(nodes['exp-confirm'].textContent, /arm & gripper/);

nodes = render({gripper_reset_supported: undefined});
assert.equal(nodes['exp-confirm'].disabled, true);
assert.equal(nodes['exp-return'].disabled, true);
assert.match(nodes['exp-confirm'].textContent, /Reload backend/);

nodes = render({attempts: 0});
assert.match(nodes['exp-confirm'].textContent, /Confirm initial scene/);
assert.equal(nodes['exp-confirm'].disabled, false);

nodes = render({attempts: 0, initial_position: {sha256: 'fixed'}});
assert.match(nodes['exp-confirm'].textContent, /fixed start/);
assert.match(nodes['exp-confirm'].textContent, /reset gripper/);
assert.match(nodes['exp-confirm'].textContent, /moves/);

nodes = render({busy: true});
assert.equal(nodes['exp-confirm'].disabled, true);
assert.equal(nodes['exp-return'].disabled, true);
nodes = render({initial:null,record_schema:2,initial_position:{sha256:'frozen'}});
assert.equal(nodes['exp-confirm'].disabled,false);
assert.equal(nodes['exp-return'].disabled,false);
nodes = render({status:'completed',start_returns_before_capture:true,initial_position_config:{required:true,configured:true,reference:{}}});
assert.equal(nodes['exp-start'].disabled,true);
assert.match(nodes['exp-fixed-initial-status'].textContent,/gripper opening/);
assert.equal(nodes['exp-start-blocker'].hidden,false);
assert.match(nodes['exp-start-blocker'].textContent,/Cannot start/);
assert.equal(nodes['exp-start-config'].hidden,false);
nodes = render({status:'completed',start_returns_before_capture:true,initial_position_config:{required:true,configured:true,reference:{timestamp_s:1,sha256:'saved',gripper_positions:{primary:1}}}});
assert.equal(nodes['exp-start'].disabled,false);
assert.equal(nodes['exp-start-blocker'].hidden,true);
assert.equal(nodes['exp-start-config'].hidden,true);
console.log('8 reset control scenarios passed (no hardware).');

const setup = {status:'idle', initial_position_config:{configured:true,reference:{sha256:'fixed', timestamp_s:1, gripper_positions:{primary:1}}},
  next_experiment_initial_position:{configured:false,reference:null}};
nodes = render(setup);
assert.equal(nodes['exp-next-position-save'].hidden,false);
assert.equal(nodes['exp-next-position-save'].disabled,false);
assert.match(nodes['exp-next-position'].textContent,/uses the fixed start/);
nodes = render({...setup,next_experiment_initial_position:{configured:true,reference:{sha256:'0123456789abcdef'}}});
assert.match(nodes['exp-next-position'].textContent,/One-time start.*0123456789ab$/);
for (const status of ['executing','waiting_reset','paused','error','interrupted']) {
  nodes = render({...setup,status});
  assert.equal(nodes['exp-next-position-save'].hidden,true);
  assert.equal(nodes['exp-next-position-save'].disabled,true);
}
for (const runtime of [{experimentLoaded:false},{experimentStatusError:true},{referenceFormBusy:true},
    {runtimePollStale:true},{state:null},{state:{capabilities:{motion_enabled:true}}},
    {state:{capabilities:{motion_enabled:false,faulted:true}}}]) {
  assert.equal(render(setup,runtime)['exp-next-position-save'].disabled,true);
}
assert.equal(render({...setup,next_experiment_initial_position:null})['exp-next-position-save'].hidden,true);
console.log('One-time start defaults, saved status and capture guards passed (no hardware).');

for(const [blocker,age,blocked] of [['desk_fci_inactive',0,true],[null,0,false],['desk_fci_inactive',15000,false]]){
  const row=render(setup,{deskState:{start_blocker:blocker},deskReadAt:Date.now()-age});
  assert.equal(row['exp-start'].disabled,blocked);
}
