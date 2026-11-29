'use strict';
const $=id=>document.getElementById(id);let pending=false, initialized=false;
function setPasswordVisible(visible){
  $('desk-password').type=visible?'text':'password';
  $('desk-password-toggle').textContent=visible?'隐藏密码 / Hide password':'显示密码 / Show password';
  $('desk-password-toggle').setAttribute('aria-pressed',String(visible));
}
$('desk-password-toggle').onclick=()=>setPasswordVisible($('desk-password').type==='password');
function errorText(message){
  if(message.includes('station_busy')||message.includes('cap_session_busy'))return '机械臂正在处理操作，请完成后再切换。 / Finish the current operation before switching.';
  if(message.includes('Address already in use')||message.includes('runtime_still_closing'))return '设备正在断开，请稍后点击连接。 / Devices are closing; connect again shortly.';
  if(message.includes('Failed to fetch'))return '连接服务未启动。请运行 scripts/start-studio.sh。 / Start scripts/start-studio.sh.';
  if(message.includes('desk_credentials_required'))return '请输入 Desk 账号和密码。 / Enter your Desk username and password.';
  if(message.includes('desk_credentials_update_failed_reload_runtime'))return '运行服务尚不支持凭据更新或正在忙；请在操作结束后重载服务，再提交。 / Runtime cannot accept credentials; reload it when idle, then submit again.';
  return message;
}
async function request(path,body){const response=await fetch('/api/launcher/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Console-Request':'1'},body:JSON.stringify(body)});const value=await response.json();if(!response.ok)throw Error(value.error||response.status);return value;}
function notice(text){$('notice').hidden=!text;$('notice').textContent=text;}
async function refresh(){
  const state=await request('state'),mock=state.session.backend==='mock';
  $('active-session').hidden=!state.running;
  $('session-title').textContent=mock?'当前为软件模拟 / Software simulation':(state.session.backend||'')+' · 真机面板 / Physical controls';
  $('session-detail').textContent=mock?'这里的状态和图像是模拟数据。点击上方“连接真机”即可切回机械臂。 / Click Connect FR3 above to use your real robot.':state.runtime?.closed?'正在断开 / Disconnecting…':state.runtime?.busy?'正在处理 / Working…':'可以打开面板，或直接选择另一个控制库。 / Open controls or select another library.';
  $('open-session').href=(state.session.url||'')+'/hardware';
  const busy=!!state.runtime?.busy||!!state.runtime?.cap_running;
  $('stop-session').disabled=pending||busy;
  $('desk-username').disabled=pending||busy;$('desk-password').disabled=pending||busy;$('desk-password-toggle').disabled=pending||busy;
  $('desk-credentials-status').textContent=state.desk_credentials_supported?'':'首页服务需要重启才能接收账号密码。请先结束当前实验，再重启首页服务。 / Restart the launcher after ending the current experiment to enable credential entry.';
  $('connect-real').disabled=pending||busy||!state.desk_credentials_supported;$('backend-choice').disabled=pending||busy;
  for(const button of document.querySelectorAll('[data-backend]'))button.disabled=pending||busy;
  if(!initialized&&state.session.backend&&!mock){$('backend-choice').value=state.session.backend;initialized=true;}
  return state;
}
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
  notice(backend==='mock'?'正在打开软件模拟 / Opening simulation…':'正在连接并设置 Desk 凭据… / Connecting and configuring Desk credentials…');
  try{
    const current=await refresh();
    if(backend!=='mock'&&!current.desk_credentials_supported)throw Error('desk_credentials_update_failed_reload_runtime');
    const state=await request('connect',body);
    window.location.assign(state.session.url+'/hardware');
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
$('stop-session').onclick=async()=>{pending=true;notice('正在断开 / Disconnecting…');try{await refresh();await request('stop',{confirmed:true});notice('已断开，可重新连接。 / Disconnected; ready to connect.');}catch(error){notice(errorText(error.message));}finally{pending=false;await refresh();}};
refresh().catch(error=>notice(errorText(error.message)));setInterval(()=>{if(!pending)refresh().catch(error=>notice(errorText(error.message)));},2500);
