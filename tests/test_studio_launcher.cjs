// Offline launcher UI. All requests are simulated and any write fails the test.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const els={}, nodes=id=>els[id]??={value:'',dataset:{},setAttribute(){},addEventListener(){}};
const mock=nodes('mock');mock.dataset.backend='mock';
let station={running:false,session:{},runtime:null,desk_credentials_supported:true},offline=false;
const context=vm.createContext({document:{getElementById:nodes,querySelectorAll:()=>[mock]},setInterval(){},
  fetch:async(path,options)=>{assert.equal(path,'/api/launcher/state');assert.equal(options.method,undefined);if(offline)throw Error('unavailable');return {ok:true,json:async()=>station};}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../robol2l_deploy/web/launcher.js'),'utf8'),context);
(async()=>{
  await context.refresh();
  assert.ok(els['connection-form'].open);assert.ok(els['active-session'].hidden);assert.ok(els['connect-real'].disabled);
  station={...station,running:true,session:{backend:'franky',url:'http://fixture'},runtime:{busy:false}};
  await context.refresh();assert.equal(els['connection-form'].open,false);assert.equal(els['active-session'].hidden,false);
  assert.match(els['connect-real'].textContent,/Update credentials/);assert.equal(els['open-session'].href,'http://fixture/studio');
  station.runtime.busy=true;await context.refresh();assert.ok(els['stop-session'].disabled);
  offline=true;await assert.rejects(context.refresh(),/unavailable/);
  assert.ok(els['connect-real'].disabled && els['stop-session'].disabled && mock.disabled);
  console.log('Launcher verified disconnected, connected, busy and unavailable states without device requests.');
})().catch(e=>{console.error(e);process.exitCode=1;});
