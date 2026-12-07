'use strict';
const $ = id => document.getElementById(id);
let state = null, catalogue = null, robotState = null, observationId = null, planHandle = null;
let launcherURL = 'http://127.0.0.1:8770', currentBackend = null, firstRefresh = true;
const handles = {}, seen = new Set();
let calling = false, polling = false, ending = false, sessionId = null;
let lastConnectionRead, lastRuntimePoll = 0, runtimePollStale = false, capPolling = false;
let finitePreview = false;
const pollHeaders = {'X-Status-Poll':'1'};
function readDelay(error) {
  return error.message === 'status_sample_busy' ? '服务正在更新状态 / Snapshot busy'
    : error.name === 'TimeoutError' ? '状态请求超时 / Status request timed out'
    : '未取得状态 / Status unavailable';
}
function sampleTime(time) {
  return time ? new Date(time).toLocaleTimeString([], {hour12:false}) : '—';
}
let sessionReady=false, catalogueLoading=false;
async function initSession() {
  const session=await request('session');
  finitePreview=session.preview_single_frame===true;
  monitorControlPage=session.monitor_control_page===true;
  launcherURL=session.launcher_url;sessionId=session.session_id;
  $('launcher-top').href=launcherURL;
  sessionReady=true;
  await pulsePage();
}
let pageLease=null, pagePulseBusy=false, pageClosed=false;
let monitorControlPage=false, pageStream=null;
async function watchPageConnection(lease) {
  pageStream?.abort();
  const controller=new AbortController();
  pageStream=controller;
  try {
    const response=await fetch('/api/hardware/page/live',{cache:'no-store',signal:controller.signal,
      headers:{'X-Control-Page':lease,'X-Runtime-Id':runtimeInstance}});
    if (!response.ok) return;
    const reader=response.body.getReader();
    while (!(await reader.read()).done) { /* Server monitors disconnect. */ }
  } catch (_) { /* A closed stream never reacquires Desk control. */ }
  finally {if(pageLease===lease && pageStream===controller)pageLease=null;}
}
function pageRequest(action, body, keepalive=false) {
  return fetch('/api/hardware/page/'+action,{method:'POST', cache:'no-store',keepalive,
    headers:{'Content-Type':'application/json','X-Console-Request':'1','X-Session-Id':sessionId||'','X-Runtime-Id':runtimeInstance},
    body:JSON.stringify(body)});
}
async function pulsePage() {
  if (!sessionReady || pageClosed || pagePulseBusy) return;
  pagePulseBusy=true;
  try {
    const response=await pageRequest(pageLease?'pulse':'open',pageLease?{page:pageLease}:{});
    if(response.headers.get('X-Runtime-Id')!==runtimeInstance){window.location.reload();return;}
    if(!response.ok){
      pageLease=null;
      const reason=(await response.json()).error;
      $('page-ownership').textContent=reason==='panel_release_pending'
        ? '正在核对前一页面的控制权释放，完成前不能接管。 / Verifying the previous release before accepting control.'
        : '正在重新建立页面连接 / Reconnecting control page';
      return;
    }
    $('page-ownership').textContent='';
    const lease=(await response.json()).page;
    if(pageClosed){await pageRequest('close',{page:lease},true);return;}
    if (monitorControlPage && pageLease!==lease) void watchPageConnection(lease);
    pageLease=lease;
  } finally {pagePulseBusy=false;}
}
window.addEventListener('pagehide',()=>{
  pageClosed=true;pageStream?.abort();
  if(pageLease)pageRequest('close',{page:pageLease},true).catch(()=>{});
  pageLease=null;
});
window.addEventListener('pageshow',()=>{pageClosed=false;pulsePage().catch(()=>{});});
setInterval(()=>pulsePage().catch(()=>{}),4000);
let modelServices = null, modelChoiceRestored = false;
let capState = null;
let runtimeInstance = null, runtimeChanged = false, displayedScope, jobGeneration = 0;
// Retain only status route names and timings in this page, never headers or payloads.
const pollFailures=[], latestPolls=new Map();
function recordPoll(path, started, response, result) {
  const ms=response?.headers.get('Server-Timing')?.match(/snapshot;dur=([0-9.]+)/)?.[1];
  const row=[new Date(performance.timeOrigin+started).toISOString(),path,result,
    Math.round(performance.now()-started)+' ms',ms===undefined?'—':ms+' ms'].join('  ');
  latestPolls.set(path,row);
  if (result!=='200') {pollFailures.push(row);if(pollFailures.length>12)pollFailures.shift();}
  $('poll-timing').textContent=[...latestPolls.values(),...pollFailures].join('\n');
}
async function request(path, body, headers = {}) {
  const tracking=body===undefined && headers['X-Status-Poll']==='1';
  const started=performance.now();
  const signal = AbortSignal.timeout(body === undefined ? 15000 : 180000);
  let response,value;
  try {
    response = await fetch('/api/hardware/'+path, body === undefined ? {signal, cache:'no-store', headers, priority:headers['X-Status-Poll']?'high':'auto'} : {
      method:'POST', signal, headers:{'Content-Type':'application/json','X-Console-Request':'1','X-Session-Id':sessionId||'', ...(pageLease?{'X-Control-Page':pageLease}:{}), ...(state?{'X-Job-Generation':String(jobGeneration)}:{}), ...(runtimeInstance ? {'X-Runtime-Id':runtimeInstance} : {}), ...headers}, body:JSON.stringify(body)});
    const instance = response.headers.get('X-Runtime-Id');
    if (instance && runtimeInstance && instance !== runtimeInstance) {
      runtimeChanged = true;
      if (!ending) { ending = true; window.location.reload(); }
      throw Error('session_changed');
    }
    if (instance) runtimeInstance = instance;
    value = await response.json();
  } catch (error) {
    if (tracking) recordPoll(path,started,response,signal.aborted?'timeout':error.name);
    if (!signal.aborted) throw error;
    const route=path.split('?')[0];
    const message=body===undefined ? '读取超时 / Read timed out · '+route :
      '请求回执超时，结果未知。请先核对记录，不会自动重发。 / Receipt timed out. Check the record before another request. · '+route;
    throw new DOMException(message,'TimeoutError');
  }
  if (tracking) recordPoll(path,started,response,String(response.status));
  if (runtimeChanged) throw Error('session_changed');
  if (path === 'state' && Number.isInteger(value.job_generation)) {
    if (value.job_generation < jobGeneration) throw Error('job_no_longer_current');
    jobGeneration = value.job_generation;
  }
  if (!response.ok) throw Object.assign(Error(value.message_zh || value.error || response.status), {serverCode: value.error});
  return value;
}
function errorText(text) {
  const rules=[
    ['manual_hand_programming', 'Programming 模式下不能用网页开合夹爪。请用腕部 Pilot-Mode 选择末端执行器，按住左键慢开、右键慢合。请勿用手硬掰夹指。 / In Programming, use the wrist Pilot-Mode button to select the hand. Hold left to open slowly or right to close slowly. Do not force the fingers apart.'],
    ['manual_hand_blocked_robot_mode_user_stopped', '机械臂报告用户停止，网页夹爪控制不可用。请在 Desk 核对停止原因。若处于 Programming，可在现场条件允许时使用腕部 Pilot 控制夹爪。 / The arm reports a user stop. Check Desk for the cause. In Programming, use the wrist Pilot when conditions permit.'],
    ['robot_not_idle', '机械臂未处于空闲状态 / Arm is not idle'],
    ['Connection to FCI refused','机器人拒绝 FCI 连接。请核对 Execution 和 FCI。控制台会自动重读。 / FCI refused. Check Execution and FCI. Readings refresh automatically.'],
    ['manual_hand_blocked_robot_mode_', '当前设备模式禁止夹爪操作 / Device mode blocks the hand command · '+String(text).split('robot_mode_').pop()],
    ['manual_hand_requires_stationary_arm','机械臂尚未确认静止 / Arm not verified stationary'],
    ['station_paused','控制台已暂停，未派发动作 / Console paused. No command sent.'],
    ['Net Exception','设备连接中断。未自动重发动作。 / Device connection lost. No motion was retried.'],
    ['NetworkException','设备连接中断。未自动重发动作。 / Device connection lost. No motion was retried.'],
    ['session_changed','连接已切换，请重新打开面板。 / Connection changed; reopen the panel.'],
    ['job_receipt_timeout','等待回执超时，执行结果尚未确认。请核对作业记录，不会重发动作。 / Receipt timed out. Check the job record; no command was resent.'],
    ['job_no_longer_current','作业回执已不在当前会话，请核对记录。不会重发动作。 / Job is no longer current. Check the record; no command was resent.'],
    ['Failed to fetch','未收到服务响应。请检查连接，涉及动作时先核对记录。 / No response from the service. Check the connection and any action receipt.'],
    ['experiment_busy','实验正在运行，结束当前操作后可调整开度。 / Experiment busy. Wait for the current operation to finish.'],
    ['station_busy','正在处理上一项操作，请稍候。 / An operation is still running.'],
    ['live_control_page_required','网页控制会话尚未就绪，正在重新连接。 / Reconnecting this control page.'],
    ['experiment_session_changed','实验已经切换。请核对当前任务后再操作。 / The experiment changed. Check the current task before acting.'],
    ['desk_recovery_changed_refresh','Desk 的恢复项已变化，本次未发送确认。 / The Desk recovery changed. No acknowledgement was sent.'],
    ['station_faulted_or_paused','当前已暂停或出现控制故障，请查看状态。 / Paused or controller fault; check status.'],
    ['gripper_sweep_collision','夹爪开合规划预测模型相交；本次未发送动作。 / Predicted geometry intersection; no command sent.'],
    ['planning_collision_predicted','路径规划预测模型相交；本次未发送动作，具体部件与模型距离见反馈。 / Predicted geometry intersection; see planning evidence.'],
    ['Collision/clearance violation at path fraction','路径规划预测模型相交；本次未发送动作。 / Predicted geometry intersection; no command sent.'],
    ['library_curve_collision','轨迹规划预测模型相交；本次未发送动作。 / Predicted trajectory intersection; no command sent.'],
    ['gripper_target_not_reached','夹爪未到达目标宽度；目标、实测值和偏差见详情。 / Gripper target not reached; see measurements.'],
    ['Provider unavailable','感知服务未连接，请查看服务状态。 / Perception service unavailable.'],
    ['IK did not reach','IK 未找到可达的关节姿态，请调整目标。 / IK could not reach the requested pose.'],
    ['tuple index out of range','没有这个编号的识别结果，请先识别目标。 / No such candidate; detect an object first.'],
    ['realtime_prerequisites_missing','实时控制环境未就绪。 / Realtime control is unavailable.']
  ];
  for(const [key,label] of rules) if(String(text).includes(key))return label;
  return /[\u4e00-\u9fff]/.test(String(text))?text:'操作未完成 / Operation failed: '+text;
}
function deviceReadLabel(connection, deskMode, now=Date.now()/1000) {
  const issue=String(connection.error || '');
  if(issue.includes('robot_not_idle')){
    const raw=connection.error_details?.details?.robot_state, age=now-raw?.timestamp_s;
    if(age>=0 && age<10) {
      if(raw.mode_name==='reflex' || raw.mode_name==='idle' && raw.has_errors===true)
        return '控制器报告错误，请查看设备与恢复 / Controller reports an error. Open Status & recovery.';
      if(raw.mode_name==='move')return '机械臂正在运动 / Arm in motion';
      if(raw.mode_name==='guiding')return '机械臂正在手动引导 / Arm in hand-guiding mode';
    }
    if(deskMode==='Programming')return 'Programming · 示教模式 / Teaching mode';
    if(age>=0 && age<10 && raw.mode_name==='user_stopped')return '设备报告用户停止，请在 Desk 核对原因 / User stop reported. Check the cause in Desk.';
    return '未取得当前空闲读数 / No current idle reading';
  }
  if(issue.includes('station_busy'))return '设备被占用，稍后自动重读 / Device busy. Retrying the read.';
  if(issue.includes('Connection to FCI refused'))return errorText(issue);
  return '设备读数暂不可用，正在重读 / Device reading unavailable. Retrying.';
}
function notice(text) { text=text?errorText(text):''; $('notice').textContent=text; $('notice').hidden=!text; }
function show(value, label='结果 / Result') {
  $('output').textContent = typeof value === 'string' ? value : JSON.stringify(value,null,2);
  $('result-kind').textContent = label;
}
function act(fn) { return async () => { try { notice(''); await fn(); } catch (error) { notice(error.message); } }; }
function displayRobot(value) {
  if (!value?.end_effector_poses) return;
  robotState = value;
  const pose = value.end_effector_poses.primary;
  $('robot-mode').textContent = value.embodiment || 'primary';
  $('tcp-value').textContent = pose.position.map(x=>Number(x).toFixed(4)).join(' · ');
  const width = value.gripper_positions?.primary;
  $('gripper-value').textContent = Number.isFinite(width) ? (width*8).toFixed(2)+' cm' : '—';
}
function acceptJob(job) {
  show(job.result || {status:job.status,error:job.error},job.operation);
  if(job.operation.startsWith('manual:')) {
    $('action-result').hidden=false;
    const result=job.result,diagnostics=result?.execution?.diagnostics;
    const isGripper = ['manual:gripper','manual:release_gripper'].includes(job.operation);
    const actual = diagnostics?.actual_width_mm, target = diagnostics?.target_width_mm;
    let message;
    if (isGripper && job.dispatch==='not_sent' && !result?.ok)
      message = '夹爪指令未发送 / Gripper command was not sent · '+errorText(job.error||result?.error?.message||job.message_zh||job.status);
    else if (isGripper && (job.status==='outcome_unknown' || diagnostics?.outcome==='unknown' || result?.error?.code==='outcome_unknown'))
      message = '夹爪指令结果未知。请先核对现场和作业记录。 / Gripper outcome unknown. Check the device and job record before another command.';
    else if (isGripper && result?.ok) message = result.synthetic ? '模拟夹爪动作完成 / Simulated gripper command completed' : '夹爪动作完成 / Gripper command completed';
    else if (result?.warning_only) message = '动作完成，见偏差 / Completed with deviation';
    else if (result?.ok) message = '移动完成 / Move completed';
    else message = errorText(result?.error_zh||result?.error?.message_zh||result?.error?.message||result?.error||job.error||'操作未完成 / Operation did not complete');
    if (isGripper && Number.isFinite(target)) message += ' · 目标 / Target '+(target/10).toFixed(2)+' cm';
    if (isGripper && Number.isFinite(actual)) {
      $('gripper-value').textContent=(actual/10).toFixed(2)+' cm';
      message += ' · 读数 / Reading '+$('gripper-value').textContent;
    }
    $('action-result').textContent = message;

    planHandle=null;return;
  }
  const reply = job.result;
  if (!reply?.handle) return;
  const op = reply.operation, value = reply.value;
  handles[op] = reply.handle;
  if (['execute_trajectory','set_gripper','open_gripper','close_gripper'].includes(op)) planHandle=null;
  if (op === 'get_robot_state') displayRobot(value);
  if (op === 'get_observation') {
    if(job.id.startsWith('startup-connect')){displayRobot(value.robot_state);return;}
    displayRobot(value.robot_state); observationId = reply.observation_id;
    planHandle=null; delete handles.segment_text; delete handles.mask_to_point_cloud; delete handles.generate_grasps;
    $('observation-value').textContent = observationId.slice(0,10);
    $('live-all').hidden=false;
    for (const img of $('cameras').querySelectorAll('img')) {
      img.src = '/api/hardware/image?observation='+encodeURIComponent(observationId)+'&camera='+encodeURIComponent(img.dataset.camera)+'&depth='+img.dataset.depth;
      img.dataset.frozen = observationId;
    }
    for (const label of $('cameras').querySelectorAll('.camera-state')) label.textContent='冻结 / Frozen · '+observationId.slice(0,8);
  }
  if (op === 'plan_motion') {
    planHandle = value.ok ? reply.handle : null;
    drawPreview(value.diagnostics?.preview_xyz || []);
    drawPreview(value.diagnostics?.preview_xyz || [],'simple-preview');
    $('plan-summary').textContent = value.ok ? ('已登记 / Registered · '+(value.diagnostics?.plan_id||'').slice(0,12)+' · '+(value.trajectory?.planner||'')+(value.diagnostics?.speed_factor!=null?` · 速度 / Speed ${value.diagnostics.speed_factor} · ${Number(value.diagnostics.duration_s).toFixed(2)} s`:'')+(value.diagnostics?.collision_checked===false?' · 未做模型碰撞检查 / Model collision unchecked':'')) : ('规划失败 / Planning failed · '+(value.error?.message_zh||value.error?.message||''));
  }
  if (['segment_text','localize_object','generate_grasps','select_grasp','estimate_geometry','mask_to_point_cloud'].includes(op)) {
    if(op==='select_grasp'&&value===null){$('perception-output').textContent='没有符合筛选条件的抓取；可选择最高得分或更换观察视角。 / No matching grasp; choose highest score or another view.';return;}
    const detail=value?.ok===false?errorText(value.error?.message_zh||value.error?.message):op==='segment_text'?`识别到 ${value.segmentations?.length||0} 个目标 / objects`:op==='generate_grasps'?`生成 ${value.grasps?.length||0} 个抓取候选 / grasps`:op==='localize_object'?`已定位 / Localized · ${JSON.stringify(value.geometry?.center||value.geometry?.pose||value.geometry)}`:'已完成 / Completed';
    $('perception-output').textContent=detail;
  }
}
async function call(operation, arguments_={}) {
  if (calling) throw Error('正在处理上一项操作 / An operation is already running');
  calling=true;updateControls();
  try {
    const id=crypto.randomUUID();
    await request('operator/call',{request_id:id,operation,arguments:arguments_});
    const deadline = Date.now() + 300000;
    while (true) {
      if (Date.now() >= deadline) throw Error('job_receipt_timeout');
      const snapshot=await request('state');state=snapshot;
      const job=snapshot.jobs[id];
      if (!job) throw Error('job_no_longer_current');
      if (!['accepted','running'].includes(job.status)) {
        seen.add(id);acceptJob(job);await loadCatalogue(false);
        if (job.status!=='completed') throw Error(job.error||job.status);
        if (job.result?.value?.ok===false)throw Error(job.result.value.error?.message_zh||job.result.value.error?.message||'操作未完成');
        return job.result;
      }
      await new Promise(resolve=>setTimeout(resolve,250));
    }
  } finally {calling=false;await refresh();}
}
function reference(operation,path=[]) {
  if (!handles[operation]) throw Error('请先调用 / First call '+operation);
  return {$ref:handles[operation],...(path.length?{path}: {})};
}
function pose() {return {position:['px','py','pz'].map(id=>Number($(id).value)),quaternion_wxyz:['qw','qx','qy','qz'].map(id=>Number($(id).value)),frame:'base'};}
function fillPose(value,offset=[0,0,0]) {
  ['px','py','pz'].forEach((id,i)=>$(id).value=(value.position[i]+offset[i]).toFixed(6));
  ['qw','qx','qy','qz'].forEach((id,i)=>$(id).value=value.quaternion_wxyz[i].toFixed(7));
}
function syncCameraPreviews() {
  const desk=!$('experiment-panel').hidden && $('studio-preview').open;
  const host=desk?$('studio-camera-slot'):$('station-camera-slot'), cameras=$('cameras');
  if(cameras.parentElement!==host)host.append(cameras);
  for(const card of cameras.children)card.hidden=desk && card.dataset.camera!==$('studio-camera-choice').value;
  for(const img of cameras.querySelectorAll('img'))img.syncPreview();
}
document.addEventListener('visibilitychange',syncCameraPreviews);
$('studio-preview').ontoggle=syncCameraPreviews;
$('studio-camera-choice').onchange=syncCameraPreviews;
function cameraPanels(names) {
  for (const old of $('cameras').querySelectorAll('img')) old.removeAttribute('src');
  $('live-all').hidden=true;$('observation-value').textContent='实时 / Live';
  $('cameras').replaceChildren();$('perception-camera').replaceChildren();
  const choice=$('studio-camera-choice'), previous=choice.value;choice.replaceChildren();
  for (const name of names) {
    choice.add(new Option(({global:'全局 / Global',wrist:'腕部 / Wrist'})[name] || name,name));
    const option=new Option(name,name);$('perception-camera').add(option);
    const card=document.createElement('article');card.className='camera-card';card.dataset.camera=name;
    const heading=document.createElement('div');heading.className='camera-heading';
    const info=state?.capabilities?.camera_configuration?.[name];
    const title=document.createElement('h3');title.textContent=name+' · '+(info?.model ? info.model+' · ' : '')+'RGB-D';
    heading.append(title);card.append(heading);
    if(info){
      const details=document.createElement('p');details.className='muted';
      details.textContent='S/N '+info.serial+' · '+info.resolution.join('×');
      if(info.calibration_status==='accepted_under_relaxed_thresholds'){
        const t=info.accepted_thresholds;
        details.textContent+=' · 标定已按放宽标准接纳 / Calibration accepted with relaxed limits: '+t.prediction_rms_px+' px / '+t.board_origin_difference_mm+' mm / '+t.board_rotation_difference_deg+'°';
      }
      card.append(details);
    }
    const grid=document.createElement('div');grid.className='camera-images';
    for (const depth of [0,1]) {
      const figure=document.createElement('figure'),img=document.createElement('img'),caption=document.createElement('figcaption');
      img.fetchPriority='low';img.dataset.camera=name;img.dataset.depth=String(depth);img.alt=name+(depth?' depth':' RGB');
      let timer;
      const visible=()=>img.isConnected && !document.hidden && !card.hidden && (!$('observe-panel').hidden || (img.closest('#studio-camera-slot') && $('studio-preview').open && !$('experiment-panel').hidden)) &&
        !img.dataset.frozen && (!depth || img.closest('details')?.open);
      const frame=()=>{
        if (!visible()) return;
        img.src='/api/hardware/stream?camera='+encodeURIComponent(name)+'&depth='+depth+
          (finitePreview?'&single=1':'')+'&t='+Date.now();
      };
      img.syncPreview=()=>{
        clearTimeout(timer);
        if (img.dataset.frozen) return;
        if (!visible()) img.removeAttribute('src');
        else if (!img.hasAttribute('src')) frame();
        else if (finitePreview && img.complete) timer=setTimeout(frame,150);
      };
      img.onload=()=>{if(visible())label.textContent='实时 / Live';clearTimeout(timer);if(finitePreview && visible())timer=setTimeout(frame,150);};
      caption.textContent=depth?'DEPTH · 0–2 m':'';figure.append(img,caption);
      if(depth){const detail=document.createElement('details'),summary=document.createElement('summary');summary.textContent='查看深度 / Depth';detail.append(summary,figure);grid.append(detail);detail.ontoggle=img.syncPreview;}else grid.append(figure);
      img.onerror=()=>{if(visible()){label.textContent='未收到相机画面，正在重读 / No camera frame yet. Retrying.';clearTimeout(timer);timer=setTimeout(frame,1800);}};
      if (!depth) img.addEventListener('click',async event=>{
        if ($('observe-panel').hidden) return;
        try {
          if (!img.dataset.frozen) throw Error('请先冻结 RGB-D / Freeze RGB-D first');
          const rect=img.getBoundingClientRect();
          const x=Math.min(img.naturalWidth-1,Math.max(0,Math.floor((event.clientX-rect.left)*img.naturalWidth/rect.width)));
          const y=Math.min(img.naturalHeight-1,Math.max(0,Math.floor((event.clientY-rect.top)*img.naturalHeight/rect.height)));
          const args={observation_id:img.dataset.frozen,camera_name:name};
          if (event.shiftKey) {const left=Math.max(0,x-5),top=Math.max(0,y-5);args.box=[left,top,Math.min(10,img.naturalWidth-left),Math.min(10,img.naturalHeight-top)];}
          else args.pixel=[x,y];
          const value=await request(event.shiftKey?'measure':'localize',args);
          $('measurement').textContent=JSON.stringify({pixel:[x,y],...value},null,2);show(value,'人工测量 / Manual measurement');
        } catch(error) {notice(error.message);}
      });
    }
    const label=document.createElement('p');label.className='camera-state';label.textContent='实时 / Live';
    card.append(grid,label);$('cameras').append(card);
  }
  choice.value=names.includes(previous)?previous:names.includes('global')?'global':names[0]||'';
  syncCameraPreviews();
  if (names.includes('global')) $('perception-camera').value='global';
}
function drawPreview(points, id='preview') {
  const area=$(id);area.replaceChildren();area.className=points.length?'':'preview-empty';
  if (!points.length) {area.textContent='尚无可用轨迹 / No available trajectory';return;}
  for (const [a,b,label] of [[0,1,'XY'],[0,2,'XZ'],[1,2,'YZ']]) {
    const canvas=document.createElement('canvas');canvas.width=320;canvas.height=220;
    const ctx=canvas.getContext('2d');ctx.fillStyle='#f7fafb';ctx.fillRect(0,0,320,220);
    ctx.font='12px system-ui';ctx.fillStyle='#617685';ctx.fillText(label+' · m',15,22);
    const xs=points.map(p=>p[a]),ys=points.map(p=>p[b]);
    const lowX=Math.min(...xs),lowY=Math.min(...ys),span=Math.max(Math.max(...xs)-lowX,Math.max(...ys)-lowY,.01);
    ctx.strokeStyle='#0b8f7f';ctx.lineWidth=2;ctx.beginPath();
    points.forEach((p,i)=>{const x=35+(p[a]-lowX)/span*155,y=185-(p[b]-lowY)/span*155;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});ctx.stroke();
    ctx.fillText('start '+points[0][a].toFixed(4)+', '+points[0][b].toFixed(4),15,208);area.append(canvas);
  }
}
function template(name) {
  const ref=(op,path=[])=>({$ref:handles[op]||'先调用 '+op+' / call first',...(path.length?{path}: {})});
  const camera=$('perception-camera').value||'global';
  const templates={get_robot_state:{},get_task_context:{},get_observation:{},
    segment_text:{camera_name:camera,text:$('query').value}, segment_points:{camera_name:camera,points_px:{$array:[[80,60]]}},
    localize_object:{query:$('query').value,camera_name:camera,target_frame:'base'},
    mask_to_point_cloud:{mask:ref('segment_text',['segmentations',0]),camera_name:camera,target_frame:'base'},
    crop_point_cloud:{point_cloud:ref('mask_to_point_cloud'),lower_xyz:[-.5,-.5,0],upper_xyz:[.5,.5,1]},
    estimate_geometry:{point_cloud:ref('mask_to_point_cloud')},
    generate_grasps:{camera_name:camera,mask:ref('segment_text',['segmentations',0]),max_candidates:5},
    select_grasp:{grasps:ref('generate_grasps'),strategy:'top_down'},
    solve_ik:{target_pose:{$pose:pose()}},plan_motion:{goal:{$pose:pose()}},
    execute_trajectory:{trajectory:ref('plan_motion',['trajectory'])},
    set_gripper:{position:.5},set_grippers:{positions:{primary:.5}},open_gripper:{},close_gripper:{},go_home:{},
    move_to_pose:{target_pose:{$pose:pose()}},
    move_to_joints:{target:ref('get_robot_state',['joint_positions','primary'])},
    plan_synchronized_motion:{targets:{primary:{$pose:pose()}}},
    move_synchronized:{targets:{primary:{$pose:pose()}}},
    step:{action:{$type:'RobotAction',arms:{primary:{$type:'ArmCommand',mode:'joint_position',
      target:ref('get_robot_state',['joint_positions','primary']),embodiment:robotState?.embodiment||state?.capabilities?.embodiment||'franka_fr3'}}}}};
  return templates[name]||{};
}
function selectTool() {
  const tool=catalogue?.tools.find(item=>item.name===$('api-tool').value);
  if (!tool) return;
  $('signature').textContent=tool.name+tool.signature;
  $('api-arguments').value=JSON.stringify(template(tool.name),null,2);
  $('api-reason').textContent=tool.supported?'参数使用 RoboL2L 公开类型 / Uses RoboL2L public types':'当前部署不支持此接口 / Unsupported by the current deployment';
  updateControls();
}
async function loadCatalogue(initial) {
  catalogue=await request('operator');
  if (initial) {
    for (const tool of catalogue.tools) $('api-tool').add(new Option(tool.name+(tool.supported?'':' · unsupported'),tool.name));
    $('api-tool').value='get_robot_state';selectTool();
    $('api-count').textContent=catalogue.tools.filter(x=>x.supported).length+' 个可用工具 / available tools';
    $('catalogue').replaceChildren();
    for (const tool of catalogue.tools) {
      const item=document.createElement('div');item.className='tool-card'+(tool.supported?'':' unavailable');
      const name=document.createElement('strong');name.textContent=tool.name;
      const label=document.createElement('span');label.textContent=tool.supported?(tool.motion?'运动 / Motion':'读取或计算 / Read or compute'):'未支持 / Unsupported';
      item.append(name,label);$('catalogue').append(item);
    }
  }
  $('references').replaceChildren();
  for (const ref of catalogue.references.slice().reverse()) {
    const div=document.createElement('div');div.className='reference';
    const title=document.createElement('span');title.textContent=ref.operation+' → '+ref.type;
    const id=document.createElement('code');id.textContent=ref.id;div.append(title,id);$('references').append(div);
  }
}
function updateControls() {
  if (!state) return;
  window.consoleDesk?.updateButtons();
  const c=state.capabilities,busy=runtimePollStale||calling||c.busy||!!catalogue?.cap_running;
  const canMove=!c.paused&&!c.faulted&&!busy;
  const blocked=busy||c.paused||c.faulted;
  $('execute').disabled=!planHandle||blocked;
  $('move-offset').disabled=blocked;
  const programming=window.consoleDesk?.current()?.operating_mode==='Programming';
  const gripperBlocked=busy || c.paused || !!(state.hand_busy ?? state.experiment_busy) || programming;
  $('gripper-mode-hint').hidden=!programming;
  $('gripper-mode-hint').textContent=programming?errorText('manual_hand_programming'):'';
  $('manual-gripper').disabled=gripperBlocked;
  document.querySelectorAll('[data-manual-width]').forEach(button=>button.disabled=gripperBlocked);
  $('preview-offset').disabled=busy;$('disconnect-top').disabled=busy;
  $('resume').disabled=runtimePollStale;
  $('disarm').hidden=!c.motion_enabled;$('disarm').disabled=busy;
  $('pause').hidden=c.paused;$('resume').hidden=!c.paused;
  document.querySelectorAll('[data-motion]').forEach(button=>button.disabled=!canMove);
  for (const id of ['state','observe','use-current','offset','ik','plan','segment','localize','project','geometry','grasps','select-grasp','perception-freeze','perceive-all','arm']) $(id).disabled=busy;
  const tool=catalogue?.tools.find(item=>item.name===$('api-tool').value);
  $('api-call').disabled=!tool?.supported||busy||(tool.motion&&!canMove);
  const task=$('cap-task').value,model=$('cap-model').value,physical=['probe','pick-place'].includes(task);
  $('cap-start').disabled=busy||c.paused||c.faulted||
    (task==='mock'&&(!c.synthetic||!c.motion_enabled))||
    ((task==='visual'||physical)&&(c.synthetic||model==='fixture'));
  $('cap-continuation').hidden=!capState?.session_id||!['waiting_operator','paused','interrupted','error'].includes(capState.status);
  $('cap-continue').disabled=busy||!capState?.presentation?.can_continue||(!c.synthetic&&model==='fixture');
  $('cap-authorization').disabled=!physical;$('cap-distance').disabled=task!=='probe';
}
async function refreshCapPanel(needLegacyBusy) {
  if (capPolling || ($('cap-panel').hidden && !needLegacyBusy)) return;
  capPolling=true;
  try {
    capState=await request('cap/state');
    if (needLegacyBusy && catalogue) catalogue.cap_running=['ready','running'].includes(capState.status);
    if (!$('cap-panel').hidden) renderCapConversation(capState,request);
    updateControls();
  } catch (error) { $('cap-read-status').textContent=readDelay(error); return; }
  finally {capPolling=false;}
  $('cap-read-status').textContent='';
}
let deviceReading=false, lastDeviceAttempt=0;
async function sampleIdleDevice() {
  if(deviceReading || document.hidden || calling || !state || (state.hand_busy ?? state.experiment_busy) || state.cap_running ||
     state.capabilities.busy || Date.now()-lastDeviceAttempt<3000)return;
  deviceReading=true;lastDeviceAttempt=Date.now();
  try {await request('device-reading');} catch (_) { /* Runtime publishes failed reads in state. */ }
  finally {deviceReading=false;}
}
async function refresh() {
  if (polling||ending) return;
  polling=true;
  try {
    let snapshot;
    try {if(!sessionReady)await initSession();snapshot=await request('state',undefined,pollHeaders);}
    catch (error) {
      runtimePollStale=true;
      $('runtime-read-status').textContent=readDelay(error)+' · 上次更新 / Last update '+sampleTime(lastRuntimePoll)+' · 设备可能仍在运动 / Motion may continue';
      updateControls();return;
    }
    if (runtimeChanged || snapshot.job_generation < jobGeneration) return;
    state=snapshot;lastRuntimePoll=Date.now();runtimePollStale=false;$('runtime-read-status').textContent='';
    if(sessionId&&state.session_id&&sessionId!==state.session_id){ending=true;window.location.assign(launcherURL);return;}
    const c=state.capabilities;
    if (catalogue && typeof snapshot.cap_running==='boolean') catalogue.cap_running=snapshot.cap_running;
    $('backend').textContent=c.synthetic?'软件模拟 / Simulation':c.robot_backend+' · FR3';
    $('backend').className='badge'+(c.synthetic?' amber':'');
    const speed=c.motion_speed;$('motion-speed').hidden=!speed;
    if(speed){
      $('motion-speed').textContent=`速度默认 ${speed.default_speed_factor} · 控制库最大系数 ${speed.max_speed_factor} / Default speed · Native maximum`;
      $('motion-speed').title='CaP 可逐次规划调整速度系数，实际值记录在规划反馈中。 / CaP may select speed per plan; accepted speed is recorded in planning feedback.';
    }
    const connection=state.connection;
    let status=c.synthetic?'模拟工作站 · 不会移动真实设备 / Simulation · No physical motion':'FR3 · '+(connection?.robot_state?'已读取状态 / State received':'正在连接 / Connecting…');
    if(!c.synthetic && connection?.status==='awaiting_read')status='等待新的机器人读数 / Awaiting a fresh robot reading';
    if(connection?.error)status=deviceReadLabel(connection,window.consoleDesk?.current()?.operating_mode);
    $('status').title=connection?.error || '';
    if(c.busy)status+=' · 正在处理 / Working…';
    if(c.paused)status+=' · 已暂停 / Paused';
    if(c.faulted)status+=' · 运动派发已闭锁 / Motion dispatch latched';
    $('status').textContent=status;
    $('policy').textContent=c.physical_session?JSON.stringify(c.physical_session,null,2):'';
    void refreshCapPanel(typeof snapshot.cap_running!=='boolean');
    if (!catalogue && !catalogueLoading) {
      catalogueLoading=true;
      loadCatalogue(true).then(updateControls).catch(error=>console.warn('Operator catalogue',error.message))
        .finally(()=>{catalogueLoading=false;});
      if(!$('cap-task').dataset.restored)$('cap-task').value=c.synthetic?'mock':'visual';
      if(c.synthetic)$('cap-model').value='fixture';
    }
    if (currentBackend===null) currentBackend=c.robot_backend||'mock';
    if (firstRefresh || displayedScope !== state.experiment_scope) {
      displayedScope = state.experiment_scope;lastConnectionRead=undefined;
      for (const key of Object.keys(handles)) delete handles[key];
      robotState = observationId = planHandle = null;
      for (const id of ['tcp-value','gripper-value','result-kind']) $(id).textContent = '—';
      $('robot-mode').textContent = '尚未读取 / Not read';
      $('output').textContent = '尚无操作 / No operation';
      $('plan-summary').textContent = '未登记计划 / No registered plan';
      drawPreview([]); drawPreview([], 'simple-preview');
      notice('');
      seen.clear();
      $('action-result').hidden = true;
      $('perception-output').textContent = '';
      $('measurement').textContent='—';
      $('overlays').replaceChildren();
      $('references').replaceChildren();
      $('observation-value').textContent = '—';
      if (currentBackend !== null) cameraPanels(c.cameras);
    }
    if(connection?.robot_state && connection.checked_at_s !== lastConnectionRead){
      displayRobot(connection.robot_state);lastConnectionRead=connection.checked_at_s;
    }
    if (firstRefresh) {Object.keys(state.jobs).filter(id=>!id.startsWith('startup-connect')||!Object.keys(state.jobs).at(-1).startsWith('startup-connect')).forEach(id=>seen.add(id));firstRefresh=false;}
    for (const job of Object.values(state.jobs)) {
      if (seen.has(job.id)||['accepted','running'].includes(job.status)) continue;
      seen.add(job.id);acceptJob(job);
    }
    if (connection?.status === 'error' || connection?.status === 'awaiting_read') {
      robotState = null; lastConnectionRead = undefined;
      $('robot-mode').textContent = '无当前读数 / No current reading';
      $('tcp-value').textContent = '—';
      const raw=connection?.error_details?.details?.robot_state;
      $('gripper-value').textContent=Number.isFinite(raw?.gripper?.width_m) &&
        Date.now()/1000-raw.timestamp_s<10 ? (raw.gripper.width_m*100).toFixed(2)+' cm' : '—';
    }
    renderEndpoint(state.last_execution);renderJobs();updateControls();
    void sampleIdleDevice();
  } finally {polling=false;}
}
function renderEndpoint(feedback) {
  const value=feedback?.accuracy;
  $('endpoint-feedback').hidden=!value&&!feedback?.error;
  if(!value){
    if(feedback?.error){
      const retryable=feedback.can_continue&&!state.capabilities.faulted;
      $('endpoint-title').textContent=retryable?'本次动作未开始 / Motion not started':'动作已停止 / Motion stopped';
      $('endpoint-summary').textContent=feedback.error_zh||feedback.error;
      $('endpoint-delta').textContent='';
      $('endpoint-next').textContent=retryable?'可以重新读取状态、重新规划后继续。 / Read the current state and replan to continue.':'没有自动恢复或继续派发。 / No automatic recovery or further dispatch.';
      $('endpoint-joints').textContent=JSON.stringify(feedback.diagnostics||{},null,2);
    }
    return;
  }
  const n=(x,d=3)=>Number(x).toFixed(d);
  $('endpoint-title').textContent=feedback.warning_only?'动作已结束 · 精度提示 / Completed · Accuracy warning':'终点偏差 / Endpoint deviation';
  $('endpoint-summary').textContent=`位置 ${n(value.position_error_mm)} mm · 姿态 ${n(value.orientation_error_deg)}° · 最大关节偏差 ${n(value.max_joint_error_deg)}° (${n(value.max_joint_error_rad,6)} rad)`;
  $('endpoint-delta').textContent='实际 − 目标 / Actual − target：'+['X','Y','Z'].map((axis,i)=>axis+' '+(value.position_delta_mm[i]>=0?'+':'')+n(value.position_delta_mm[i])+' mm').join(' · ');
  $('endpoint-next').textContent=feedback.can_continue&&!state.capabilities.faulted?'可以直接进行下一步；下一次从实际位置重新规划。 / You can continue; the next move uses the measured position.':'当前操作已停止，请查看控制器状态。 / Stopped; check controller status.';
  $('endpoint-joints').textContent=value.joint_delta_rad.map((v,i)=>`J${i+1}: ${n(v,6)} rad (${n(v*180/Math.PI)}°)`).join('\n')+'\n偏差仅作反馈，无项目精度门槛 / Measured deviations; no project accuracy gate';
}
function renderJobs() {
  $('job-list').replaceChildren();
  for (const job of Object.values(state.jobs).slice(-25).reverse()) {
    const row=document.createElement('div');row.className='job-row';
    const text=document.createElement('div'),name=document.createElement('strong'),status=document.createElement('small');
    name.textContent=job.operation;status.textContent=job.status+' · '+job.id.slice(0,8);text.append(name,status);
    const open=document.createElement('button');open.textContent='查看 / View';open.onclick=()=>show(job,job.operation);row.append(text,open);$('job-list').append(row);
  }
}
async function evidence() {
  const result=await request('evidence');$('events').textContent=JSON.stringify(result.events,null,2);
  $('artifact-list').replaceChildren();$('overlays').replaceChildren();
  for (const path of result.artifacts) {
    const link=document.createElement('a');link.href='/api/hardware/artifact?path='+encodeURIComponent(path);link.textContent=path;link.target='_blank';link.rel='noopener';$('artifact-list').append(link);
    if (path.endsWith('overlay.png')&&$('overlays').children.length<6) {
      const container=document.createElement('div'),img=document.createElement('img'),caption=document.createElement('a');img.src=link.href;img.alt='分割覆盖图 / Segmentation overlay';caption.href=link.href;caption.target='_blank';caption.rel='noopener';caption.textContent=path;container.append(img,caption);$('overlays').append(container);
    }
  }
}
async function manualAction(action, arguments_) {
  if(calling)return;
  calling=true;updateControls();notice('');$('action-result').hidden=false;
  $('action-result').textContent='正在处理 / Working…';
  let succeeded=false;
  try {
    if (action==='gripper' && window.consoleDesk) {
      // Desk may have changed since the last poll. Only read here. Runtime still enforces the native hand interlocks.
      const scope=state?.experiment_scope;
      const checked=await window.consoleDesk.read();
      if (ending || runtimeChanged || scope!==state?.experiment_scope) throw Error('session_changed');
      if ((!checked?.state?.operating_mode || !window.consoleDesk.current()) &&
          !['desk_credentials_missing','desk_operation_not_supported'].includes(checked?.error)) {
        $('action-result').textContent='夹爪指令未发送。正在等待可用的 Desk 模式读数。 / Gripper command was not sent. Waiting for a current Desk mode reading.';
        return;
      }
      if (checked?.state?.operating_mode==='Programming') {
        $('action-result').textContent='夹爪指令未发送 / Gripper command was not sent · '+errorText('manual_hand_programming');
        return;
      }
    }
    const id=crypto.randomUUID();
    await request('manual/action',{request_id:id,action,arguments:arguments_});
    const deadline = Date.now() + 300000;
    while(true){
      if (Date.now() >= deadline) throw Error('job_receipt_timeout');
      const snapshot=await request('state');state=snapshot;const job=snapshot.jobs[id];
      if(!job) throw Error('job_no_longer_current');
      if(!['accepted','running'].includes(job.status)){
        seen.add(id);acceptJob(job);succeeded=!!(job.result?.ok||job.result?.can_continue);
        if(job.status!=='completed')return; // acceptJob displayed the terminal receipt, including dispatch status.
        break;
      }
      await new Promise(resolve=>setTimeout(resolve,250));
    }
  } catch (error) {
    $('action-result').textContent=errorText(error.message);
  } finally {calling=false;await refresh();}
  if(succeeded && action!=='gripper')await call('get_robot_state'); // The hand receipt already includes its measured opening.
}
function offsetMetres(){return ['move-x','move-y','move-z'].map(id=>Number($(id).value)/1000);}
$('move-offset').onclick=act(()=>manualAction('move',{delta_m:offsetMetres()}));
function submitGripperWidth() {
  const cm=$('manual-width').valueAsNumber;
  if (!Number.isFinite(cm) || cm < 0 || cm > 8) throw Error('请输入 0–8 cm 的开度 / Enter an opening from 0 to 8 cm');
  if (!$('manual-gripper').disabled) return manualAction('gripper',{position:cm/8});
}
$('gripper-control').onsubmit=event=>{event.preventDefault();return act(submitGripperWidth)();};
for(const button of document.querySelectorAll('[data-manual-width]'))button.onclick=act(()=>{
  $('manual-width').value=button.dataset.manualWidth;
  return submitGripperWidth();
});
$('preview-offset').onclick=act(async()=>{
  const reply=await call('get_observation');fillPose(reply.value.robot_state.end_effector_poses.primary,offsetMetres());
  await call('plan_motion',{goal:{$pose:pose()}});
});
$('live-all').onclick=()=>cameraPanels(state.capabilities.cameras);
$('state').onclick=act(()=>call('get_robot_state'));
$('observe').onclick=$('perception-freeze').onclick=act(()=>call('get_observation'));
$('use-current').onclick=act(async()=>{const reply=await call('get_robot_state');fillPose(reply.value.end_effector_poses.primary);});
$('offset').onclick=act(async()=>{const reply=await call('get_robot_state');fillPose(reply.value.end_effector_poses.primary,['dx','dy','dz'].map(id=>Number($(id).value)/1000));});
$('ik').onclick=act(()=>call('solve_ik',{target_pose:{$pose:pose()}}));
$('plan').onclick=act(async()=>{planHandle=null;await call('plan_motion',{goal:{$pose:pose()}});});
$('execute').onclick=act(()=>manualAction('move',{target_pose:pose()}));
for (const [id,paused] of [['pause',true],['resume',false]]) $(id).onclick=act(async()=>{await request('pause',{paused});await refresh();});
$('arm').onclick=act(async()=>{show(await request('operator/authorize',{reason:$('authorization').value,probe_distance_m:Number($('probe-distance').value),confirmed:true}),'动作授权 / Motion authorization');await refresh();});
$('disarm').onclick=act(async()=>{await request('operator/revoke',{});await refresh();});
$('segment').onclick=act(async()=>{await call('segment_text',{camera_name:$('perception-camera').value,text:$('query').value});await evidence();});
$('localize').onclick=act(async()=>{await call('localize_object',{query:$('query').value,camera_name:$('perception-camera').value,target_frame:'base'});await evidence();});
$('perceive-all').onclick=act(async()=>{
  const camera=$('perception-camera').value;
  $('perception-output').textContent='正在冻结 RGB-D / Capturing RGB-D…';
  await call('get_observation');
  $('perception-output').textContent='SAM3 正在识别目标 / Segmenting target…';
  const segmented=await call('segment_text',{camera_name:camera,text:$('query').value});await evidence();
  if(segmented.value.segmentations.length!==1)throw Error(`识别到 ${segmented.value.segmentations.length} 个目标，请细化描述后重试。 / Ambiguous target; refine the description.`);
  $('candidate').value=0;
  const mask=reference('segment_text',['segmentations',0]);
  const cloud=await call('mask_to_point_cloud',{mask,camera_name:camera,target_frame:'base'});
  await call('estimate_geometry',{point_cloud:{$ref:cloud.handle}});
  $('perception-output').textContent='已定位，Contact-GraspNet 正在生成抓取姿态 / Located; generating grasps…';
  await call('generate_grasps',{camera_name:camera,mask,max_candidates:Number($('grasp-count').value)});await evidence();
});
$('project').onclick=act(()=>call('mask_to_point_cloud',{mask:reference('segment_text',['segmentations',Number($('candidate').value)]),camera_name:$('perception-camera').value,target_frame:'base'}));
$('geometry').onclick=act(()=>call('estimate_geometry',{point_cloud:reference('mask_to_point_cloud')}));
$('grasps').onclick=act(async()=>{await call('generate_grasps',{camera_name:$('perception-camera').value,mask:reference('segment_text',['segmentations',Number($('candidate').value)]),max_candidates:Number($('grasp-count').value)});await evidence();});
$('select-grasp').onclick=act(()=>call('select_grasp',{grasps:reference('generate_grasps'),strategy:'top_down'}));
$('api-tool').onchange=selectTool;
$('api-call').onclick=act(()=>call($('api-tool').value,JSON.parse($('api-arguments').value)));
$('cap-task').onchange=updateControls;
$('cap-model').onchange=act(async()=>{
  modelChoiceRestored=true;
  renderModelStatus();updateControls();
  await request('cap/model',{mode:$('cap-model').value});
});
$('cap-start').onclick=act(async()=>{
  const task=$('cap-task').value,body={model_mode:$('cap-model').value,task};
  if (['probe','pick-place'].includes(task)) Object.assign(body,{authorization:$('cap-authorization').value,probe_distance_m:Number($('cap-distance').value),confirmed:true});
  show(await request('cap/start',body),'CaP');await refresh();
});
$('cap-pause').onclick=act(async()=>{await request('cap/pause',{});await refresh();});
$('cap-continue').onclick=act(async()=>{
  calling=true;updateControls();
  try {
    show(await request('cap/continue',{session:capState.session_id,model_mode:$('cap-model').value,message:$('cap-message').value}),'CaP');
    $('cap-message').value='';
  } finally {calling=false;await refresh();}
});
$('cap-prepare').onclick=act(async()=>show(await request('cap/prepare',{})));
$('refresh-evidence').onclick=act(evidence);
$('disconnect-top').onclick=act(async()=>{
  ending=true;notice('正在断开 / Disconnecting…');
  try {await request('session/end',{confirmed:true});window.location.assign(launcherURL);}
  catch(error){ending=false;throw error;}
});
const studioRoutes={
  'experiment-panel':['WORKSPACE  /  实验','填写任务、核对起点，再开始本场实验。 / Prepare a task and verify its starting pose.'],
  'history-panel':['WORKSPACE  /  实验','按任务查找记录，查看版本、录像或重跑选项。 / Find a run, inspect its versions or review a replay.'],
  'recovery-panel':['STATION  /  工作站','读取设备当前状态，再选择可用操作。 / Check the current readings before taking action.'],
  'observe-panel':['STATION  /  工作站','查看腕部与全局相机，核对现场后再手动移动。 / Inspect the cameras and work area before moving.'],
  'setup-panel':['STATION  /  工作站','管理固定起点、参考资料和模型配置。 / Manage the fixed start, references and model settings.'],
  'cap-panel':['TOOLS  /  高级工具','运行独立 CaP 任务，查看模型和执行记录。 / Run a CaP task and inspect its receipts.'],
  'motion-panel':['TOOLS  /  高级工具','检查目标位姿与轨迹，再决定是否执行。 / Inspect the target pose and trajectory.'],
  'perception-panel':['TOOLS  /  高级工具','在同一帧上分割、定位并查看抓取候选。 / Inspect perception results from one observation.'],
  'api-panel':['TOOLS  /  高级工具','检查公开 API、参数与返回值。 / Inspect public API calls and results.'],
  'evidence-panel':['TOOLS  /  高级工具','核对调用结果、事件和证据文件。 / Inspect job receipts, events and artifacts.']
};
function studioMenu(open){
  document.body.classList.toggle('menu-open',open);$('studio-menu').setAttribute('aria-expanded',String(open));
}
$('studio-menu').onclick=()=>studioMenu(!document.body.classList.contains('menu-open'));
document.addEventListener('keydown',e=>{if(e.key==='Escape' && document.body.classList.contains('menu-open')){studioMenu(false);$('studio-menu').focus();}});
function openStudioPanel(id, push=false){
  if(id==='gripper-control'){
    const form=$('gripper-control');const details=form.closest('details');
    if(details){details.open=true;form.querySelector('input')?.focus();}
    return;
  }
  const target=$(id), panel=target?.closest('.page-panel') || $('experiment-panel');
  const route=panel.id, button=document.querySelector('[data-panel="'+route+'"]');
  if (!button) return;
  if(push && location.hash!=='#'+id) history.pushState(null,'','#'+id);
  document.body.classList.toggle('experiment-view',route==='experiment-panel');
  document.querySelectorAll('.page-panel').forEach(p=>p.hidden=p!==panel);
  for(const item of document.querySelectorAll('[data-panel]')){
    item.classList.toggle('active',item===button);
    if(item===button)item.setAttribute('aria-current','page');else item.removeAttribute('aria-current');
  }
  $('page-title').replaceChildren(...Array.from(button.querySelector('span').childNodes,n=>n.cloneNode(true)));
  $('studio-kicker').textContent=studioRoutes[route][0];$('studio-subtitle').textContent=studioRoutes[route][1];
  document.title=$('page-title').textContent+' · Franka Studio';
  document.querySelector('.tools-menu').open=!!button.closest('.tools-menu');
  studioMenu(false);syncCameraPreviews();
  if (route==='history-panel') $('exp-records-card').open=true;
  if (route==='evidence-panel'||route==='perception-panel')evidence().catch(e=>notice(e.message));
  if (['perception-panel','cap-panel'].includes(route))serviceStatus().catch(e=>notice(e.message));
  if(target && target!==panel){if(target.tagName==='DETAILS')target.open=true;target.scrollIntoView({block:'start'});}
  else window.scrollTo(0,0);
  if(push){$('studio-main').focus({preventScroll:true});}
  document.dispatchEvent(new CustomEvent('studio-panel',{detail:route}));
}
document.querySelectorAll('#navigation [data-panel], a[href="#recovery-panel"], a[href="#setup-panel"], a[href="#observe-panel"]').forEach(link=>{
  link.onclick=e=>{if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();openStudioPanel(link.hash.slice(1),true);};
});
window.addEventListener('hashchange',()=>openStudioPanel(location.hash.slice(1)));
function renderModelStatus(){
  if(!modelServices)return;
  const mode=$('cap-model').value;
  if(mode==='codex'){
    const c=modelServices.codex;
    $('model-status').textContent=c
      ? `Codex 额度 / Codex plan · ${c.model} · ${c.reasoning} · `+(c.ready
        ? 'ChatGPT 已登录，无需 API key / Signed in with ChatGPT · 剩余额度请在 Codex 查看 / View remaining usage in Codex'
        : (c.message_zh||c.error)+' / Codex unavailable')
      : '正在读取 Codex 登录状态 / Checking Codex login…';
  }else if(mode==='fixture'){
    $('model-status').textContent='软件测试模型，无真实模型调用或额度消耗 / Software fixture; no model usage';
  }else{
    const m=modelServices.model;
    const missing=[];
    if(!m.base_url)missing.push('API 地址 / API URL');
    if(!m.model)missing.push('模型名称 / Model name');
    if(!m.key_loaded)missing.push('服务端密钥 / Server key');
    $('model-status').textContent=missing.length
      ? `API 配置缺少：${missing.join('、')}。请打开模型 API 配置${modelServices?.codex?.ready?'，或选择使用 Codex 额度':''}。 / Missing API settings; open settings or select Codex.`
      : `API · ${m.model} · ${m.reasoning||'—'} · ${m.base_url} · 密钥已加载 / Key loaded`;
  }
}
async function serviceStatus(){
  const value=await request('services');
  modelServices=value;
  if(!modelChoiceRestored){$('cap-model').value=value.selected_model||'configured';modelChoiceRestored=true;}
  $('provider-status').textContent=Object.entries(value.perception).map(([name,entry])=>name+'：'+(entry.ready?'已加载 / Ready':'未就绪 / Unavailable')).join(' · ');
  renderModelStatus();updateControls();
}
(async()=>{
  openStudioPanel(location.hash.slice(1) || 'experiment-panel');
  await refresh().catch(error=>notice(error.message));
  setInterval(()=>{if (!document.hidden) refresh().catch(error=>notice(error.message));},1200);
})();
