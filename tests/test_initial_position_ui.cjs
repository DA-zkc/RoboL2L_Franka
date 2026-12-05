// Exercise the real confirmation handler without a browser or device.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(require('node:path').join(__dirname, '../robol2l_deploy/web/experiment.js'), 'utf8');
const action = source.slice(source.indexOf("  bind('exp-confirm',"), source.indexOf("  bind('exp-save-note',"));
(async () => {
  for (const [attempts, fixed, authorized] of [[0,true,true],[0,false,false],[1,true,true],[8,true,false]]) {
    const requests = [];
    const context = {
      experiment: {session_id:'test', attempts, initial_position:fixed ? {sha256:'test'} : null},
      $: () => ({value:'scene checked'}),
      bind: (_id, handler) => context.click = handler,
      request: async (route, body) => requests.push({route, body}),
    };
    vm.createContext(context);
    vm.runInContext(action, context);
    await context.click();
    assert.equal(requests.length, 1);
    assert.equal(requests[0].route, 'experiment/confirm-reset');
    assert.equal(requests[0].body.return_authorized, authorized);
  }
  console.log('4 initial-position UI authorization scenarios passed (no hardware).');
  const record = source.slice(source.indexOf("  if ($('exp-next-position-save')) bind("), source.indexOf("  bind('exp-fixed-initial-save',"));
  const posted = [], handlers = {};
  vm.runInNewContext(record, {$: () => ({}), bind: (id, fn) => handlers[id] = fn,
    request: async (route, data) => posted.push([route,JSON.parse(JSON.stringify(data))])});
  assert.deepEqual(posted, []);
  await handlers['exp-next-position-save']();
  assert.deepEqual(posted, [['experiment/capture-next-position',{confirmed:true}]]);
  console.log('One click records only the next arm start, with no other request.');
})().catch(error => {console.error(error); process.exitCode=1;});
