// Execute the actual browser helpers/handler with fake DOM and transport only.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname, '../robol2l_deploy/web/experiment.js'), 'utf8');
const helpers = source.slice(source.indexOf('  function releaseUnavailable()'), source.indexOf('  function renderControls()'));
const action = source.slice(source.indexOf("  bind('exp-release-gripper',"), source.indexOf("  bind('exp-start',"));

function fixture(job, overrides = {}) {
  const nodes = {}, requests = [];
  const context = {
    state: {capabilities: {faulted: true, paused: true}},
    experiment: {standalone_gripper_release_supported: true, busy: false},
    experimentLoaded: true, experimentStatusError: false, releasingGripper: false,
    unlockingJoints: false, calling: false, catalogue: {cap_running: false},
    $: id => nodes[id] ||= {textContent: ''}, updateControls() {}, renderControls() {},
    errorText_: error => error?.message || 'unknown', crypto: {randomUUID: () => 'release'},
    seen: new Set(), Date, setTimeout: resolve => resolve(),
    bind(_id, handler) { context.click = handler; },
    request: async (path, body) => {
      requests.push({path, body});
      return path === 'state' ? {capabilities: {}, jobs: {release: job}} : {id: 'release'};
    }, ...overrides
  };
  vm.createContext(context);
  vm.runInContext(helpers + action, context);
  return {context, nodes, requests};
}

(async () => {
  let f = fixture({status: 'completed', dispatch: 'sent', result: {
    ok: true, synthetic: false, execution: {diagnostics: {actual_width_mm: 79.95}}
  }});
  assert.equal(f.context.releaseUnavailable(), '', 'Software fault/pause must allow verified release');
  await f.context.click();
  assert.match(f.nodes['exp-release-result'].textContent, /松爪成功.*80.0 mm/);
  assert.deepEqual(f.requests.map(r => r.path), ['manual/release-gripper', 'state']);
  assert.equal(f.requests[0].body.confirmed, true);
  assert.equal(f.context.calling, false);

  for (const overrides of [
    {experimentLoaded: false}, {experimentStatusError: true}, {calling: true},
    {releasingGripper: true}, {experiment: {busy: true, standalone_gripper_release_supported: true}},
    {experiment: {}}, {state: {capabilities: {busy: true}}}, {catalogue: {cap_running: true}}
  ]) {
    f = fixture({}, overrides);
    assert.notEqual(f.context.releaseUnavailable(), '');
    await f.context.click();
    assert.equal(f.requests.length, 0);
  }

  f = fixture({status: 'failed', dispatch: 'not_sent', error: 'Connection to FCI refused'});
  await f.context.click();
  assert.match(f.nodes['exp-release-result'].textContent, /未发出.*Execution \/ FCI/);

  f = fixture({status: 'failed', dispatch: 'not_sent', error_details: {
    message: 'robot_not_idle', details: {robot_state: {mode_name: 'user_stopped'}}
  }});
  await f.context.click();
  assert.match(f.nodes['exp-release-result'].textContent, /user_stopped/);

  f = fixture({status: 'completed', dispatch: 'sent', result: {ok: false, error: {message: 'outcome_unknown'}}});
  await f.context.click();
  assert.match(f.nodes['exp-release-result'].textContent, /未确认成功.*outcome_unknown/);
  assert.equal(f.requests.length, 2);

  let posts = 0;
  f = fixture({}, {request: async () => { posts++; throw Error('response lost'); }});
  await f.context.click();
  assert.equal(posts, 1);
  assert.match(f.nodes['exp-release-result'].textContent, /未自动重试/);
  assert.equal(f.context.releasingGripper, false);

  f = fixture({status: 'completed', result: {ok: true, synthetic: true}});
  await f.context.click();
  assert.match(f.nodes['exp-release-result'].textContent, /非实机/);
  console.log('14 standalone release UI scenarios passed (no hardware).');
})().catch(error => { console.error(error); process.exitCode = 1; });
