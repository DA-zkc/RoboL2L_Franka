// Run the actual reset controls against fake DOM/state; no hardware or browser service.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname, '../robol2l_deploy/web/experiment.js'), 'utf8');
const controls = source.slice(source.indexOf('  function renderControls()'), source.indexOf('  // Follow the live status'));

function render(overrides = {}) {
  const nodes = {};
  const context = {
    experiment: {status: 'waiting_reset', session_id: 'mock', initial: {}, attempts: 1,
      authorized_reset_supported: true, gripper_reset_supported: true, ...overrides},
    experimentLoaded: true, experimentStatusError: false, unlockingJoints: false,
    releasingGripper: false, referenceFormBusy: false, deskState: null,
    $: id => nodes[id] ||= {querySelectorAll: () => []},
    renderRecordCameras() {}, renderSkillChoice() {}, renderPresets() {}, renderInitialPosition() {},
    renderDeskPanel() {}, renderStageFocus() {},
    assistanceRequest: () => null, deskBusy: () => false, releaseUnavailable: () => ''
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
console.log('5 reset control scenarios passed (no hardware).');
