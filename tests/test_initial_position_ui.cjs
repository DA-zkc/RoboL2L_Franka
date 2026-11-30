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
})().catch(error => {console.error(error); process.exitCode=1;});
