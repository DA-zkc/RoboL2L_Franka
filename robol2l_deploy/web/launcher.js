'use strict';
const $=id=>document.getElementById(id);let pending=false, initialized=false, lastRunning=null, lastState=null, stateRead=null;
function setPasswordVisible(visible){
  $('desk-password').type=visible?'text':'password';
  $('desk-password-toggle').textContent=visible?'Hide password':'Show password';
  $('desk-password-toggle').setAttribute('aria-pressed',String(visible));
}
$('desk-password-toggle').onclick=()=>setPasswordVisible($('desk-password').type==='password');
function errorText(message){
  if(['station_busy','cap_session_busy','experiment_busy'].some(code=>message.includes(code)))return 'Finish the current operation before switching.';
  if(message.includes('Address already in use')||message.includes('runtime_still_closing'))return 'Devices are closing; connect again shortly.';
  if(message.includes('Failed to fetch'))return 'No response from the launcher. Check the workstation service.';
  if(message.includes('desk_credentials_required'))return 'Enter your Desk username and password.';
  if(message.includes('desk_credentials_update_failed_reload_runtime'))return 'Runtime cannot accept credentials; reload it when idle, then submit again.';
  return message + '. Check the station connection and the latest receipt before retrying.';
}
async function request(path,body){const response=await fetch('/api/launcher/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Console-Request':'1'},body:JSON.stringify(body)});const value=await response.json();if(!response.ok)throw Error(value.error||response.status);return value;}
function notice(text){$('notice').hidden=!text;$('notice').textContent=text;}
async function refresh(){
  stateRead ??=request('state').finally(()=>{stateRead=null;});
  let state;
  try {state=await stateRead;}
  catch(error){
    lastState=null;renderConnect();$('stop-session').disabled=true;
    for(const b of document.querySelectorAll('[data-backend]'))b.disabled=true;
    $('session-detail').textContent='Waiting for service status. Disconnection is unconfirmed.';
    throw error;
  }
  const mock=state.session.backend==='mock';
  lastState=state;
  if(lastRunning!==state.running){$('connection-form').open=!state.running;lastRunning=state.running;}
  $('active-session').hidden=!state.running;
  $('session-title').textContent=mock?'Software simulation':(state.session.backend||'')+' · Physical controls';
  $('session-detail').textContent=mock?'To connect the robot, open Connection settings.':!state.runtime?'Process started. Waiting for status.':state.runtime.closed?'Disconnecting…':state.runtime?.busy?'Working…':'The physical Runtime is connected. Open Studio to work with the robot.';
  $('open-session').href=(state.session.url||'')+'/studio';
  const busy=!!(state.running && !state.runtime)||!!state.runtime?.busy||!!state.runtime?.cap_running||!!state.runtime?.experiment_busy;
  $('stop-session').disabled=pending||busy;
  $('desk-username').disabled=pending||busy;$('desk-password').disabled=pending||busy;$('desk-password-toggle').disabled=pending||busy;
  $('desk-credentials-status').textContent=state.desk_credentials_supported?'':'Restart the launcher after ending the current experiment to enable credential entry.';
  $('backend-choice').disabled=pending||busy;
  for(const button of document.querySelectorAll('[data-backend]'))button.disabled=pending||busy;
  if(!initialized&&state.session.backend&&!mock){$('backend-choice').value=state.session.backend;initialized=true;}
  renderConnect();return state;
}
function renderConnect(){
  const state=lastState, chosen=$('backend-choice').value;
  $('connect-real').disabled=!state || pending || $('backend-choice').disabled || !state.desk_credentials_supported ||
    !$('desk-username').value.trim() || !$('desk-password').value;
  $('connect-real').textContent=state?.running && state.session.backend===chosen ? 'Update credentials & open' :
    state?.running ? 'Switch library & open' : 'Connect FR3';
}
for(const id of ['desk-username','desk-password','backend-choice']) $(id).addEventListener('input',renderConnect);
async function connect(backend){
  if(pending)return;
  const body={backend};
  if(backend!=='mock'){
    const username=$('desk-username').value.trim(),password=$('desk-password').value;
    if(!username||!password){notice(errorText('desk_credentials_required'));return;}
    body.desk_credentials={username,password};
  }
  setPasswordVisible(false);
  pending=true;
  notice(backend==='mock'?'Opening simulation…':'Connecting and configuring Desk credentials…');
  try{
    const current=await refresh();
    if(backend!=='mock'&&!current.desk_credentials_supported)throw Error('desk_credentials_update_failed_reload_runtime');
    const state=await request('connect',body);
    window.location.assign(state.session.url+'/studio');
  }catch(error){notice(errorText(error.message));}
  finally{
    $('desk-password').value='';
    setPasswordVisible(false);
    delete body.desk_credentials;
    pending=false;await refresh();
  }
}
$('connect-real').onclick=()=>connect($('backend-choice').value);
for(const button of document.querySelectorAll('[data-backend]'))button.onclick=()=>connect(button.dataset.backend);
$('stop-session').onclick=async()=>{pending=true;notice('Disconnecting…');try{await refresh();await request('stop',{confirmed:true});notice('Disconnected; ready to connect.');}catch(error){notice(errorText(error.message));}finally{pending=false;await refresh();}};
refresh().catch(error=>notice(errorText(error.message)));setInterval(()=>{if(!pending)refresh().catch(error=>notice(errorText(error.message)));},2500);
