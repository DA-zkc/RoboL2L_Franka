const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../robol2l_deploy/web/experiment.js'),'utf8');
(async()=>{
 const values={'exp-skills-pick':'','exp-goal':'test','exp-criteria':'test','exp-speed':'0.05','exp-reset-speed':'0.3','exp-preset-name':'saved'};
 const requests=[],handlers={};
 const context={experiment:{session_id:'prev'},$:id=>({value:values[id]}),pendingReference:null,skillSet:{},recordWanted:new Set(),selectedPreset:null,presets:[],
 bind:(id,fn)=>{handlers[id]=fn},request:async(route,body,headers)=>{requests.push({route,body,headers});return {presets:[]}},chosenLibrary:()=>'',renderPresets(){},notice(){}};
 vm.createContext(context);
 vm.runInContext(source.slice(source.indexOf("  bind('exp-start',"),source.indexOf("  bind('exp-confirm',")),context);
 vm.runInContext(source.slice(source.indexOf("  bind('exp-preset-save',"),source.indexOf('  /* ------------------------------------------------------ reference material */')),context);
 await handlers['exp-start'](); await handlers['exp-preset-save']();
 assert.equal(requests[0].headers['X-Experiment-Id'],'prev');assert.equal(requests[0].body.reset_speed_factor,.3);assert.equal(requests[0].body.speed_factor,.05);
 assert.equal(requests[1].body.reset_speed_factor,.3);assert(!('reset_speed_multiplier' in requests[0].body));
 console.log('2 direct reset speed UI scenarios passed.');
})().catch(e=>{console.error(e);process.exitCode=1});
