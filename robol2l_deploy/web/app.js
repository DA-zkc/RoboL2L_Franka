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
  return error.message === 'status_sample_busy' ? "Snapshot busy"
    : error.name === 'TimeoutError' ? "Status request timed out"
    : "Status unavailable";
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
}
let monitorControlPage=false;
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
  // A Desk status read needs current Runtime identity, never control ownership.
  const statusOnly=path==='desk-operation' && body?.action==='status' && Object.keys(body).length===1;
  try {
    response = await fetch('/api/hardware/'+path, body === undefined ? {signal, cache:'no-store', headers, priority:headers['X-Status-Poll']?'high':'auto'} : {
      method:'POST', signal, headers:{'Content-Type':'application/json','X-Console-Request':'1','X-Session-Id':sessionId||'', ...(statusOnly ? {} : window.studioControlHeaders()), ...(state?{'X-Job-Generation':String(jobGeneration)}:{}), ...(runtimeInstance ? {'X-Runtime-Id':runtimeInstance} : {}), ...headers}, body:JSON.stringify(body)});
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
    const message=body===undefined ? "Read timed out · "+route :
      "Receipt timed out. Check the record before another request. · "+route;
    throw new DOMException(message,'TimeoutError');
  }
  if (tracking) recordPoll(path,started,response,String(response.status));
  if (runtimeChanged) throw Error('session_changed');
  if (path === 'state' && Number.isInteger(value.job_generation)) {
    if (value.job_generation < jobGeneration) throw Error('job_no_longer_current');
    jobGeneration = value.job_generation;
  }
  if (!response.ok) throw Object.assign(Error(value.error || response.status), {serverCode: value.error, messageZh: value.message_zh});
  return value;
}
function errorText(text) {
  const rules=[
    ['manual_hand_programming', "In Programming, use the wrist Pilot-Mode button to select the hand. Hold left to open slowly or right to close slowly. Do not force the fingers apart."],
    ['manual_hand_blocked_robot_mode_user_stopped', "The arm reports a user stop. Check Desk for the cause. In Programming, use the wrist Pilot when conditions permit."],
    ['robot_not_idle', "Arm is not idle"],
    ['Connection to FCI refused',"FCI refused. Check Execution and FCI. Readings refresh automatically."],
    ['manual_hand_blocked_robot_mode_', "Device mode blocks the hand command · "+String(text).split('robot_mode_').pop()],
    ['manual_hand_requires_stationary_arm',"Arm not verified stationary"],
    ['station_paused',"Console paused. No command sent."],
    ['Net Exception',"Device connection lost. No motion was retried."],
    ['NetworkException',"Device connection lost. No motion was retried."],
    ['session_changed',"Connection changed; reopen the panel."],
    ['job_receipt_timeout',"Receipt timed out. Check the job record; no command was resent."],
    ['job_no_longer_current',"Job is no longer current. Check the record; no command was resent."],
    ['Failed to fetch',"No response from the service. Check the connection and any action receipt."],
    ['experiment_busy',"Experiment busy. Wait for the current operation to finish."],
    ['desk_credentials_missing','Desk sign-in required. Open Manual control and enter credentials for this session.'],
    ['station_busy',"An operation is still running."],
    ['live_control_page_required',"Reconnecting this control page."],
    ['experiment_session_changed',"The experiment changed. Check the current task before acting."],
    ['desk_recovery_changed_refresh',"The Desk recovery changed. No acknowledgement was sent."],
    ['station_faulted_or_paused',"Paused or controller fault; check status."],
    ['gripper_sweep_collision',"Predicted geometry intersection; no command sent."],
    ['planning_collision_predicted',"Predicted geometry intersection; see planning evidence."],
    ['Collision/clearance violation at path fraction',"Predicted geometry intersection; no command sent."],
    ['library_curve_collision',"Predicted trajectory intersection; no command sent."],
    ['gripper_target_not_reached',"Gripper target not reached; see measurements."],
    ['Provider unavailable',"Perception service unavailable."],
    ['IK did not reach',"IK could not reach the requested pose."],
    ['tuple index out of range',"No such candidate; detect an object first."],
    ['realtime_prerequisites_missing',"Realtime control is unavailable."]
  ];
  for(const [key,label] of rules) if(String(text).includes(key))return label;
  return String(text);
}
function deviceReadLabel(connection, deskMode, now=Date.now()/1000) {
  const issue=String(connection.error || '');
  if(issue.includes('robot_not_idle')){
    const raw=connection.error_details?.details?.robot_state, age=now-raw?.timestamp_s;
    if(age>=0 && age<10) {
      if(raw.mode_name==='reflex' || raw.mode_name==='idle' && raw.has_errors===true)
        return "Controller reports an error. Open Status & recovery.";
      if(raw.mode_name==='move')return "Arm in motion";
      if(raw.mode_name==='guiding')return "Arm in hand-guiding mode";
    }
    if(deskMode==='Programming')return "Programming · Teaching mode";
    if(age>=0 && age<10 && raw.mode_name==='user_stopped')return "User stop reported. Check the cause in Desk.";
    return "No current idle reading";
  }
  if(issue.includes('station_busy'))return "Device busy. Retrying the read.";
  if(issue.includes('Connection to FCI refused'))return errorText(issue);
  return "Device reading unavailable. Retrying.";
}
function notice(text) { text=text?errorText(text):''; $('notice').textContent=text; $('notice').hidden=!text; }
function show(value, label="Result") {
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
    const isGripper = ['manual:gripper','manual:release_gripper','manual:review-gripper','manual:review-open-gripper'].includes(job.operation);
    const actual = diagnostics?.actual_width_mm, target = diagnostics?.target_width_mm;
    let message;
    if (isGripper && job.dispatch==='not_sent' && !result?.ok)
      message = "Gripper command was not sent · "+errorText(job.error||result?.error?.message||job.status);
    else if (isGripper && (job.status==='outcome_unknown' || diagnostics?.outcome==='unknown' || result?.error?.code==='outcome_unknown'))
      message = "Gripper outcome unknown. Check the device and job record before another command.";
    else if (isGripper && result?.ok) message = result.synthetic ? "Simulated gripper command completed" : "Gripper command completed";
    else if (result?.warning_only) message = "Completed with deviation";
    else if (result?.ok) message = "Move completed";
    else message = errorText(result?.error?.message||result?.error||job.error||"Operation did not complete");
    if (isGripper && Number.isFinite(target)) message += " · Target "+(target/10).toFixed(2)+' cm';
    if (isGripper && Number.isFinite(actual)) {
      $('gripper-value').textContent=(actual/10).toFixed(2)+' cm';
      message += " · Reading "+$('gripper-value').textContent;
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
    for (const label of $('cameras').querySelectorAll('.camera-state')) label.textContent="Frozen · "+observationId.slice(0,8);
  }
  if (op === 'plan_motion') {
    planHandle = value.ok ? reply.handle : null;
    drawPreview(value.diagnostics?.preview_xyz || []);
    drawPreview(value.diagnostics?.preview_xyz || [],'simple-preview');
    $('plan-summary').textContent = value.ok ? ("Registered · "+(value.diagnostics?.plan_id||'').slice(0,12)+' · '+(value.trajectory?.planner||'')+(value.diagnostics?.speed_factor!=null?` · Speed ${value.diagnostics.speed_factor} · ${Number(value.diagnostics.duration_s).toFixed(2)} s`:'')+(value.diagnostics?.collision_checked===false?" · Model collision unchecked":'')) : ("Planning failed · "+(value.error?.message||''));
  }
  if (['segment_text','localize_object','generate_grasps','select_grasp','estimate_geometry','mask_to_point_cloud'].includes(op)) {
    if(op==='select_grasp'&&value===null){$('perception-output').textContent="No matching grasp; choose highest score or another view.";return;}
    const detail=value?.ok===false?errorText(value.error?.message):op==='segment_text'?`${value.segmentations?.length||0} objects`:op==='generate_grasps'?`${value.grasps?.length||0} grasp candidates`:op==='localize_object'?`Localized · ${JSON.stringify(value.geometry?.center||value.geometry?.pose||value.geometry)}`:"Completed";
    $('perception-output').textContent=detail;
  }
}
async function call(operation, arguments_={}) {
  if (calling) throw Error("An operation is already running");
  const motion=catalogue?.tools?.some(tool=>tool.name===operation && tool.motion);
  if(motion && !window.confirm("Run "+operation+" once? Check the target and clear the workcell before confirming."))return;
  calling=true;updateControls();
  try {
    const id=crypto.randomUUID();
    await request('operator/call',{request_id:id,operation,arguments:arguments_,...(motion?{confirmed:true}:{})});
    const deadline = Date.now() + 300000;
    while (true) {
      if (Date.now() >= deadline) throw Error('job_receipt_timeout');
      const snapshot=await request('state');state=snapshot;
      const job=snapshot.jobs[id];
      if (!job) throw Error('job_no_longer_current');
      if (!['accepted','running'].includes(job.status)) {
        seen.add(id);acceptJob(job);await loadCatalogue(false);
        if (job.status!=='completed') throw Error(job.error||job.status);
        if (job.result?.value?.ok===false)throw Error(job.result.value.error?.message||"Operation did not complete");
        return job.result;
      }
      await new Promise(resolve=>setTimeout(resolve,250));
    }
  } finally {calling=false;await refresh();}
}
function reference(operation,path=[]) {
  if (!handles[operation]) throw Error("First call "+operation);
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
  $('live-all').hidden=true;$('observation-value').textContent="Live";
  $('cameras').replaceChildren();$('perception-camera').replaceChildren();
  const choice=$('studio-camera-choice'), previous=choice.value;choice.replaceChildren();
  for (const name of names) {
    choice.add(new Option(({global:"Global",wrist:"Wrist"})[name] || name,name));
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
        details.textContent+=" · Calibration accepted with relaxed limits: "+t.prediction_rms_px+' px / '+t.board_origin_difference_mm+' mm / '+t.board_rotation_difference_deg+'°';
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
      img.onload=()=>{if(visible())label.textContent="Live";clearTimeout(timer);if(finitePreview && visible())timer=setTimeout(frame,150);};
      caption.textContent=depth?'DEPTH · 0–2 m':'';figure.append(img,caption);
      if(depth){const detail=document.createElement('details'),summary=document.createElement('summary');summary.textContent="Depth";detail.append(summary,figure);grid.append(detail);detail.ontoggle=img.syncPreview;}else grid.append(figure);
      img.onerror=()=>{if(visible()){label.textContent="No camera frame yet. Retrying.";clearTimeout(timer);timer=setTimeout(frame,1800);}};
      if (!depth) img.addEventListener('click',async event=>{
        if ($('observe-panel').hidden) return;
        try {
          if (!img.dataset.frozen) throw Error("Freeze RGB-D first");
          const rect=img.getBoundingClientRect();
          const x=Math.min(img.naturalWidth-1,Math.max(0,Math.floor((event.clientX-rect.left)*img.naturalWidth/rect.width)));
          const y=Math.min(img.naturalHeight-1,Math.max(0,Math.floor((event.clientY-rect.top)*img.naturalHeight/rect.height)));
          const args={observation_id:img.dataset.frozen,camera_name:name};
          if (event.shiftKey) {const left=Math.max(0,x-5),top=Math.max(0,y-5);args.box=[left,top,Math.min(10,img.naturalWidth-left),Math.min(10,img.naturalHeight-top)];}
          else args.pixel=[x,y];
          const value=await request(event.shiftKey?'measure':'localize',args);
          $('measurement').textContent=JSON.stringify({pixel:[x,y],...value},null,2);show(value,"Manual measurement");
        } catch(error) {notice(error.message);}
      });
    }
    const label=document.createElement('p');label.className='camera-state';label.textContent="Live";
    card.append(grid,label);$('cameras').append(card);
  }
  choice.value=names.includes(previous)?previous:names.includes('global')?'global':names[0]||'';
  syncCameraPreviews();
  if (names.includes('global')) $('perception-camera').value='global';
}
function drawPreview(points, id='preview') {
  const area=$(id);area.replaceChildren();area.className=points.length?'':'preview-empty';
  if (!points.length) {area.textContent="No available trajectory";return;}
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
  const ref=(op,path=[])=>({$ref:handles[op]||"Call first: "+op+' / call first',...(path.length?{path}: {})});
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
  $('api-reason').textContent=tool.supported?"Uses RoboL2L public types":"Unsupported by the current deployment";
  updateControls();
}
async function loadCatalogue(initial) {
  catalogue=await request('operator');
  if (initial) {
    for (const tool of catalogue.tools) $('api-tool').add(new Option(tool.name+(tool.supported?'':' · unsupported'),tool.name));
    $('api-tool').value='get_robot_state';selectTool();
    $('api-count').textContent=catalogue.tools.filter(x=>x.supported).length+" available tools";
    $('catalogue').replaceChildren();
    for (const tool of catalogue.tools) {
      const item=document.createElement('div');item.className='tool-card'+(tool.supported?'':' unavailable');
      const name=document.createElement('strong');name.textContent=tool.name;
      const label=document.createElement('span');label.textContent=tool.supported?(tool.motion?"Motion":"Read or compute"):"Unsupported";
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
  if ($('gripper-control')) {
    const programming=window.consoleDesk?.current()?.operating_mode==='Programming';
    const modeUnknown=!window.consoleDesk?.current()?.operating_mode;
    const gripperBlocked=busy || c.paused || !!(state.hand_busy ?? state.experiment_busy) || programming;
    $('gripper-mode-hint').hidden=!programming&&!modeUnknown;
    $('gripper-mode-hint').textContent=programming?errorText('manual_hand_programming'):modeUnknown?'Waiting for a verified Desk mode. If sign-in is required, open Manual control.':'';
    $('manual-gripper').disabled=gripperBlocked;
    document.querySelectorAll('[data-manual-width]').forEach(button=>button.disabled=gripperBlocked);
  }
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
  if(deviceReading || (window.consoleDesk?.checking() || window.studioManualBusy?.()) || document.hidden || calling || !state || (state.hand_busy ?? state.experiment_busy) || state.cap_running ||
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
      $('runtime-read-status').textContent=readDelay(error)+" · Last update "+sampleTime(lastRuntimePoll)+" · Motion may continue";
      updateControls();return;
    }
    if (runtimeChanged || snapshot.job_generation < jobGeneration) return;
    state=snapshot;lastRuntimePoll=Date.now();runtimePollStale=false;$('runtime-read-status').textContent='';
    if(sessionId&&state.session_id&&sessionId!==state.session_id){ending=true;window.location.assign(launcherURL);return;}
    const c=state.capabilities;
    if (catalogue && typeof snapshot.cap_running==='boolean') catalogue.cap_running=snapshot.cap_running;
    $('backend').textContent=c.synthetic?"Simulation":c.robot_backend+' · FR3';
    $('backend').className='badge'+(c.synthetic?' amber':'');
    const speed=c.motion_speed;$('motion-speed').hidden=!speed;
    if(speed){
      $('motion-speed').textContent=`Default speed ${speed.default_speed_factor} · Native maximum ${speed.max_speed_factor}`;
      $('motion-speed').title="CaP may select speed per plan; accepted speed is recorded in planning feedback.";
    }
    const connection=state.connection;
    let status=c.synthetic?"Simulation · No physical motion":'FR3 · '+(connection?.robot_state?"State received":"Connecting…");
    if(!c.synthetic && connection?.status==='awaiting_read')status="Awaiting a fresh robot reading";
    if(connection?.error)status=deviceReadLabel(connection,window.consoleDesk?.current()?.operating_mode);
    $('status').title=connection?.error || '';
    if(c.busy)status+=" · Working…";
    if(c.paused)status+=" · Paused";
    if(c.faulted)status+=" · Motion dispatch latched";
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
      $('robot-mode').textContent = "Not read";
      $('output').textContent = "No operation";
      $('plan-summary').textContent = "No registered plan";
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
      $('robot-mode').textContent = "No current reading";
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
      $('endpoint-title').textContent=retryable?"Motion not started":"Motion stopped";
      $('endpoint-summary').textContent=feedback.error;
      $('endpoint-delta').textContent='';
      $('endpoint-next').textContent=retryable?"Read the current state and replan to continue.":"No automatic recovery or further dispatch.";
      $('endpoint-joints').textContent=JSON.stringify(feedback.diagnostics||{},null,2);
    }
    return;
  }
  const n=(x,d=3)=>Number(x).toFixed(d);
  $('endpoint-title').textContent=feedback.warning_only?"Completed · Accuracy warning":"Endpoint deviation";
  $('endpoint-summary').textContent=`Position ${n(value.position_error_mm)} mm · Orientation ${n(value.orientation_error_deg)}° · Maximum joint deviation ${n(value.max_joint_error_deg)}° (${n(value.max_joint_error_rad,6)} rad)`;
  $('endpoint-delta').textContent="Actual − target："+['X','Y','Z'].map((axis,i)=>axis+' '+(value.position_delta_mm[i]>=0?'+':'')+n(value.position_delta_mm[i])+' mm').join(' · ');
  $('endpoint-next').textContent=feedback.can_continue&&!state.capabilities.faulted?"You can continue; the next move uses the measured position.":"Stopped; check controller status.";
  $('endpoint-joints').textContent=value.joint_delta_rad.map((v,i)=>`J${i+1}: ${n(v,6)} rad (${n(v*180/Math.PI)}°)`).join('\n')+"Measured deviations; no project accuracy gate";
}
function renderJobs() {
  $('job-list').replaceChildren();
  for (const job of Object.values(state.jobs).slice(-25).reverse()) {
    const row=document.createElement('div');row.className='job-row';
    const text=document.createElement('div'),name=document.createElement('strong'),status=document.createElement('small');
    name.textContent=job.operation;status.textContent=job.status+' · '+job.id.slice(0,8);text.append(name,status);
    const open=document.createElement('button');open.textContent="View";open.onclick=()=>show(job,job.operation);row.append(text,open);$('job-list').append(row);
  }
}
async function evidence() {
  const result=await request('evidence');$('events').textContent=JSON.stringify(result.events,null,2);
  $('artifact-list').replaceChildren();$('overlays').replaceChildren();
  for (const path of result.artifacts) {
    const link=document.createElement('a');link.href='/api/hardware/artifact?path='+encodeURIComponent(path);link.textContent=path;link.target='_blank';link.rel='noopener';$('artifact-list').append(link);
    if (path.endsWith('overlay.png')&&$('overlays').children.length<6) {
      const container=document.createElement('div'),img=document.createElement('img'),caption=document.createElement('a');img.src=link.href;img.alt="Segmentation overlay";caption.href=link.href;caption.target='_blank';caption.rel='noopener';caption.textContent=path;container.append(img,caption);$('overlays').append(container);
    }
  }
}
async function manualAction(action, arguments_) {
  if(calling)return;
  calling=true;updateControls();notice('');$('action-result').hidden=false;
  $('action-result').textContent="Working…";
  let succeeded=false;
  const review=window.studioReviewContext?.();
  try {
    if (action==='gripper' && !review && window.consoleDesk) {
      // Desk may have changed since the last poll. Only read here. Runtime still enforces the native hand interlocks.
      const scope=state?.experiment_scope;
      const checked=await window.consoleDesk.read();
      if (ending || runtimeChanged || scope!==state?.experiment_scope) throw Error('session_changed');
      if ((!checked?.state?.operating_mode || !window.consoleDesk.current()) &&
          !['desk_credentials_missing','desk_operation_not_supported'].includes(checked?.error)) {
        $('action-result').textContent="Gripper command was not sent. Waiting for a current Desk mode reading.";
        return;
      }
      if (checked?.state?.operating_mode==='Programming') {
        $('action-result').textContent="Gripper command was not sent · "+errorText('manual_hand_programming');
        return;
      }
    }
    const id=crypto.randomUUID();
    if(review){
      // Bind to the experiment desk that supplied the review, even on the first
      // click after navigation, before the embedded panel's next state poll.
      await window.studioSendReviewAction(action,id,review,arguments_);
    }else await request('manual/action',{request_id:id,action,arguments:arguments_});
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
  if(succeeded && !review && action!=='gripper')await call('get_robot_state'); // The hand receipt already includes its measured opening.
}
function offsetMetres(){return ['move-x','move-y','move-z'].map(id=>Number($(id).value)/1000);}
$('move-offset').onclick=act(()=>manualAction('move',{delta_m:offsetMetres()}));
function submitGripperWidth() {
  const cm=$('manual-width').valueAsNumber;
  if (!Number.isFinite(cm) || cm < 0 || cm > 8) throw Error("Enter an opening from 0 to 8 cm");
  if (!$('manual-gripper').disabled) return manualAction('gripper',{position:cm/8});
}
if ($('gripper-control')) $('gripper-control').onsubmit=event=>{event.preventDefault();return act(submitGripperWidth)();};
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
$('arm').onclick=act(async()=>{show(await request('operator/authorize',{reason:$('authorization').value,probe_distance_m:Number($('probe-distance').value),confirmed:true}),"Motion authorization");await refresh();});
$('disarm').onclick=act(async()=>{await request('operator/revoke',{});await refresh();});
$('segment').onclick=act(async()=>{await call('segment_text',{camera_name:$('perception-camera').value,text:$('query').value});await evidence();});
$('localize').onclick=act(async()=>{await call('localize_object',{query:$('query').value,camera_name:$('perception-camera').value,target_frame:'base'});await evidence();});
$('perceive-all').onclick=act(async()=>{
  const camera=$('perception-camera').value;
  $('perception-output').textContent="Capturing RGB-D…";
  await call('get_observation');
  $('perception-output').textContent="Segmenting target…";
  const segmented=await call('segment_text',{camera_name:camera,text:$('query').value});await evidence();
  if(segmented.value.segmentations.length!==1)throw Error(`Found ${segmented.value.segmentations.length} targets. Refine the description.`);
  $('candidate').value=0;
  const mask=reference('segment_text',['segmentations',0]);
  const cloud=await call('mask_to_point_cloud',{mask,camera_name:camera,target_frame:'base'});
  await call('estimate_geometry',{point_cloud:{$ref:cloud.handle}});
  $('perception-output').textContent="Located; generating grasps…";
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
  ending=true;notice("Disconnecting…");
  try {await request('session/end',{confirmed:true});window.location.assign(launcherURL);}
  catch(error){ending=false;throw error;}
});
function openStudioPanel(id){window.studioOpenTool(id);}
document.addEventListener('station-visibility',syncCameraPreviews);
document.addEventListener('studio-panel',({detail:id})=>{
  if (['evidence-panel','perception-panel'].includes(id)) evidence().catch(e=>notice(e.message));
  if (['perception-panel','cap-panel'].includes(id)) serviceStatus().catch(e=>notice(e.message));
});
function renderModelStatus(){
  if(!modelServices)return;
  const mode=$('cap-model').value;
  if(mode==='codex'){
    const c=modelServices.codex;
    $('model-status').textContent=c
      ? `Codex plan · ${c.model} · ${c.reasoning} · `+(c.ready
        ? "Signed in with ChatGPT · View remaining usage in Codex"
        : (c.error)+' / Codex unavailable')
      : "Checking Codex login…";
  }else if(mode==='fixture'){
    $('model-status').textContent="Software fixture; no model usage";
  }else{
    const m=modelServices.model;
    const missing=[];
    if(!m.base_url)missing.push("API URL");
    if(!m.model)missing.push("Model name");
    if(!m.key_loaded)missing.push("Server key");
    $('model-status').textContent=missing.length
      ? `Missing ${missing.join(", ")}. Open model settings.`
      : `API · ${m.model} · ${m.reasoning||'—'} · ${m.base_url} · Key loaded`;
  }
}
async function serviceStatus(){
  const value=await request('services');
  modelServices=value;
  if(!modelChoiceRestored){$('cap-model').value=value.selected_model||'configured';modelChoiceRestored=true;}
  $('provider-status').textContent=Object.entries(value.perception).map(([name,entry])=>name+'：'+(entry.ready?"Ready":"Unavailable")).join(' · ');
  renderModelStatus();updateControls();
}
(async()=>{

  await refresh().catch(error=>notice(error.message));
  setInterval(()=>{if (!document.hidden && !$('station-widgets').hidden) refresh().catch(error=>notice(error.message));},1200);
})();
