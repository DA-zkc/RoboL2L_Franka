// Offline browser checks of production UI functions. All network requests denied.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(root + '/robol2l_deploy/web/experiment.js', 'utf8');
const part = (a,b) => source.slice(source.indexOf(a), source.indexOf(b, source.indexOf(a)));
(async () => {
  const browser = await chromium.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:900}});
    await page.route('**/*', route => route.abort());
    const html = fs.readFileSync(root + '/robol2l_deploy/web/index.html','utf8')
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,'').replace(/<link[^>]*rel="stylesheet"[^>]*>/g,'');
    await page.setContent(html);
    await page.addStyleTag({content:fs.readFileSync(root + '/robol2l_deploy/web/style.css','utf8')});
    await page.addScriptTag({content:`
      const $ = id => document.getElementById(id);
      const el = (tag, cls='', text='') => { const e=document.createElement(tag);e.className=cls;e.textContent=text;return e; };
      const fold = (host,label,value) => host.append(el('pre','',JSON.stringify(value)));
      const feedbackBody = (host,value) => {host.textContent=JSON.stringify(value);return host;};
      const errorText_ = value => value.message;
      const faultText = value => JSON.stringify(value);
      let experiment={status:'completed',session_id:'live',attempts:1,synthetic:true,operator_summary:'saved',versions:[]};
      let jumpTo=null, replaySubmitting=false, pendingReference=null, referenceFormBusy=false;
      let requests=[], notices=[], handlers={}, rejectSummary=false, experimentLoaded=true, experimentStatusError=false;
      const bind=(id,fn) => {handlers[id]=fn;$(id).onclick=fn;};
      const request=async (route,body) => {if(rejectSummary && route==="experiment/summary") throw Error("save failed"); requests.push({route,body});return {records:[]};};
      const notice=text => notices.push(text);
      const renderControls=()=>{}, renderSkillChoice=()=>{}, renderPresets=()=>{}, refresh=async()=>{};
      const render=()=>{}, loadRecords=async()=>{}, locked=()=>false;
      const readZipEntries=()=>[{name:'guide.md'}];
      const TEXT_SUFFIX=/\\.md$/i;
      window.confirm=()=>true;
    ` + part('  const VERDICTS =', '  function renderInitial()')
      + part('  function renderStageFocus()', '  function render()')
      + part('  async function addReferenceFiles(', '  async function uploadPendingReference()')
      + part('  const RECORD_STATUS =', '  async function loadRecords()')});
    const result = await page.evaluate(async () => {
      $('experiment-panel').hidden=false;
      const p = (id,counted) => ({program_id:id,counted,source:'result = '+JSON.stringify(id),reason:id,status:'finished',feedback:{calls:[]}});
      experiment.versions=[{version:'v00',program_id:'c002',status:'finished',outcome:'task_complete',programs:[p('c001',false),p('c002',true)],feedback:{calls:[]},source:'result=2'}];
      renderVersions(); renderBudget(); renderExperimentExtras();
      const programCount=document.querySelectorAll('.exp-program').length;
      const budget=$('exp-budget-note').textContent;
      $('exp-summary').value='unsaved typing'; renderExperimentExtras();
      const draft=$('exp-summary').value;
      $('exp-goal').value='repeat task'; $('exp-criteria').value='same criteria';
      $('exp-summary').focus();
      rejectSummary=true;
      let error;
      try {await handlers['exp-summary-save']();} catch(e) {error=e.message;}
      const failed={error,hidden:$('exp-summary-card').hidden,draft:$('exp-summary').value,disabled:$('exp-summary-save').disabled,focus:document.activeElement.id};
      rejectSummary=false;
      await handlers['exp-summary-save']();
      renderExperimentExtras(); renderStageFocus(); // next status poll
      const saved={hidden:$('exp-summary-card').hidden,banner:!$('exp-summary-status').hidden,focus:document.activeElement.id,
        active:$('exp-start-card').getAttribute('aria-current'),goal:$('exp-goal').value,criteria:$('exp-criteria').value,routes:requests.map(r=>r.route)};

      await replayVersion({preventDefault(){},stopPropagation(){},currentTarget:{disabled:false}},experiment.versions[0],'history',{attempts:3},true);
      await handlers['exp-retry-review']();
      await addReferenceFiles([new File(['# A'],'a.md')]);
      await addReferenceFiles([new File(['# B'],'b.md')]);
      const files=pendingReference.files.map(f=>f.name);
      await addReferenceFiles([new File(['duplicate'],'a.md')]);
      const afterDuplicate=pendingReference.files.map(f=>f.name);
      recordRows=[{session_id:'history',directory:'/mock/history',status:'completed',goal:'old goal',operator_summary:'needle',versions:1,attempts:1,tags:[],record_summary:{programs:2,success_versions:['v00'],references:{status:'unknown',names:[]}}}];
      $('exp-records-search').value='needle'; renderRecords();
      const matched=document.querySelectorAll('.exp-record-row').length;
      recordPicked.add('history');
      if(document.querySelector('.exp-record-row .chat-tag.error'))throw Error('An unconfirmed outcome was shown as a fault');
      $('exp-records-search').value='does not exist'; renderRecords();
      const excluded=document.querySelectorAll('.exp-record-row').length;
      if (recordPicked.size || !$('exp-records-delete').disabled || !$('exp-records-all').disabled) throw Error('Filtered-out selections remained actionable');
      experiment={...experiment,session_id:'another',operator_summary:''}; renderExperimentExtras();
      const newSession=[$('exp-summary-card').hidden,$('exp-summary-status').hidden,$('exp-summary').value];
      return {failed,saved,newSession,programCount,budget,draft,files,afterDuplicate,notices,requests,matched,excluded};
    });
    assert.equal(result.programCount,2);
    assert.match(result.budget,/1\/8 attempts · 2 programs · 1 successful versions · Software fixture/);
    assert.equal(result.draft,'unsaved typing');
    assert.deepEqual(result.failed,{error:'save failed',hidden:false,draft:'unsaved typing',disabled:false,focus:'exp-summary'});
    assert.deepEqual(result.saved,{hidden:true,banner:true,focus:'exp-goal',active:'step',goal:'repeat task',criteria:'same criteria',routes:['experiment/summary']});
    assert.deepEqual(result.newSession,[false,true,'']);
    assert.deepEqual(result.files,['a.md','b.md']);
    assert.deepEqual(result.afterDuplicate,['a.md','b.md']);
    assert(result.notices.some(n=>/Duplicate/.test(n)));
    assert.equal(result.requests[0].route,'experiment/summary');
    assert.equal(result.requests[0].body.summary,'unsaved typing');
    assert.equal(result.requests[1].body.session_id,'history');
    assert.equal(result.requests[1].body.expected_attempt,3);
    assert.equal(result.requests[1].body.record_global,true);
    assert.equal(result.requests[2].route,'experiment/retry-review');
    assert.equal(result.matched,1);assert.equal(result.excluded,0);
    await page.screenshot({path:'/tmp/franka-port-ui.png',fullPage:true});
    const retry = await page.evaluate(async () => {
      experiment={status:'error',busy:false,session_id:'same',attempts:1,versions:[],error_category:'model_request',model_retry_supported:true,
        model_failure:{phase:'review',version:'v00',program_id:'c001',status:'failed',code:'agent_request_timeout',elapsed_s:300,request_id:'opaque'}};
      renderExperimentExtras();
      const label=$('exp-retry-model').textContent;
      await handlers['exp-retry-model']();
      experiment.model_failure.phase='generate'; renderExperimentExtras();
      const gen=$('exp-retry-model').textContent;
      experiment.initialization_retry_available=true; experiment.initialization_retry_count=2;
      renderExperimentExtras(); await handlers['exp-retry-init']();
      experiment.status='stopped'; experiment.model_retry_supported=false;
      renderExperimentExtras();
      return {label,gen,terminalFailureHidden:$('exp-model-failure').hidden,requests:requests.slice(-2)};
    });
    assert.equal(retry.terminalFailureHidden,true);
    assert.match(retry.label,/^Retry original review \(no motion\)$/); assert.match(retry.gen,/^Retry generation and continue \(may move\)$/);
    assert.deepEqual(retry.requests[0],{route:'experiment/retry-model',body:{session_id:'same',expected_attempt:1,request_id:'opaque'}});
    assert.deepEqual(retry.requests[1],{route:'experiment/retry-initialization',body:{session_id:'same',confirmed:true,expected_retries:2}});
    console.log('Offline UI scenarios passed: programs, budget, summary retry and next experiment preparation, replay, review retry, batch references, duplicate rejection, archive search.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
