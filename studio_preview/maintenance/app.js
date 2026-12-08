// This client is served only by the calibration workbench. All writes remain same-origin.
'use strict';
const $=id=>document.getElementById(id), buttons=[...document.querySelectorAll('[data-op]')];
let state=null,pending=false,reading=false,rowsKey='',sessionKey='',frameBusy=false;
const connected=v=>v==='已连接'||v==='Connected',fmt=(v,n=2)=>Number.isFinite(v)?v.toFixed(n):'—';
const english=v=>typeof v==='string'&&!/[\u3400-\u9fff]/.test(v)?v:'';
function nextStep(message){
  if(!message)return '';
  if(english(message))return message;
  if(/进行中|处理中/.test(message))return 'Working. Wait for the current operation.';
  if(/静止/.test(message))return 'Keep the robot stationary and check the live reading.';
  if(/标定板|角点/.test(message))return 'Check that the board is visible, in focus and matches the board configuration.';
  if(/未连接|相机|断开/.test(message))return 'Check the camera cable and make sure only the calibration service owns the camera.';
  if(/未完成|失败|错误/.test(message))return 'Operation did not complete. Inspect the sample counts, camera connection and board coverage before retrying.';
  return '';
}
function render(){
 const s=state?.session, busy=!state||pending||state.busy, camera=connected(state?.camera),robot=connected(state?.robot);
 const wrist=Array.isArray(state?.sessions);
 $('wrist').hidden=!wrist;
 const available={new:true,reconnect:true,capture:s&&camera&&robot,validate:s?.candidate&&camera&&robot,fit:s?.fit_count>=12&&s?.diversity?.[1]>=.15,import:wrist,resume:wrist&&state.sessions.length};
 for(const b of buttons)b.disabled=busy||!available[b.dataset.op];
 $('export').hidden=!!busy||!s;
 $('status').textContent=state?(state.busy?'Working · ':'')+'Camera '+(camera?'connected':'unavailable')+' · Robot '+(robot?'connected':'unavailable')+' · '+(state.still?'stationary':'stationarity unverified'):'Service unavailable. Check the local calibration service, then retry.';
 if(!state||!camera){$('camera').hidden=true;$('camera').removeAttribute('src');}
 $('quality').textContent=state?.quality?.error?(nextStep(state.quality.error)||'Board not detected. Check the board and lighting.'):'Detected corners '+(state?.quality?.corners??'—')+' · RMS '+fmt(state?.quality?.rms,3)+' px';
 const board=state?.board_config;
 $('board').textContent=board?board.squares_x+' × '+board.squares_y+' · square '+fmt(1000*board.square_length_m,1)+' mm · marker '+fmt(1000*board.marker_length_m,1)+' mm · '+board.dictionary:'';
 $('session').textContent=s?s.id+' · '+s.status.replaceAll('_',' '):'No current session.';
 $('coverage').textContent=s?s.fit_count+' fit poses · '+s.heldout_count+' independent checks · second rotation axis '+fmt(s.diversity?.[1],3)+' rad':'Collect at least 12 fit poses with rotation about two axes.';
 const key=JSON.stringify(state?.sessions||[]);if(key!==sessionKey){sessionKey=key;const old=$('sessions').value;$('sessions').replaceChildren(...(state?.sessions||[]).map(x=>new Option(x,x)));if(state?.sessions?.includes(old))$('sessions').value=old;}
 const k=JSON.stringify([s?.id,s?.candidate_sha256,s?.rows,busy]);if(k!==rowsKey){rowsKey=k;$('rows').replaceChildren();
 for(const r of s?.rows||[]){const row=document.createElement('article'),img=new Image(),info=document.createElement('span');img.src='/sample/'+r.index;img.alt='Sample '+r.index;
 info.textContent='#'+r.index+' · '+(r.role==='fit'?'Fit':'Independent check')+' · '+r.corners+' corners · '+fmt(r.single_rms_px,3)+' px'+(r.excluded?' · Excluded':'');
 if(r.validation){const v=r.validation;info.textContent+=' · '+(!s.candidate||!r.validation_current||v.candidate_sha256!==s.candidate_sha256?'Expired check':v.passed?'Passed':'Outside tolerance')+' · '+fmt(v.prediction_rms_px)+' px / '+fmt(v.board_origin_difference_mm)+' mm / '+fmt(v.board_rotation_difference_deg)+'°';}
 row.append(img,info);if(r.role==='fit'){const b=document.createElement('button');b.textContent=r.excluded?'Include sample':'Exclude sample';b.disabled=busy;b.onclick=()=>action('exclude',{index:r.index});row.append(b);}$('rows').append(row);}}
 $('result').textContent=state?.result?JSON.stringify({candidate:state.result,baseline:state.old_comparison},(k,v)=>k==='error'&&typeof v==='string'?nextStep(v):v,2):'No candidate recorded.';
}
async function refresh(){
 if(reading||document.hidden)return;reading=true;
 try {const r=await fetch('/api/status',{cache:'no-store',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();state=await r.json();if(typeof state.busy!=='boolean')throw Error();render();const m=nextStep(state.message);if(m)$('feedback').textContent=m;}
 catch{state=null;render();}finally{reading=false;}
}
async function action(op,body={}){
 if(!state||state.busy||pending)return;
 const cautions={new:'Start a new session? The existing session will be retained.',resume:'Confirm that the board, robot base and wrist mount have not changed.',import:'Import the baseline session only if the board, base and wrist mount have not changed.',exclude:'Changing fit membership invalidates the candidate and prior validation. Continue?',reconnect:'Reconnect the maintenance camera? Confirm it is free of other owners.',capture:body.role==='fit'&&state.session?.candidate?'Adding a fit pose invalidates this candidate and prior checks. Continue?':''};
 if(cautions[op]&&!confirm(cautions[op]))return;
 pending=true;render();
 try{const r=await fetch('/api/'+op,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok)throw Error(nextStep((await r.json()).error)||'Check the session and camera before retrying.');$('feedback').textContent='Request accepted. Check the updated session below.';}
 catch(e){$('feedback').textContent=e.message;}finally{pending=false;await refresh();render();}
}
for(const b of buttons)b.onclick=()=>{const op=b.dataset.op;return action(op==='validate'?'capture':op,op==='capture'||op==='validate'?{role:op==='validate'?'heldout':'fit'}:op==='resume'?{session:$('sessions').value,confirmed:true}:op==='import'?{confirmed:true}:{});};
document.addEventListener('keydown',e=>{if(e.code==='Space'&&!e.repeat&&!e.target.closest('input,textarea,button,summary,a,select')){e.preventDefault();buttons.find(b=>b.dataset.op===(state?.session?.candidate?'validate':'capture'))?.click();}});
function frame(){if(frameBusy||document.hidden||!connected(state?.camera))return;frameBusy=true;const im=$('camera');im.onload=()=>{frameBusy=false;im.hidden=false;};im.onerror=()=>{frameBusy=false;im.hidden=true;};im.src='/frame.jpg?t='+Date.now();}
if(parent!==window && document.referrer){
 const origin=new URL(document.referrer).origin;
 if(['http://127.0.0.1:8771','http://localhost:8771'].includes(origin))
   parent.postMessage({kind:'franka-calibration-studio',version:1},origin);
}
refresh();setInterval(refresh,1000);setInterval(frame,400);
