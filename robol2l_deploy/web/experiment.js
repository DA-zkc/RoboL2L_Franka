'use strict';
/* Single-task physical experiment console.
 *
 * The flow diagram is the panel's instrument: it draws the approved experiment
 * graph once and then only toggles classes, so polling never relayouts. The
 * human gate in this graph is physical reset only - the operator confirms that
 * props/gripper and device are safe, then authorizes Runtime return before writing against
 * the fresh observation. There is no human code gate. */
(() => {
  const R = window.capRender;
  const el = R.el, fold = R.fold, errorText_ = R.errorText, feedbackBody = R.feedbackBody;
  const NS = 'http://www.w3.org/2000/svg';
  let experiment = {status: 'idle', attempts: 0}, settings = null;
  let experimentLoaded = false, experimentStatusError = false;
  let referenceFormBusy = false;
  let apiTestBusy = false;
  let replaySubmitting = false;
  let refreshSequence = 0, deskSequence = 0, lastExperimentPoll = 0, experimentReadIssue = '';
  let refreshing = false, draft = null, jumpTo = null;

  /* ---------------------------------------------------------------- flow graph */
  /* Prologue runs once; the cycle repeats for every version v00..v07. */
  const PROLOGUE = ['START', 'SETUP', 'CLICK', 'SNAP'];
  const CYCLE = ['RESET', 'CONFIRM', 'RETURN', 'OBSERVE', 'PLAN', 'CODE', 'GATE',
                 'RUN', 'RESULT', 'POST', 'SUCCESS', 'BUDGET', 'NEXT'];
  const NODES = {
    START:   {cx: 46, cy: 33, w: 72, h: 30, shape: 'pill', kind: 'terminal', one: '开始 / Start'},
    SETUP:   {x: 100, y: 14, w: 146, h: 38, kind: 'human', zh: '布置初始场景与任务', en: 'Prepare scene & task'},
    CLICK:   {x: 262, y: 14, w: 146, h: 38, kind: 'human', zh: '点击「开始实验」', en: 'Start the experiment'},
    SNAP:    {x: 424, y: 14, w: 172, h: 38, kind: 'machine', zh: '冻结任务初始状态', en: 'Freeze initial state'},
    RESET:   {x: 132, y: 104, w: 196, h: 42, kind: 'human', zh: '整理道具并检查安全', en: 'Prepare props & safety'},
    CONFIRM: {cx: 230, cy: 196, w: 168, h: 58, shape: 'diamond', kind: 'human', zh: '人工授权复位？', en: 'Return authorized?'},
    WAIT:    {x: 415, y: 175, w: 170, h: 42, kind: 'human', zh: '等待人工处理，不派发', en: 'Waiting — no dispatch'},
    RETURN:  {x: 132, y: 248, w: 196, h: 42, kind: 'machine', zh: '臂爪复位并核验', en: 'Arm/gripper reset & verify'},
    OBSERVE: {x: 415, y: 248, w: 196, h: 42, kind: 'machine', zh: '读取复位后的新观测', en: 'Fresh observation'},
    PLAN:    {x: 132, y: 316, w: 196, h: 42, kind: 'machine', zh: 'Agent 分析任务与反馈', en: 'Agent analyses feedback'},
    CODE:    {x: 132, y: 384, w: 196, h: 42, kind: 'machine', zh: 'PRE-A → 写程序 → PRE-B', en: 'Write this version'},
    GATE:    {cx: 230, cy: 478, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '机器检查通过？', en: 'Machine check passed?'},
    RUN:     {x: 132, y: 530, w: 196, h: 42, kind: 'machine', zh: 'Runtime 授权并执行', en: 'Authorize & execute'},
    RESULT:  {x: 132, y: 598, w: 196, h: 42, kind: 'machine', zh: '核对执行结果·故障优先', en: 'Check result; faults first'},
    POST:    {x: 132, y: 666, w: 196, h: 42, kind: 'machine', zh: 'Agent 记录 POST', en: 'Agent records POST'},
    SUCCESS: {cx: 230, cy: 760, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '任务完成？', en: 'Task complete?'},
    BUDGET:  {cx: 230, cy: 854, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '已执行 8 版？', en: 'Eight versions used?'},
    SKIP_RESET: {x: 415, y: 316, w: 170, h: 42, kind: 'machine', zh: '无运动：跳过复位', en: 'No motion: skip reset'},
    NEXT:    {x: 132, y: 906, w: 196, h: 42, kind: 'machine', zh: '推进下一版，留存证据', en: 'Next version, keep evidence'},
    DONE:    {x: 415, y: 800, w: 170, h: 42, kind: 'machine', zh: '归档实验结果', en: 'Archive results'},
    END:     {cx: 500, cy: 900, w: 84, h: 30, shape: 'pill', kind: 'terminal', one: '结束 / End'}
  };
  // Group adjacent recorded events into readable stages; event IDs stay intact.
  const FLOW_STAGES = [
    {id:'setup', nodes:['START','SETUP','CLICK'], zh:'布置场景与任务', en:'Prepare scene & task', kind:'human'},
    {id:'capture', nodes:['SNAP'], zh:'记录初始状态', en:'Capture initial state', kind:'machine'},
    {id:'authorize', nodes:['RESET','CONFIRM','WAIT'], zh:'检查安全 · 授权复位', en:'Safety check & authorize reset', kind:'human'},
    {id:'return', nodes:['RETURN'], zh:'臂爪复位并核验', en:'Reset arm & gripper · verify', kind:'machine'},
    {id:'observe', nodes:['OBSERVE','SKIP_RESET'], zh:'读取新观测', en:'Read fresh observation', kind:'machine'},
    {id:'generate', nodes:['PLAN','CODE'], zh:'Agent 分析并写程序', en:'Analyse & write program', kind:'machine'},
    {id:'check', nodes:['GATE'], zh:'机器检查', en:'Validate · revise if rejected', kind:'machine'},
    {id:'execute', nodes:['RUN'], zh:'Runtime 执行', en:'Execute the checked program', kind:'machine'},
    {id:'review', nodes:['RESULT','POST','SUCCESS'], zh:'保存反馈 · 评估结果', en:'Save feedback & assess outcome', kind:'machine'},
    {id:'next', nodes:['BUDGET','NEXT'], zh:'未完成？进入下一版', en:'Next version · up to eight', kind:'machine'},
    {id:'done', nodes:['DONE','END'], zh:'归档实验结果', en:'Archive results', kind:'terminal'}
  ];

  const make = (tag, attrs, text) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const nodeElements = {}, edgeElements = {};

  function buildFlow() {
    const root = make('svg', {viewBox:'0 0 360 590', xmlns:NS});
    FLOW_STAGES.forEach((step, i) => {
      const y = 10 + i * 50;
      if (i) {
        const edge = make('g');
        edge.append(make('path', {class:'exp-edge', d:`M180,${y-11} V${y-5}`}),
          make('polygon', {class:'exp-edge-head', points:`180,${y} 176,${y-6} 184,${y-6}`}));
        edgeElements[step.id] = edge;
        root.append(edge);
      }
      const group = make('g', {class:`exp-node k-${step.kind}`, 'data-stage':step.id});
      group.append(make('title', {}, step.nodes.map(id => NODES[id].zh || NODES[id].one).join(' → ')),
        make('rect', {class:'exp-shape', x:44, y, width:272, height:39, rx:10}),
        make('text', {class:'exp-stage-number', x:60, y:y+25}, String(i+1).padStart(2,'0')),
        make('text', {class:'exp-label', x:196, y:y+17, 'text-anchor':'middle'}, step.zh),
        make('text', {class:'exp-label-en', x:196, y:y+31, 'text-anchor':'middle'}, step.en));
      nodeElements[step.id] = group;
      root.append(group);
    });
    // Explicit branches: validation retries, next attempt, and completed outcome.
    root.append(make('path', {class:'exp-edge exp-loop', d:'M44,329 H30 V279 H40'}),
      make('polygon', {class:'exp-edge-head', points:'44,279 38,275 38,283'}),
      make('path', {class:'exp-edge exp-loop', d:'M44,479 H16 V129 H40'}),
      make('polygon', {class:'exp-edge-head', points:'44,129 38,125 38,133'}),
      make('path', {class:'exp-edge exp-loop', d:'M316,379 H334 V279 H320'}),
      make('polygon', {class:'exp-edge-head', points:'316,279 322,275 322,283'}),
      make('path', {class:'exp-edge exp-loop', d:'M316,429 H344 V529 H320'}),
      make('polygon', {class:'exp-edge-head', points:'316,529 322,525 322,533'}),
      make('text', {class:'exp-branch-label', x:16, y:570}, '无动作且实测未变化，可跳过复位'),
      make('text', {class:'exp-branch-en', x:16, y:585}, 'Reset may be skipped after verified no-motion.'));
    $('exp-flow').replaceChildren(root);
  }

  /* Status → where we are in the graph. `through` is how far the current pass got. */
  const STAGE = {
    idle:             {node: 'SETUP', actor: 'idle'},
    capturing:        {node: 'SNAP', actor: 'machine'},
    waiting_reset:    {node: 'CONFIRM', actor: 'human'},
    retrying:         {node: 'SKIP_RESET', actor: 'machine'},
    returning:        {node: 'RETURN', actor: 'machine'},
    observing:        {node: 'OBSERVE', actor: 'machine'},
    generating:       {node: 'CODE', actor: 'machine'},
    executing:        {node: 'RUN', actor: 'machine'},
    feedback:         {node: 'RESULT', actor: 'machine'},
    handling_fault:   {node: 'RESULT', actor: 'machine'},
    reviewing:        {node: 'POST', actor: 'machine'},
    paused:           {node: 'WAIT', actor: 'human', stop: true},
    interrupted:      {node: 'WAIT', actor: 'human', stop: true},
    waiting_operator: {node: 'WAIT', actor: 'human', stop: true},
    error:            {node: 'WAIT', actor: 'error', stop: true},
    completed:        {node: 'END', actor: 'done', through: ['SUCCESS'], extra: ['DONE']},
    exhausted:        {node: 'END', actor: 'done', through: ['BUDGET'], extra: ['DONE']},
    stopped:          {node: 'END', actor: 'done'}
  };
  const TITLES = {
    idle: ['填写任务，布置好场景再开始', 'Describe the task, prepare the scene, then start.'],
    capturing: ['正在冻结初始状态', 'Freezing the initial state. No motion is sent.'],
    waiting_reset: ['轮到你：检查安全并授权臂爪复位', 'Prepare props and clear held objects/contact, then authorize arm and gripper reset.'],
    retrying: ['本版尚未计次，使用原观测继续修改程序', 'This version is uncounted; repair using the original observation.'],
    returning: ['正在恢复机械臂初始位置和夹爪初始开度', 'Restoring the recorded initial arm position and gripper opening.'],
    observing: ['正在读取复位后的新观测', 'Reading a fresh observation of the scene you just confirmed.'],
    generating: ['Agent 正在写这一版程序', 'The agent is analysing and writing this version. Machine checks run before dispatch.'],
    executing: ['Runtime 正在执行这一版', 'The runtime is executing this version.'],
    handling_fault: ['本轮已失败：优先处理设备，控制器故障先切 Programming', 'Attempt failed: device recovery first; switch controller faults to Programming.'],
    feedback: ['正在保存执行结果与证据', 'Saving results, trajectory and images.'],
    reviewing: ['Agent 正在分析执行结果', 'The agent is reading the feedback and fresh images.'],
    paused: ['已暂停派发，等你确认后继续', 'Dispatch is paused. Pause is not an emergency stop. Confirm a reset to continue.'],
    interrupted: ['进程重启过，需重新检查并确认', 'The process restarted. Nothing was replayed — inspect the device, then confirm a reset.'],
    waiting_operator: ['需要你处理后才能继续', 'The agent asked for help, or the run stopped. Resolve it, then confirm a reset.'],
    error: ['出错了，等你处理', 'The experiment stopped on an error. Nothing is dispatched until you confirm a reset.'],
    completed: ['Agent 已结束实验 / Agent ended the experiment', '结束不等于任务成功；请查看结果依据。 / Ending does not imply success; inspect the outcome evidence.'],
    exhausted: ['八版额度已用完', 'All eight versions have been executed. A ninth is never dispatched.'],
    stopped: ['实验已由你结束', 'You ended this experiment.']
  };
  const ACTORS = {idle: '尚未开始 / Not started', human: '轮到你 / Your turn',
    machine: '机器在做 / Machine working', done: '已结束 / Finished', error: '需要处理 / Needs attention'};

  /* The server records every node the run passes through, including PLAN, GATE,
     SUCCESS, BUDGET, NEXT and DONE, which have no status of their own. The panel
     replays that list one node at a time so the path lights up in order instead
     of jumping; the timestamps shown are the recorded ones, not the replay's. */
  const TRAIL_DEPTH = 4;
  const REPLAY_MS = 260;
  let shown = 0, replayTimer = null;

  // Keep the original diagram; display same-version repairs at its existing code node.
  function steps() { return (experiment.steps || []).map(step => step.node === 'REPAIR' ? {...step, node:'CODE'} : step); }

  function pumpReplay() {
    if (replayTimer) return;
    if (shown >= steps().length) return;
    replayTimer = setTimeout(() => {
      replayTimer = null;
      // Catch up fast when far behind (a reload), step by step when live.
      const behind = steps().length - shown;
      shown += behind > 12 ? behind - 6 : 1;
      render();
      pumpReplay();
    }, REPLAY_MS);
  }

  function trailNodes() {
    const list = steps().slice(0, shown).reverse(), seen = [];
    for (const item of list) {
      if (seen.length && seen[seen.length - 1].node === item.node) continue;
      seen.push(item);
      if (seen.length > TRAIL_DEPTH + 1) break;
    }
    return seen;
  }

  function renderTrailStrip(trail) {
    const host = $('exp-flow-trail');
    if (!host) return;
    host.replaceChildren();
    const catching = shown < steps().length;
    if (trail.length < 2) {
      host.append(el('span', 'exp-trail-hint', '流程推进后这里按顺序显示经过的步骤 / Steps appear here in order as the run advances'));
      return;
    }
    trail.forEach((item, index) => {
      if (index) host.append(el('span', 'exp-trail-sep', '←'));
      const node = NODES[item.node] || {};
      const chip = el('span', 'exp-trail-chip', node.one || node.zh || item.node);
      chip.dataset.depth = String(index);
      chip.dataset.kind = node.kind || 'machine';
      chip.title = (node.en || '') + ' · ' + new Date((item.time || 0) * 1000).toLocaleTimeString();
      host.append(chip);
    });
    if (catching) host.append(el('span', 'exp-trail-catching',
      `回放中 ${shown}/${steps().length} / replaying`));
  }

  function renderFlow() {
    let stage = STAGE[experiment.status] || STAGE.idle;
    if (experiment.status === 'error' && experiment.error_category === 'model_request') {
      const node = {generate:'CODE', review:'POST'}[experiment.model_failure?.phase];
      if (node) stage = {...stage, node};
    }
    const list = steps();
    if (shown > list.length) shown = list.length;
    const caught = shown >= list.length;
    const trail = trailNodes();
    // While replaying, the lit node is the one being replayed; once caught up it
    // is wherever the run actually rests.
    const current = caught ? stage.node : (trail[0] ? trail[0].node : stage.node);
    const done = new Set();
    for (const item of list.slice(0, shown)) done.add(item.node);
    if (!list.length) {
      // Nothing recorded yet: fall back to the prologue position.
      for (const id of PROLOGUE) { if (id === stage.node) break; done.add(id); }
    }
    done.delete(current);
    const depth = new Map();
    trail.slice(1).forEach((item, i) => {
      if (item.node !== current && !depth.has(item.node)) depth.set(item.node, i + 1);
    });
    for (const step of FLOW_STAGES) {
      const group = nodeElements[step.id];
      const active = step.nodes.includes(current);
      const visited = step.nodes.some(id => done.has(id));
      const recent = step.nodes.map(id => depth.get(id)).filter(value => value !== undefined);
      group.classList.toggle('is-active', active);
      group.classList.toggle('is-done', !active && visited);
      group.classList.toggle('k-stop', active && Boolean(stage.stop) && caught);
      if (!active && recent.length) group.dataset.trail = String(Math.min(...recent));
      else delete group.dataset.trail;
      if (active) group.setAttribute('aria-current', 'step'); else group.removeAttribute('aria-current');
      const edge = edgeElements[step.id];
      if (edge) {
        edge.classList.toggle('is-active', active);
        edge.classList.toggle('is-done', !active && visited);
        edge.querySelector('.exp-edge-head').classList.toggle('is-active', active);
      }
    }
    renderTrailStrip(trail);
    pumpReplay();
    return Object.assign({}, stage, {node: current});
  }

  /* ------------------------------------------------------------------ readouts */
  /* A version is green only when the agent's review judged the TASK complete.
     `feedback.ok` only means the Python program did not raise: a program can run
     cleanly and move nothing, so colouring by it reads as success when it is not. */
  const VERDICTS = {
    ok:       ['AI 报告成功 / AI reported success', '有明确成功声明与依据；未经独立物理验证 / Explicit success and evidence; not independently verified'],
    unverified: ['结果未确认 / Outcome unknown', '只有结束信号，没有明确成功声明与依据 / End signal without explicit success and evidence'],
    failed:   ['未完成 / Not complete', '程序结束但任务未完成 / Program finished, task did not'],
    crashed:  ['程序报错 / Program error', '程序抛出异常 / The program raised'],
    blocked:  ['需人工处理 / Blocked', 'Agent 请求人工协助 / The agent asked for help'],
    pending:  ['待复盘 / Awaiting review', '已执行，等待 Agent 判定 / Executed, awaiting the verdict'],
    running:  ['执行中 / Running', '正在执行 / Executing now'],
    empty:    ['尚未执行 / Not executed', '']
  };

  function verdict(version) {
    if (!version) return 'empty';
    if (version.status !== 'finished') return 'running';
    if (version.outcome === 'execution_failed') return 'failed';
    if (version.outcome === 'task_complete') return 'ok';
    if (version.outcome === 'completion_unverified') return 'unverified';
    if (version.outcome === 'blocked') return 'blocked';
    if (!version.outcome) return (version.feedback || {}).ok === false ? 'crashed' : 'pending';
    return (version.feedback || {}).ok === false ? 'crashed' : 'failed';
  }

  function renderBudget() {
    const slots = $('exp-budget'), versions = experiment.versions || [];
    slots.replaceChildren();
    for (let i = 0; i < 8; i += 1) {
      const version = versions[i], id = 'v' + String(i).padStart(2, '0');
      const fill = verdict(version);
      const slot = el('button', 'exp-slot', id);
      slot.type = 'button';
      slot.dataset.fill = fill;
      slot.dataset.jump = version ? 'yes' : 'no';
      slot.disabled = !version;
      slot.title = id + '：' + VERDICTS[fill][0] + (VERDICTS[fill][1] ? ' — ' + VERDICTS[fill][1] : '');
      if (version) slot.onclick = () => { jumpTo = id; render(); };
      slots.append(slot);
    }
    const used = experiment.attempts || 0;
    const programs = versions.reduce((n, v) => n + (v.programs || [v]).length, 0);
    const won = versions.filter(v => verdict(v) === 'ok').length;
    $('exp-budget-note').textContent = experiment.session_id
      ? `已计次 ${used} / 8 · ${programs} 份程序 / programs · 成功 ${won} 版 · ${experiment.synthetic ? 'Mock 软件验证 / Synthetic' : '实机 / Physical'}`
      : '八个版本 v00–v07 / Eight versions v00–v07';
  }

  const RECORDS = [['pre_a', 'PRE-A · 根因与改动 / Root cause & change'],
                   ['pre_b', 'PRE-B · 预测与风险 / Predictions & risks'],
                   ['post', 'POST · 结果分析 / Outcome analysis']];

  const REPLAY_STATUS = {
    returning:'正在复位 / Resetting', observing:'正在观测 / Observing', executing:'正在执行 / Running',
    finished:'程序执行完毕 / Program finished', execution_failed:'执行失败 / Execution failed',
    reset_failed:'复位失败 / Reset failed', paused:'已暂停 / Paused', interrupted:'已中断 / Interrupted',
    error:'出错 / Error'
  };

  async function replayVersion(event, entry, sessionId, record = experiment, recordGlobal = false) {
    event.preventDefault();
    event.stopPropagation();
    if (event.currentTarget.disabled || replaySubmitting) return;
    const body = {session_id:sessionId, version:entry.version, expected_attempt:record.attempts,
      expected_replays:(entry.replays || []).length, confirmed:true, record_global:recordGlobal};
    if (!window.confirm(`已还原道具、清除夹持物并确认现场安全？机械臂和夹爪将复位，随后执行 ${entry.version} ${entry.program_id || ""} 的存档代码一次。\nReset arm and gripper and run archived ${entry.version} once? Restore the scene and clear held objects first.`)) return;
    replaySubmitting = true;
    renderControls();
    try {
      await request('experiment/replay', body);
      notice(`已提交 ${entry.version} 重跑 / Replay requested`);
      await refresh();
    } catch (error) { notice(error.message); }
    finally { replaySubmitting = false; renderControls(); }
  }

  let summarySession = null, savingSummary = false, savedSummarySession = null;
  function preparingNextExperiment() {
    return !!savedSummarySession && savedSummarySession === experiment.session_id &&
      !experiment.busy && ['completed', 'exhausted', 'stopped'].includes(experiment.status);
  }
  function renderExperimentExtras() {
    const terminal = ['completed', 'exhausted', 'stopped'].includes(experiment.status);
    const preparing = preparingNextExperiment();
    $('exp-summary-status').hidden = !preparing;
    $('exp-summary-card').hidden = !terminal || preparing;
    $('exp-summary-save').disabled = !!experiment.busy || savingSummary;
    $('exp-summary').readOnly = savingSummary;
    if (summarySession !== experiment.session_id) {
      summarySession = experiment.session_id;
      $('exp-summary').value = experiment.operator_summary || '';
    }
    const failure = !terminal && experiment.status === 'error' && experiment.model_failure?.status === 'failed' && ['model_request','model_configuration'].includes(experiment.error_category) ? experiment.model_failure : null;
    $('exp-model-failure').hidden = !failure;
    if (failure) $('exp-model-failure').textContent = [failure.phase === 'review' ? '复盘 / Review' : '生成 / Generation',
      failure.harness, failure.version, failure.program_id, failure.status, failure.code, failure.http_status ? 'HTTP '+failure.http_status : '', Number(failure.elapsed_s).toFixed(1)+' s', failure.request_id].filter(Boolean).join(' · ');
    $('exp-retry-model').hidden = !experiment.model_retry_supported;
    $('exp-retry-model').textContent = failure?.phase === 'review' ? '重试原复盘（原图，不执行） / Retry original review (no motion)' : '重试原生成并继续本版（可能执行） / Retry generation and continue (may move)';
    $('exp-retry-init').hidden = !experiment.initialization_retry_available;
    $('exp-retry-review').hidden = !experiment.review_retry_supported;
    $('exp-retry-review').disabled = !experimentLoaded || experimentStatusError || !!experiment.busy;
    $('exp-reset-speed').disabled = !['idle','completed','exhausted','stopped'].includes(experiment.status);
    if (experiment.same_scene_retry && experiment.status === 'generating') {
      $('exp-now-detail').textContent = '同一版修改程序，复用原观测；未计次，也未执行复位。 / Repairing this version using the original observation; no budget charge or reset.';
    }
  }
  function appendProgramVideos(host, program, sessionId) {
    for (const [camera, video] of Object.entries(program.videos || {})) {
      host.append(el('small', '', `${program.program_id || ''} · ${camera}`));
      if (video.written) {
        const player = document.createElement('video'); player.controls = true; player.preload = 'none';
        player.src = `/api/hardware/experiment/video?session=${encodeURIComponent(sessionId)}&file=${encodeURIComponent(video.file)}`;
        host.append(player);
      } else host.append(el('small', 'chat-error', '录像未写入 / Recording unavailable: ' + (video.error || '')));
    }
  }
  bind('exp-summary-save', async () => {
    if (savingSummary) return;
    const sessionId = experiment.session_id;
    savingSummary = true;
    renderExperimentExtras();
    try {
      await request('experiment/summary', {session_id:sessionId, summary:$('exp-summary').value});
      if (experiment.session_id === sessionId) {
        savedSummarySession = sessionId;
        renderExperimentExtras();
        renderStageFocus();
        if (preparingNextExperiment()) {
          $('exp-goal').focus({preventScroll:true});
          $('exp-start-card').scrollIntoView({block:'start'});
        }
      }
      await loadRecords();
    } finally {
      savingSummary = false;
      renderExperimentExtras();
    }
  });
  bind('exp-retry-model', async () => {
    await request('experiment/retry-model', {session_id:experiment.session_id, expected_attempt:experiment.attempts, request_id:experiment.model_failure.request_id});
  });
  bind('exp-retry-init', async () => {
    await request('experiment/retry-initialization', {session_id:experiment.session_id, confirmed:true, expected_retries:experiment.initialization_retry_count || 0});
  });
  bind('exp-retry-review', async () => {
    await request('experiment/retry-review', {session_id:experiment.session_id, expected_attempt:experiment.attempts});
  });

  function renderVersions() {
    const host = $('exp-versions'), versions = experiment.versions || [];
    $('exp-versions-empty').hidden = versions.length > 0;
    $('exp-version-count').textContent = `${experiment.attempts || 0}/8 · ${versions.reduce((n,v) => n + (v.programs || [v]).length, 0)} 份程序 / programs`;
    for (const entry of versions) {
      const outcome = verdict(entry);
      const signature = JSON.stringify([entry.programs, outcome, (entry.replays || []).map(r => [r.id,r.status,r.reason]), entry.pre_a, entry.pre_b, entry.post, entry.rejected, entry.failure, entry.motion_evidence,
        (entry.feedback || {}).calls ? entry.feedback.calls.length : 0]);
      let box = host.querySelector(`[data-version="${entry.version}"]`);
      if (box && box.dataset.signature === signature) continue;
      const open = box ? box.open : false;
      if (!box) { box = el('details', 'exp-version'); box.dataset.version = entry.version; host.append(box); }
      box.dataset.outcome = outcome;
      box.dataset.signature = signature;
      const summary = el('summary');
      const replayButton = el('button', 'exp-replay', `复位重跑 ${entry.program_id || ''} / Rerun`);
      const replayVideo = document.createElement('input'); replayVideo.type = 'checkbox';
      const replayVideoLabel = el('label', 'exp-check', '录像 / Record');
      replayVideoLabel.append(replayVideo);
      replayVideoLabel.onclick = event => event.stopPropagation();
      replayButton.type = 'button';
      replayButton.setAttribute('aria-label', `复位并重跑 ${entry.version} / Reset and rerun ${entry.version}`);
      replayButton.dataset.finished = String(entry.status === 'finished');
      const sessionId = experiment.session_id;
      replayButton.onclick = event => replayVersion(event, entry, sessionId, experiment, replayVideo.checked);
      const replayTools=el('span','exp-replay-tools');
      replayTools.append(replayVideoLabel,replayButton);
      summary.append(el('span', 'exp-version-id', entry.version),
        el('span', `chat-tag ${['failed', 'crashed'].includes(outcome) ? 'error' : ''}`, VERDICTS[outcome][0]), replayTools,
        el('span', 'exp-version-sum', entry.reason || ''));
      const latestReplay = entry.replays?.at(-1);
      if (latestReplay) summary.append(el('span', 'exp-version-sum', '最近重跑 / Last replay · ' +
        (REPLAY_STATUS[latestReplay.status] || latestReplay.status)));
      const body = el('div', 'exp-version-body');
      if (entry.motion) body.append(el('p', '', `${entry.counted ? '已计次 / Counted' : '未计次 / Uncounted'} · ${entry.motion.classification} · joint ${entry.motion.max_joint_travel_rad.toFixed(5)} rad · TCP ${entry.motion.max_initial_tcp_delta_m.toFixed(5)} m`));
      if (entry.programs) for (const program of entry.programs) {
        const detail = el('details', 'exp-program'); detail.dataset.program = program.program_id;
        detail.append(el('summary', '', `${program.program_id} · ${program.counted === null ? '待核对 / Pending' : program.counted ? '计次 / Counted' : '未计次 / Uncounted'} · ${program.reason || ''}`));
        for (const [key, label] of RECORDS) if (program[key]) detail.append(el('strong', '', label), el('p', '', program[key]));
        detail.append(el('pre', '', program.source || ''));
        if (program.feedback) detail.append(feedbackBody(el('div', 'chat-body'), program.feedback));
        appendProgramVideos(detail, program, sessionId);
        body.append(detail);
      }
      if (entry.failure) body.append(el('p', 'exp-rejected', faultText(entry.failure)));
      if (entry.rejected) body.append(el('p', 'exp-rejected',
        `机器检查退回 ${entry.rejected} 次后通过，未占用尝试次数 / Bounced by the machine check ${entry.rejected} time(s) before passing; no attempt spent`));
      if (!entry.programs) {
      for (const [key, label] of RECORDS) {
        const record = el('div', 'exp-record');
        record.dataset.kind = key;
        if (!entry[key]) record.dataset.missing = 'yes';
        record.append(el('span', '', label),
          el('p', '', entry[key] || '模型未提供此项记录 / The model did not provide this record'));
        body.append(record);
      }
      const source = el('details', 'exp-source');
      source.append(el('summary', '', `这一版执行的程序 / Program executed for ${entry.version}`),
        el('pre', '', entry.source || ''));
      body.append(source);
      if (entry.feedback) {
        body.append(el('strong', '', '执行轨迹 / Execution trace'));
        body.append(feedbackBody(el('div', 'chat-body'), entry.feedback));
      }
      }
      for (const replay of entry.replays || []) {
        const row = el('div', 'exp-record');
        const detail = replay.reason || replay.failure?.kind;
        row.append(el('span', '', '重跑 / Replay · ' + new Date(replay.requested_s * 1000).toLocaleTimeString()),
          el('p', '', (REPLAY_STATUS[replay.status] || replay.status) + (detail ? ' · ' + errorText_({message:detail}) : '')));
        appendProgramVideos(row, replay, sessionId);
        body.append(row);
      }
      box.replaceChildren(summary, body);
      box.open = open;
    }
    if (jumpTo) {
      const target = host.querySelector(`[data-version="${jumpTo}"]`);
      if (target) {
        target.open = true;
        target.scrollIntoView({block: 'nearest', behavior: 'smooth'});
      }
      jumpTo = null;
    }
  }

  const FIELDS = [
    ['关节角 / Joint angles · rad', s => (s.joint_positions || {}).primary, v => v.map(n => n.toFixed(4)).join('  ')],
    ['TCP 位置 / TCP position · m', s => ((s.end_effector_poses || {}).primary || {}).position, v => v.map(n => n.toFixed(4)).join('  ')],
    ['TCP 姿态 / TCP quaternion wxyz', s => ((s.end_effector_poses || {}).primary || {}).quaternion_wxyz, v => v.map(n => n.toFixed(4)).join('  ')],
    ['夹爪开度 / Gripper opening', s => (s.gripper_positions || {}).primary, v => Number(v).toFixed(3)],
    ['基座坐标系 / Base frame', s => s.base_frame, v => String(v)]
  ];

  function renderInitial() {
    const initial = experiment.initial, table = $('exp-initial-table');
    $('exp-initial').textContent = initial ? JSON.stringify(initial.observation, null, 2) : '尚未记录 / Not captured';
    table.replaceChildren();
    if (initial) {
      const state = initial.observation.robot_state || {};
      for (const [label, pick, format] of FIELDS) {
        let value;
        try { value = pick(state); } catch (_) { value = undefined; }
        if (value === undefined || value === null) continue;
        const row = document.createElement('tr');
        row.append(el('th', '', label), el('td', '', format(value)));
        table.append(row);
      }
      const row = document.createElement('tr');
      row.append(el('th', '', '设备绑定 / Device binding'),
        el('td', '', JSON.stringify(initial.device_binding)));
      table.append(row);
    }
    const images = $('exp-initial-images');
    if (images.dataset.session !== (experiment.session_id || '')) {
      images.replaceChildren();
      images.dataset.session = experiment.session_id || '';
    }
    if (initial && !images.childElementCount) for (const item of initial.images) {
      const figure = document.createElement('figure'), image = document.createElement('img');
      image.src = '/api/hardware/experiment/image?session=' + encodeURIComponent(experiment.session_id) +
        '&file=' + encodeURIComponent(item.file);
      image.alt = '初始场景 / Initial scene · ' + item.camera;
      image.loading = 'lazy';
      figure.append(image, el('figcaption', '', item.camera));
      images.append(figure);
    }
  }

  function faultText(failure) {
    if (!failure) return '';
    if (failure.kind === 'user_safety_stop') return '本轮已停止。请在 Desk 核对停止原因，排除现场危险后再按提示处理。设备与恢复页会列出可确认的故障和制动器状态。 / This run stopped. Check the cause in Desk and resolve the hazard on site. Status & recovery shows the current recovery item and joint brakes.';
    if (failure.kind === 'controller_fault') {
      const mode = failure.programming || {};
      return '本轮失败：控制器 Reflex 故障。 / Attempt failed: controller reflex. ' +
        (mode.ok ? '已核验 Programming 模式，请人工处理接触/故障并复位；下一次授权前在「设备与恢复」切到 Execution 并启用 FCI。 / Programming verified. Resolve the fault and reset manually; restore Execution/FCI readiness in the device panel before the next authorization.'
          : '未确认切换到 Programming，请在「设备与恢复」读取状态并切换模式。 / Programming not confirmed; inspect and switch in the device panel. ' + errorText_({message: mode.error || 'desk_programming_not_confirmed'})) +
        (mode.cleanup_warning ? ' ' + errorText_({message: mode.cleanup_warning}) : '');
    }
    return '本轮失败：停止原因或运动结果未确认，保持停止，请人工检查 Desk 和现场。 / Attempt failed: stop cause or motion outcome is unconfirmed. Remain stopped and inspect Desk and the scene.';
  }

  const TRAIL = {
    operator_note: ['现场说明已保存（未授权动作） / Scene note saved (no motion authorization)', 'human'],
    reset_skipped_no_motion: ['本轮无运动，自动跳过复位授权 / No motion: reset authorization skipped', 'event'],
    execution_fault_handled: ['执行故障处理结果 / Execution fault handling', 'event'],
    human_desk_action: ['网页设备操作 / Device operation from this page', 'human'],
    human_started_experiment: ['你开始了实验 / You started the experiment', 'human'],
    human_unlocked_controller: ['旧记录：控制器错误恢复 / Legacy: controller error recovery', 'human'],
    human_joint_unlock_result: ['关节解锁结果 / Joint unlock result', 'human'],
    human_reset_authorized: ['你授权了回位及下一版 / You authorized return and the next version', 'human'],
    human_reset_confirmed: ['你确认了场景复位 / You confirmed the scene reset', 'human'],
    human_requested_arm_return: ['你要求机械臂回到起点 / You asked the arm to return', 'human'],
    arm_return_result: ['复位结果 / Reset result', 'human'],
    pause_requested: ['你暂停了派发 / You paused dispatch', 'human'],
    human_ended_experiment: ['你结束了实验 / You ended the experiment', 'end']
  };

  function renderTrail() {
    const host = $('exp-trail'), entries = experiment.interventions || [];
    host.replaceChildren();
    if (!entries.length) {
      host.append(el('li', 'exp-trail-empty', '尚无人工干预记录 / No interventions recorded yet'));
    }
    for (const entry of entries) {
      const [label, kind] = TRAIL[entry.kind] || [entry.kind, 'event'];
      const item = el('li');
      item.dataset.kind = kind;
      item.append(el('strong', '', label),
        el('small', '', new Date(entry.time * 1000).toLocaleString() +
          (entry.before_attempt !== undefined ? ` · 第 ${entry.before_attempt} 版之前 / before version ${entry.before_attempt}` : '')));
      if (entry.kind === 'human_desk_action') item.append(el('p', '', deskResult(entry.receipt)));
      if (entry.kind === 'human_joint_unlock_result') item.append(el('p', '', unlockResult(entry.receipt)));
      if (entry.note) item.append(el('p', '', entry.note));
      if (entry.kind === 'execution_fault_handled') item.append(el('p', '', faultText(entry.result)));
      if (entry.result && entry.kind !== 'execution_fault_handled') item.append(el('p', '', (entry.result.ok ? '成功 / OK' : '未成功 / Not completed') +
        (entry.result.error ? ' · ' + errorText_(entry.result.error) : '')));
      const gripper = entry.result?.gripper_return;
      if (gripper) item.append(el('p', '', '夹爪开度 / Gripper opening: ' +
        '目标 / target ' + (gripper.target_position * 80).toFixed(2) + ' mm · 实测 / measured ' +
        (Number.isFinite(gripper.actual_position) ? (gripper.actual_position * 80).toFixed(2) + ' mm' : '—') +
        (gripper.execution?.error ? ' · ' + errorText_(gripper.execution.error) : '')));
      host.append(item);
    }
    $('exp-events').textContent = JSON.stringify({status: experiment.status, reason: experiment.reason,
      gate: experiment.gate, assistance_validation: experiment.assistance_validation, events: experiment.events || [], history: experiment.history || []}, null, 2);
  }

  /* ------------------------------------------------------------------ controls */
  function deskBusy(state = experiment) { return state.desk_busy ?? !!state.busy; }
  function assistanceRequest() {
    if (experiment.status !== 'waiting_operator' || experiment.fault_handling) return null;
    if (experiment.assistance_request) return experiment.assistance_request;
    // Read recorded requests from backends predating the structured field.
    const entry = [...(experiment.history || [])].reverse().find(item => item.decision);
    const decision = entry?.decision;
    return decision?.kind === 'assist' && decision.reason === experiment.reason && decision.assist_type
      ? {type: decision.assist_type, reason: decision.reason, evidence: decision.assist_evidence, phase: entry.phase} : null;
  }
  function renderControls() {
    const status = experiment.status || 'idle';
    const terminal = ['idle', 'completed', 'exhausted', 'stopped'].includes(status);
    const waiting = experimentLoaded && !experimentStatusError && ['waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'].includes(status) && !experiment.busy && !unlockingJoints;
    for (const button of $('exp-versions').querySelectorAll('.exp-replay')) {
      button.disabled = button.dataset.finished !== 'true' || !(terminal || waiting) || experiment.busy ||
        replaySubmitting || unlockingJoints || calling || experimentStatusError ||
        !experiment.version_replay_supported || !!state?.capabilities?.busy;
      button.title = !experiment.version_replay_supported ? '重载后台后可用 / Reload backend to enable replay'
        : button.disabled ? '设备和实验空闲后可用 / Available when idle' : button.getAttribute('aria-label');
    }
    const exhausted = (experiment.attempts || 0) >= 8;
    const fixed = experiment.initial_position_config;
    const missingGripper = experiment.start_returns_before_capture && fixed?.configured && !Number.isFinite(fixed.reference?.gripper_positions?.primary);
    const resetTarget = experiment.initial || (experiment.record_schema === 2 && experiment.initial_position);
    $('exp-start').disabled = !experimentLoaded || experimentStatusError || !terminal || experiment.busy || unlockingJoints || referenceFormBusy ||
      !!(fixed?.required && !fixed.configured) || !!missingGripper;
    const emptyTask=!$('exp-goal').value.trim() || !$('exp-criteria').value.trim();
    const invalidSpeed=['exp-speed','exp-reset-speed'].some(id=>{
      const n=Number($(id).value);return !Number.isFinite(n) || n<=0 || n>1;
    });
    if (emptyTask || invalidSpeed || runtimePollStale) $('exp-start').disabled=true;
    const deviceBlocker=deskState && Date.now()-deskReadAt<10000 && deskState.start_blocker;
    const deviceMessage={desk_recovery_pending:'请处理当前 Desk 恢复提示 / Resolve the current Desk recovery.',
      desk_execution_required:'需要 Execution 模式 / Switch to Execution to start.',
      desk_fci_inactive:'FCI 未开启 / Enable FCI to start.',
      desk_brakes_locked:'关节制动器未全部解锁 / Joint brakes are not all unlocked.'}[deviceBlocker];
    if (deviceMessage) $('exp-start').disabled=true;
    const oldModelBackend = typeof settings !== 'undefined' && settings && settings.mode !== 'fixture' && !settings.coding_agents;
    if (oldModelBackend) $('exp-start').disabled = true;
    const startBlocker = oldModelBackend ? '请重载后台后启动 coding agent 实验 / Reload the backend before starting a coding-agent experiment' : missingGripper
      ? '无法开始：旧固定起点未记录夹爪开度，需要先补齐固定起点设置。 / Cannot start: the saved fixed pose has no gripper opening. Complete the fixed start settings first.'
      : fixed?.required && !fixed.configured
        ? '无法开始：尚无有效的固定起点，请先保存。 / Cannot start: save a valid fixed start pose first.' : deviceMessage || (terminal && emptyTask ? '开始前填写任务目标和完成条件。 / Add a goal and success criterion.' : terminal && invalidSpeed ? '速度系数必须大于 0 且不超过 1。 / Speed factors must be above 0 and at most 1.' : '');
    const queue = experiment.next_experiment_initial_position;
    const saveNext = $('exp-next-position-save');
    if (saveNext) {
      saveNext.hidden = !queue || !terminal;
      saveNext.disabled = saveNext.hidden || !experimentLoaded || experimentStatusError || experiment.busy ||
        referenceFormBusy || unlockingJoints || !fixed?.configured || missingGripper ||
        runtimePollStale || calling || state?.capabilities?.motion_enabled !== false ||
        !!(state.capabilities.faulted || state.capabilities.busy || state.cap_running);
      const label = $('exp-next-position');
      label.hidden = saveNext.hidden || experimentStatusError;
      label.textContent = label.hidden ? '' : queue.error
        ? '一次性起点记录无效，请重新记录。 / Invalid one-time start. Record it again.'
        : queue.reference ? '下一场使用已记录的一次性起点 / One-time start for the next run · ' + queue.reference.sha256.slice(0, 12)
        : fixed?.configured ? '下一场使用默认固定起点 / Next run uses the fixed start'
        : '请先保存默认固定起点 / Save the fixed start first';
    }
    $('exp-start-blocker').textContent = startBlocker;
    $('exp-start-blocker').hidden = !terminal || !startBlocker;
    $('studio-device-link').hidden = !terminal || !deviceMessage;
    $('exp-start-config').hidden = !(missingGripper || fixed?.required && !fixed.configured);
    if ($('exp-fixed-initial')) {
      $('exp-fixed-initial').hidden = !fixed?.required;
      $('exp-fixed-initial-status').textContent = missingGripper ? '固定起点缺少夹爪开度，请重新保存 / Save the fixed pose again to include gripper opening' : fixed?.configured
        ? '已保存 / Saved · ' + new Date(fixed.reference.timestamp_s * 1000).toLocaleString() +
          ' · ' + fixed.reference.sha256.slice(0, 12)
        : fixed?.error ? errorText_({message: fixed.error}) : '尚未保存，等待你摆好位置 / Not saved; waiting for you to position the arm';
      $('exp-fixed-initial-save').disabled = !experimentLoaded || experimentStatusError || !terminal || experiment.busy || unlockingJoints || referenceFormBusy;
    }
    $('exp-goal').disabled = !terminal;
    $('exp-criteria').disabled = !terminal;
    for (const id of ['exp-preset-search', 'exp-preset-name', 'exp-speed'])
      $(id).disabled = !terminal || experiment.busy;
    renderRecordCameras();
    renderSkillChoice();
    renderPresets();
    const resetSupported = experiment.authorized_reset_supported && experiment.gripper_reset_supported;
    $('exp-confirm').disabled = !waiting || !resetTarget || !resetSupported || !!experiment.initialization_retry_available || !!experiment.model_failure_blocks_reset;
    $('exp-save-note').disabled = !experiment.session_id || experiment.busy || !experiment.operator_note_supported;
    $('exp-confirm').textContent = !experimentLoaded ? '正在读取服务状态 / Loading service status' : !resetSupported ? '后台需重载后启用机械臂和夹爪复位 / Reload backend to enable arm & gripper reset' : exhausted ? '继续最终评估（不再执行） / Final assessment only'
      : assistanceRequest() && experiment.attempts > 0 ? '提交说明并授权臂爪复位后重新评估（将运动） / Submit note, reset arm & gripper, reassess (moves)'
      : experiment.attempts > 0 ? '授权机械臂和夹爪复位并继续下一版（将运动） / Authorize arm & gripper reset, next version (moves)'
      : experiment.initial_position ? '授权回到固定起点并复位夹爪，开始第一版（将运动） / Return to fixed start, reset gripper & begin (moves)'
      : '确认初始场景，开始第一版 / Confirm initial scene & first version';
    const assistance = assistanceRequest();
    $('exp-assistance').hidden = !assistance;
    $('exp-assistance').textContent = assistance ?
      'Agent 等待补充信息：' + assistance.reason + '\nAgent is waiting for information: ' + assistance.reason +
      '\n请求依据（Agent 判断） / Evidence cited by the agent: ' + (assistance.evidence || '—') +
      '\n请在下方说明中回答具体问题。仅回位不会补充这些信息；继续后会重新评估，可能仍需人工处理。 / Answer the question in the note below. Return alone adds no scene information; reassessment may still request assistance.' : '';
    $('exp-return').disabled = !waiting || !resetTarget || !resetSupported;
    renderRecoveryButtons();
    $('exp-desk-update').hidden = !experimentLoaded || !!experiment.execution_fci_supported;
    renderDeskPanel();
    for (const id of ['exp-retry-model','exp-retry-review','exp-retry-init'])
      $(id).disabled=!experimentLoaded || experimentStatusError || !!experiment.busy;
    $('exp-sample-status').textContent=experimentStatusError ?
      '进度为上次读数 / Last known progress · '+sampleTime(lastExperimentPoll) : '';
    $('studio-run-setup').hidden = !terminal;
    $('studio-current-goal').hidden = terminal;
    $('studio-current-goal').textContent = terminal ? '' : experiment.goal || '正在读取当前任务 / Loading current task';
    $('exp-start').hidden = !terminal;
    $('exp-pause').hidden = terminal || experiment.status==='paused';
    $('exp-end').hidden = terminal;
    $('exp-pause').disabled = terminal;
    $('exp-end').disabled = terminal || experiment.busy;
    $('exp-reset-card').hidden = !experiment.session_id || terminal;
    renderStageFocus();
    const locked = !terminal || experiment.busy;
    for (const id of ['exp-save-settings', 'exp-new-profile', 'exp-mode', 'exp-cancel-edit']) $(id).disabled = locked;
    $('exp-profile-list').querySelectorAll('button').forEach(button => { button.disabled = locked; });
  }

  // Follow the live status, not the diagram's delayed trail replay: recovery
  // must be highlighted immediately when hardware needs operator attention.
  function renderStageFocus() {
    const targets = {
      idle: 'exp-start-card', capturing: 'exp-initial-card',
      waiting_reset: 'exp-reset-card', returning: 'exp-reset-card',
      paused: 'exp-reset-card', interrupted: 'exp-reset-card',
      waiting_operator: 'exp-reset-card', error: 'exp-reset-card',
      retrying: 'exp-current-card', observing: 'exp-current-card',
      generating: 'exp-versions-card', executing: 'exp-versions-card',
      feedback: 'exp-versions-card', reviewing: 'exp-versions-card',
      handling_fault: 'exp-desk-card',
      completed: 'exp-summary-card', exhausted: 'exp-summary-card', stopped: 'exp-summary-card'
    };
    let target = targets[experiment.status || 'idle'] || 'exp-current-card';
    if (experiment.error_category === 'model_configuration') target = 'exp-settings';
    else if (experiment.error_category === 'model_protocol') target = 'exp-current-card';
    else if (experiment.status === 'waiting_operator' && experiment.fault_handling) target = 'exp-desk-card';
    if (preparingNextExperiment()) target = 'exp-start-card';
    if (!experimentLoaded || experimentStatusError) target = null;
    const route=$('studio-stage-link');
    if(route){
      const dest=target==='exp-settings'?'exp-settings':target==='exp-desk-card'?'recovery-panel':experiment.error_category==='camera'?'observe-panel':null;
      route.hidden=!dest;
      if(dest){route.href='#'+dest;route.textContent=dest==='exp-settings'?'查看模型配置 / Model settings →':dest==='recovery-panel'?'查看设备与恢复 / View recovery →':'查看相机 / View cameras →';}
    }
    document.querySelectorAll('#experiment-panel .exp-workspace .card, #exp-versions-card').forEach(card => {
      const active = card.id === target && !card.hidden;
      card.classList.toggle('exp-stage-active', active);
      if (active) card.setAttribute('aria-current', 'step');
      else card.removeAttribute('aria-current');
    });
  }

  let activityPending=false;
  async function updateAgentActivity() {
    const capVisible=!$('cap-panel').hidden;
    const label=$(capVisible?'cap-agent-activity':'exp-agent-activity');
    const owner=capVisible?capState?.session_id:experiment.session_id;
    const active=()=>capVisible ? owner && owner===capState?.session_id && capState.status==='running' :
      owner && owner===experiment.session_id && !experimentStatusError &&
      ['generating','reviewing'].includes(experiment.status);
    if (!active()) {label.hidden=true;label.textContent='';return;}
    if(activityPending || document.hidden || (!capVisible && $('experiment-panel').hidden))return;
    activityPending=true;
    try {
      const value=await request(capVisible?'agent-activity?scope=cap':'agent-activity');
      if (!active() || value.session_id!==owner){label.hidden=true;return;}
      const message=value.tool ? 'Agent 正常运行 · 最近工具 / Latest agent activity · '+value.tool+' · '+sampleTime(value.time*1000)
        : '已请求 Agent，等待首次工具调用 / Waiting for first tool call';
      if(label.textContent!==message)label.textContent=message;
      label.hidden=false;
    } catch (_) {label.hidden=true;} finally {activityPending=false;}
  }
  setInterval(updateAgentActivity,300);
  function render() {
    const stage = renderFlow();
    const [title, detail] = TITLES[experiment.status] || TITLES.idle;
    $('exp-now').dataset.actor = stage.actor;
    $('exp-actor').textContent = ACTORS[stage.actor];
    const configurationError = experiment.error_category === 'model_configuration';
    const protocolError = experiment.error_category === 'model_protocol';
    $('exp-now-title').textContent = configurationError ? '模型配置错误 / Model configuration error' : protocolError ? '模型协助请求错误 / Invalid assistance request' : title;
    $('exp-now-detail').textContent = (configurationError ? '请结束当前实验后修改模型配置；不会自动重试或派发。 / End this experiment to edit model settings; no automatic retry or dispatch.' : protocolError ? '模型未能提供有效的外部问题依据，已停止；不是要求你开启运动授权。 / The model failed to identify an external problem. Stopped; no manual motion authorization is requested.' : detail) + (experiment.reason ? '\n' + errorText_({message: experiment.reason}) : '');
    if(experiment.error_category==='camera'){
      const failure=experiment.camera_failure||{};
      $('exp-now-title').textContent='相机观测中断 / Camera observation interrupted';
      $('exp-now-detail').textContent='相机暂未提供合格的新帧；回位授权不会修复相机。恢复采集后再继续，当前不会派发动作。 / No valid fresh camera frame. Reauthorizing return does not fix the camera. Restore acquisition before continuing; no motion is dispatched.\n'+(failure.camera||'camera')+' · '+(failure.reason||'camera_stream_unavailable');
    }
    if (experiment.reason === 'model_response_validation_failed') {
      $('exp-now-title').textContent = '模型输出未通过检查 / Model output validation failed';
      $('exp-now-detail').textContent = '自动纠正三次仍未通过，未派发新程序，也未消耗新尝试。 / Three correction attempts failed; no new program was dispatched or attempt consumed.\n' +
        ((experiment.gate || {}).last_error || '');
    }
    if (experiment.fault_handling && experiment.status === 'waiting_operator') {
      $('exp-now-title').textContent = experiment.fault_handling.kind==='user_safety_stop' ? '本轮已停止，等待现场检查 / Run stopped. Check the work area.' : '本轮中断，等待现场处理 / Run interrupted. Operator action needed.';
      $('exp-now-detail').textContent = faultText(experiment.fault_handling);
    }
    const assistance = assistanceRequest();
    if (assistance) {
      $('exp-now-title').textContent = 'Agent 请求补充信息 / Agent requested information';
      $('exp-now-detail').textContent = assistance.reason + '\n' +
        (assistance.phase === 'generate' ? '本次未生成新动作程序，也未派发抓取。 / No new action program or grasp was dispatched.' :
          '执行后评估请求协助；请查看本轮记录。 / Post-execution review requested assistance; inspect this attempt.') +
        '\n请求依据（Agent 判断） / Evidence cited by the agent: ' + (assistance.evidence || '—');
    }
    if (experiment.status === 'completed') {
      const report = experiment.completion_report || {outcome: 'unknown'};
      $('exp-now-title').textContent = report.outcome === 'success' ? 'AI 报告成功（非独立验证） / AI reported success (not independently verified)' :
        report.outcome === 'failure' ? '实验结束，任务未完成 / Ended; task incomplete' : '实验结束，结果未确认 / Ended; outcome unknown';
      $('exp-now-detail').textContent = (experiment.reason || '') + '\n结果依据 / Outcome evidence: ' + (report.evidence || '未提供 / Not provided');
    }
    if (experiment.active_replay_version) {
      $('exp-now-title').textContent = experiment.active_replay_version + ' 重跑 / Replay · ' +
        (REPLAY_STATUS[experiment.status] || experiment.status);
    }
    $('exp-device').textContent = !experiment.session_id ? '未启动 / Idle'
      : (experiment.synthetic ? 'Mock' : '实机 / Live') + ' · ' + (experiment.attempts || 0) + ' / 8';
    document.querySelector('.exp-layout').dataset.runActive=String(!!experiment.session_id && !['idle','completed','exhausted','stopped'].includes(experiment.status));
    void updateAgentActivity();
    renderBudget();
    renderVersions();
    renderInitial();
    renderTrail();
    renderControls();
    renderExperimentExtras();
  }

  function bind(id, fn) {
    $(id).onclick = async () => {
      const button = $(id);
      const locksSetup = ['exp-start', 'exp-preset-save', 'exp-next-position-save', 'exp-fixed-initial-save'].includes(id);
      if (locksSetup) {
        if (referenceFormBusy) return;
        referenceFormBusy = true;
        renderControls();
      }
      button.disabled = true;
      notice('');
      const owner = experiment.session_id;
      try { await fn(); await refresh(true); } catch (error) { if (experiment.session_id === owner) notice(error.message); } finally {
        if (locksSetup) referenceFormBusy = false;
        renderControls();
      }
    };
  }
  bind('exp-start', async () => {
    // The button itself is the authorization: no separate box to tick first.
    const owner = experiment.session_id || '';
    if (pendingReference) await uploadPendingReference();
    const wanted = $('exp-skills-pick').value;
    await request('experiment/start', {goal: $('exp-goal').value, criteria: $('exp-criteria').value,
      confirmed: true, reference_library: wanted, speed_factor: Number($('exp-speed').value),
      reset_speed_factor: Number($('exp-reset-speed').value),
      record_cameras: [...recordWanted]}, {'X-Experiment-Id': owner});
    if (selectedPreset) request('experiment/presets-use', {id: selectedPreset}).catch(() => {});
  });
  bind('exp-confirm', async () => {
    const returning = experiment.attempts < 8 && (experiment.attempts > 0 || !!experiment.initial_position);
    // Clicking this labelled button is the human's return authorization.
    await request('experiment/confirm-reset', {session_id: experiment.session_id, confirmed: true,
      note: $('exp-note').value, expected_attempt: experiment.attempts, return_authorized: returning});
    $('exp-note').value = '';
  });
  bind('exp-save-note', async () => {
    await request('experiment/note', {session_id: experiment.session_id, note: $('exp-note').value});
    $('exp-note').value = '';
    $('exp-note-status').textContent = '说明已保存，将随下一次模型请求发送；没有授权或启动动作。 / Note saved for the next model request; no motion authorized or started.';
  });
  let unlockingJoints = false, deskState = null;
  // Display only. Recovery controls use deskState, which is invalidated when busy.
  let lastDeskState = null;
  let deskGrantPending = false;
  let deskReadPhase = 'waiting', deskReadError = '', deskReadAt = 0, deskAutoReadAttempted = false, deskLastAttempt = 0, deskReading = false, deskSynthetic = false;
  let deskReadScope;
  function currentDeskReading() {
    return !runtimePollStale && deskReadScope===state?.experiment_scope && Date.now()-deskReadAt<10000 ? deskState : null;
  }
  window.consoleDesk={current:currentDeskReading,read:readDeskStatus,updateButtons:renderRecoveryButtons};
  function showDeskGrantPrompt() {
    deskGrantPending = true;
    const dialog = $('exp-desk-grant-dialog');
    dialog.dataset.phase = 'waiting';
    $('exp-desk-grant-title').replaceChildren(el('span', '', '请到 Desk 点击 Grant'), el('small', '', 'Return to Desk and click Grant'));
    $('exp-desk-grant-instructions').hidden = false;
    $('exp-desk-grant-status').textContent = '正在等待 Desk 授予控制权，最多约 30 秒… / Waiting for Desk to grant control, up to about 30 seconds…';
    $('exp-desk-grant-close').hidden = true;
    if (!dialog.open) dialog.showModal();
    $('exp-desk-grant-status').focus();
  }
  function finishDeskGrantPrompt(acquired, detail = '') {
    deskGrantPending = false;
    const dialog = $('exp-desk-grant-dialog');
    if (acquired) { dialog.close(); return; }
    dialog.dataset.phase = 'error';
    $('exp-desk-grant-title').replaceChildren(el('span', '', '尚未确认获取控制权'), el('small', '', 'Control acquisition not confirmed'));
    $('exp-desk-grant-instructions').hidden = true;
    $('exp-desk-grant-status').textContent = detail + '\n请关闭提示并刷新设备状态；若仍未持有控制权，再点击“获取控制权”，并及时到 Desk 点 Grant。 / Close this dialog and refresh device status. If control is still not acquired, request it again and promptly click Grant in Desk.';
    $('exp-desk-grant-close').hidden = false;
    $('exp-desk-grant-close').focus();
  }
  $('exp-desk-grant-dialog').addEventListener('cancel', event => {
    // Escape must not imply cancellation of an in-flight Desk request.
    if (deskGrantPending) event.preventDefault();
  });
  $('exp-desk-grant-close').onclick = () => {
    if (!deskGrantPending) $('exp-desk-grant-dialog').close();
  };
  function unlockResult(value) {
    if (!value) return '无结果 / No result';
    let text = value.ok && value.brake_state === 'Unlocked'
      ? value.synthetic ? 'Mock：模拟解锁成功，不是实机结果 / Mock unlock only; not physical evidence'
        : value.already_unlocked ? '关节已处于解锁状态（Desk 已确认） / Joints already unlocked (Desk verified)'
        : '解锁成功：Desk 已确认关节制动器全部释放 / Unlock successful: Desk verified all joint brakes released'
      : '未确认解锁成功 / Unlock not confirmed: ' + errorText_({message: value.error});
    if (value.rejection_details && value.rejection_details.length) text += ' · ' + value.rejection_details.map(code => errorText_({message: code})).join('; ');
    if (value.cleanup_warning) text += ' · ' + errorText_({message: value.cleanup_warning});
    return text;
  }
  const DESK_ACTIONS = {
    unlock: ['解锁关节 / Unlock joints','确认人员、机械臂和周围环境允许安全释放关节制动器？ / Is the work area clear and safe for releasing the joint brakes?'],
    acquire: ['获取控制权 / Acquire control', '请求把 Desk 控制权交给此网页服务，请在 Desk 点击 Grant。 / Request control for this service; click Grant in Desk.'],
    programming: ['切到 Programming / Switch to Programming', '确认程序已停止，允许切换到人工编程模式？不会自动解锁或复位。 / Confirm switching the stopped robot to Programming? No automatic unlock or return.'],
    execution: ['切到 Execution 并启用 FCI / Execution & enable FCI', '确认你已完成手动复位并解除报红、人员已离开工作区？确认后将切到 Execution，并在设备核验通过后自动启用 FCI；不会自动回位或启动实验。 / Confirm manual reset is complete, the fault is resolved and the workspace is clear. Switch to Execution and automatically enable FCI after device checks. No automatic return or experiment start.'],
    enable_fci: ['启用 FCI / Enable FCI', '确认现场安全，允许激活外部控制接口？本操作不启动实验或回位。 / Confirm it is safe to activate the external control interface. This does not start an experiment or return motion.'],
    controller_recover: ['恢复控制器错误 / Recover controller errors', '确认已解除接触或碰撞原因、现场安全，允许设备执行控制器错误恢复？此操作不代替急停解除，也不解除实验闭锁。 / Confirm the cause of contact/collision is resolved and device error recovery is safe. This does not release an emergency stop or clear the experiment fault latch.'],
    confirm_recovery: ['确认当前故障 / Confirm current recovery', '确认你已阅读以下故障，并已检查现场、处理需要人工解除的原因。仅确认列出的这一项，不会自动解锁或继续： / Confirm you have inspected the scene and addressed the cause requiring human action. Only acknowledge the displayed recovery, without automatic unlock or resume:']
  };
  function deskResult(value) {
    if (!value) return '无结果 / No result';
    const action = {set_mode_programming:'programming', set_mode_execution:'execution'}[value.operation] || value.operation;
    const title = (DESK_ACTIONS[action] || [action === 'release' ? '释放控制权 / Release control' : '设备操作 / Device action'])[0];
    if (action==='controller_recover' && value.ok && value.command_sent===false &&
        value.mode_name==='idle' && value.has_errors===false)
      return '控制器已空闲且无错误，未发送恢复指令。 / Controller already idle and error-free. No recovery command was sent.';
    let text = (value.synthetic ? 'Mock 软件结果 / Synthetic: ' : '') + title + '：' +
      (value.ok ? '设备已确认成功 / Device verified success' : '未完成或结果未确认 / Not completed or unconfirmed');
    if (action === 'execution' && value.mode_result) {
      text = (value.synthetic ? 'Mock 软件结果 / Synthetic: ' : '') +
        (value.mode_result.ok ? 'Execution 切换成功 / Execution verified' : 'Execution 切换未确认 / Execution not confirmed') + '\n' +
        (!value.fci_result ? '未尝试启用 FCI / FCI activation not attempted'
          : value.fci_result.ok ? 'FCI 已启用（Active） / FCI verified Active'
          : 'FCI 启用未确认，请先刷新 Desk 状态 / FCI activation unconfirmed. Refresh Desk status first.');
    }
    if (value.operating_mode) text += ' · ' + value.operating_mode;
    if (value.fci) text += ' · FCI ' + value.fci;
    if (value.error) text += ' · ' + errorText_({message: value.error});
    if (value.rejection_details && value.rejection_details.length) text += ' · ' + value.rejection_details.map(code => errorText_({message: code})).join('; ');
    return text;
  }
  // A button with no blocking reason is available. Use the same decision for painting
  // and dispatch, including after a blocking confirmation dialog.
  function recoveryButtonState(checkingOwnRequest=false) {
    const d=currentDeskReading(), caps=state?.capabilities;
    const mode=d?.operating_mode, brakes=d?.brake_state, fci=d?.fci;
    const control=d?.has_control===true?'release':'acquire';
    const execution=mode==='Execution' && fci==='Inactive'?'enable_fci':'execution';
    const waiting='等待当前设备读数 / Awaiting current device readings';
    const busy='设备被占用 / Device busy';
    const pending='请先处理 Desk 当前恢复提示 / Resolve the current Desk recovery first';
    const noMode='当前模式不能执行此操作 / Unavailable in this operating mode';
    const common=!experimentLoaded || experimentStatusError || !experiment.desk_panel_supported || !caps ||
      runtimePollStale || Date.now()-lastRuntimePoll>=10000 || Date.now()-lastExperimentPoll>=10000 ? waiting :
      (unlockingJoints && !checkingOwnRequest) || calling || deskBusy() || state.hand_busy || state.cap_running || caps.busy ? busy : null;
    const sample=common || (monitorControlPage && !pageLease && '正在重连控制页面 / Reconnecting the control page') || (!d && waiting);
    const change=sample || (caps?.motion_enabled && '请先撤销运动授权 / Revoke motion authorization first');
    const ordinary=mode==='Programming' || mode==='Execution';
    const clear=d?.recovery===null;
    const connection=state?.connection;
    const native=connection?.status==='error' && connection.error_details?.message==='robot_not_idle' ?
      connection.error_details.details?.robot_state : null;
    const fresh=stamp=>Number.isFinite(stamp) && Date.now()-stamp*1000>=0 && Date.now()-stamp*1000<10000;
    const measured=native && fresh(native.timestamp_s) && typeof native.has_errors==='boolean';
    const recoverable=measured && (native.mode_name==='reflex' || native.mode_name==='idle' && native.has_errors);
    const healthy=connection?.robot_state && ['state_read','observation_read'].includes(connection.status) && fresh(connection.checked_at_s);
    const moving=measured && ['move','guiding','automatic_error_recovery'].includes(native.mode_name) &&
      '等待运动或恢复过程结束 / Wait for motion or recovery to finish';
    const reason={
      status:common || (deskReading && '正在读取状态 / Status read in progress'),
      acquire:change || (d?.has_control!==false && '未确认需要获取控制权 / Acquisition not required or ownership unknown'),
      release:sample || (d?.has_control!==true && '本网页未确认持有控制权 / No verified control to release'),
      programming:change || moving || (mode==='Programming' && '已在 Programming 模式 / Already in Programming') || (mode!=='Execution' && noMode),
      unlock:sample || moving || (brakes==='Unlocked' && '关节已经解锁 / Joints already unlocked') || (!ordinary && noMode) ||
        (!clear && pending) || (!['Locked','Mixed'].includes(brakes) && waiting),
      confirm_recovery:change || (!d?.recovery && '没有待确认的 Desk 故障 / No Desk recovery to acknowledge') ||
        ((d.confirmable!==true || !d.recovery_view_id) && '当前提示不支持普通确认 / This recovery cannot be acknowledged here'),
      controller_recover:change || (!ordinary && noMode) || (!clear && pending) || (!recoverable && (
        healthy || measured && native.mode_name==='idle' && !native.has_errors ? '当前没有控制器错误 / No current controller error' :
        measured ? '当前停止或运动状态不适用控制器恢复 / Controller recovery does not apply to this stop or motion state' :
        '等待新的控制器读数 / Awaiting a fresh controller reading')),
    };
    const run=change || moving || (recoverable && '请先恢复控制器错误 / Resolve the controller error first') || (!ordinary && noMode) || (!clear && pending) ||
      (brakes!=='Unlocked' && '请先确认关节已解锁 / Joints must be verified unlocked') ||
      (!['Active','Inactive'].includes(fci) && waiting);
    reason.enable_fci=run || (mode!=='Execution' && noMode) || (fci==='Active' && 'FCI 已启用 / FCI already active');
    reason.execution=run || (mode==='Execution' && '已在 Execution 模式 / Already in Execution') ||
      (!experiment.execution_fci_supported && '后端不支持组合操作 / Combined operation unavailable');
    return {reason,control,execution};
  }

  function renderRecoveryButtons() {
    const {reason,control,execution}=recoveryButtonState();
    for (const [id, action] of Object.entries({
      'exp-desk-status':'status','exp-desk-acquire':control,'exp-desk-programming':'programming',
      'exp-desk-recovery':'confirm_recovery','exp-desk-controller':'controller_recover',
      'exp-unlock':'unlock','exp-desk-execution':execution
    })) {
      const b=$(id);
      b.disabled=!!reason[action]; b.title=reason[action] || '';
    }
    const current=currentDeskReading(),owned=current?.has_control;
    const labels=owned===true?['释放控制权','Release control']:owned===false?['获取控制权','Acquire control']:['控制权','Control'];
    const run=execution==='enable_fci'?['启用 FCI','Enable FCI']:
      current?.operating_mode==='Execution' && current.fci==='Active'?['已在 Execution，FCI 已启用','In Execution · FCI active']:
      ['回到 Execution 并启用 FCI','Execution & enable FCI'];
    for (const [id,text] of [['exp-desk-acquire',labels],['exp-desk-execution',run]]) {
      const spans=$(id).children;
      text.forEach((v,i)=>{if(spans[i].textContent!==v)spans[i].textContent=v;});
    }
    $('exp-desk-control-hint').hidden=!!reason.acquire;
    const summary=$('exp-controller-state');
    const description=reason.controller_recover || '已检测到可恢复的控制器错误 / Recoverable controller error detected';
    if (summary.textContent!==description) summary.textContent=description;
  }

  function renderDeskPanel() {
    let title, detail, badge, tone = 'ready';
    const monitorBusy = experimentLoaded && !experimentStatusError && experiment.desk_panel_supported && deskBusy();
    if (experimentStatusError) {
      title = '实验状态未更新'; badge = '等待更新 / Awaiting update'; tone = 'busy';
      detail = experimentReadIssue+' · 上次更新 / Last update '+sampleTime(lastExperimentPoll)+
        '。页面保留上次进度，设备可能仍在运动。将自动重读状态。 / Showing last known progress. Motion may continue. Retrying the status read.';
    } else if (!experimentLoaded) {
      title = '正在连接服务'; badge = '连接中 / Connecting'; tone = 'loading';
      detail = '正在获取实验状态，请稍候。 / Loading experiment status. Please wait.';
    } else if (!experiment.desk_panel_supported) {
      title = '需要更新后端服务'; badge = '功能未加载 / Unavailable'; tone = 'error';
      detail = '当前后端未提供设备恢复接口。结束实验后重载服务。 / This backend does not support device recovery. Reload after ending the experiment.';
    } else if (deskBusy() && experiment.status === 'handling_fault') {
      title = '正在优先处理设备故障'; badge = '设备恢复优先 / Recovery first'; tone = 'busy';
      detail = '先核对停止原因；控制器故障会先请求 Programming，随后开放本面板。此阶段不会采集执行后图像或进行模型复盘。 / Checking the stop cause. Controller faults request Programming before opening this panel. No post-execution image capture or model review runs in this phase.';
    } else if (deskBusy()) {
      const stage = NODES[STAGE[experiment.status]?.node];
      title = stage?.zh ? stage.zh + ' / ' + stage.en : '实验运行中 / Experiment running';
      badge = '恢复操作暂不可用 / Recovery busy'; tone = 'busy';
      detail = '设备读数旁标有最近的采样时间。恢复操作开放后，会重新查询 Desk。 / The monitor shows the latest measurements and their timestamps. Desk will be queried again when recovery becomes available.';
    } else if (deskReadPhase === 'loading') {
      title = '正在查询设备状态'; badge = '查询中 / Reading'; tone = 'loading';
      detail = '正在读取模式、关节制动器和故障信息；不会执行恢复或运动。 / Reading mode, brakes and recovery information. No recovery or motion is requested.';
    } else if (unlockingJoints) {
      title = '正在执行你确认的设备操作'; badge = '处理中 / Processing'; tone = 'loading';
      detail = '请等待下方操作结果，不要重复点击。 / Wait for the operation result below; do not submit again.';
    } else if (deskReadPhase === 'busy') {
      title = '正在等待设备空闲'; badge = '被占用 / Busy'; tone = 'busy';
      detail = '上一项操作仍在进行。控制台会自动重读设备状态，无需手动刷新。 / An operation is in progress. Device status will refresh automatically.';
    } else if (deskReadPhase === 'error') {
      title = '设备状态查询失败'; badge = '需要检查 / Check connection'; tone = 'error';
      detail = deskReadError + '\n将自动重新读取。查询失败不能判定机械臂故障。 / Retrying the status read automatically. Device condition is unknown.';
    } else if (deskReadPhase === 'expired') {
      title = '设备读数已过期'; badge = '自动重读 / Stale'; tone = 'busy';
      detail = '正在自动重读 FCI、模式和控制权。 / Automatically resampling FCI, mode and ownership.';
    } else if (deskState && deskState.recovery) {
      title = '设备有待处理的故障提示'; badge = '等待人工处理 / Your turn'; tone = 'busy';
      detail = deskState.confirmable
        ? '先检查下方具体故障、处理现场原因，再点击“确认当前故障”。 / Inspect the recovery below and resolve its physical cause before confirming it.'
        : '这类故障需要专门的现场恢复流程，不能用普通确认按钮处理。 / This fault requires a dedicated recovery procedure, not a generic confirmation.';
    } else if (deskState?.control_status === 'other_session') {
      title = '控制权在其他会话'; badge = '需交接 / Transfer needed'; tone = 'busy';
      detail = 'Desk 无法从持有者名称判断对方是否已关闭。需要控制权时，请申请交接，并在持有方 Desk 确认 Grant。 / The holder name does not show whether that session is still open. Request control and confirm Grant in the holding Desk session.';
    } else if (deskState) {
      title = '设备状态已更新'; badge = deskSynthetic ? 'Mock / 模拟状态' : 'Desk 已读取 / Desk sampled';
      detail = '此处显示 Desk 读数。动作前还须读取机器人并核验空闲、无错误。 / Desk reading only. Motion requires a fresh, idle, error-free robot state.';
    } else {
      title = '准备查询设备状态'; badge = '准备查询 / Pending'; tone = 'loading';
      detail = '服务空闲后会自动查询一次，你也可以点击“刷新设备状态”。 / Status is read once when the service is idle; you can also refresh it manually.';
    }
    $('exp-desk-title').textContent = title;
    $('exp-desk-guidance').textContent = detail;
    $('exp-desk-badge').textContent = badge;
    $('exp-desk-availability').dataset.tone = tone;
    $('exp-monitor-device').dataset.tone = tone;
    $('exp-monitor-status').textContent = title + ' · ' + badge;
    $('exp-desk-background').hidden = !experiment.busy || deskBusy();
    const runtimeReading = $('exp-runtime-reading');
    runtimeReading.hidden = !monitorBusy;
    if (monitorBusy) {
      const connection = state?.connection;
      const robot = connection?.robot_state;
      const position = robot?.end_effector_poses?.primary?.position;
      const opening = robot?.gripper_positions?.primary;
      const readings = [];
      if (Array.isArray(position) && position.length === 3 && position.every(Number.isFinite))
        readings.push('末端 / TCP XYZ (m)  ' + position.map(x => x.toFixed(3)).join(' · '));
      if (Number.isFinite(opening)) readings.push('夹爪 / Gripper  ' + (opening * 80).toFixed(1) + ' mm');
      runtimeReading.textContent = readings.length && Number.isFinite(connection?.checked_at_s)
        ? [ (state.capabilities?.synthetic ? 'Mock · ' : '') + 'Runtime 最近采样 / Last sample · ' +
          new Date(connection.checked_at_s * 1000).toLocaleString(), ...readings ].join('\n')
        : 'Runtime 尚无采样 / No runtime measurement yet';
    }
    const stateHost = $('exp-desk-state');
    const historical = monitorBusy || deskReadPhase === 'expired';
    const reading = experimentStatusError ? null : historical ? lastDeskState : deskState;
    stateHost.hidden = !reading;
    $('exp-desk-stamp').hidden = !reading && !monitorBusy;
    $('exp-desk-stamp').textContent = reading
      ? (deskSynthetic ? 'Mock · ' : '') +
        (historical ? '上次 Desk 查询（历史值） / Previous Desk reading · ' : 'Desk 查询于 / Desk read at · ') +
        new Date(deskReadAt).toLocaleString()
      : '本页尚无 Desk 读数，空闲后自动查询 / No Desk reading on this page yet. It will load when available.';
    if (reading) {
      const modes = {Programming:'人工编程 / Programming', Execution:'执行 / Execution', SafetyRecovery:'安全恢复 / Safety recovery', SelfTest:'自检 / Self-test', Undefined:'未就绪 / Not ready'};
      const brakes = {Locked:'已锁住 / Locked', Unlocked:'已解锁 / Unlocked', Mixed:'部分锁住 / Mixed'};
      const unknown = '设备未返回 / Not reported';
      const values = [['操作模式 / Mode', modes[reading.operating_mode] || reading.operating_mode || unknown],
        ['制动器 / Brakes', brakes[reading.brake_state] || reading.brake_state || unknown],
        ['外部控制 / FCI', {Active:'已启用 / Active', Inactive:'未启用 / Inactive'}[reading.fci] || reading.fci || unknown],
        ['本服务控制权 / This session', reading.has_control === true ? '已持有 / Acquired' : reading.has_control === false ? '未持有 / Not acquired' : unknown],
        ['登记持有者 / Registered holder', reading.control_status === 'unowned' ? '无人持有 / Unowned'
          : reading.control_owner ? reading.control_owner + (reading.control_status === 'other_session' ? ' · 其他会话（同名不等于本服务） / Other session' : '') : unknown]];
      stateHost.replaceChildren(...values.map(([label, value]) => {
        const item = el('div', 'desk-metric'); item.append(el('span', '', label), el('strong', '', value)); return item;
      }));
    }
    $('exp-desk-recovery-summary').hidden = !deskState || !deskState.recovery;
    if (deskState && deskState.recovery) {
      const r = deskState.recovery;
      $('exp-desk-recovery-details').textContent = [errorText_({message:r.type}),
        ...(r.safetyErrors || r.safeInputs || []).map(code => errorText_({message:code})),
        ...(r.joints ? ['关节 / Joints: ' + r.joints.join(', ')] : [])].join('\n');
    }

  }
  function setDeskReadIssue(error) {
    // Use the backend reason. Other conflict responses can require operator attention.
    const busy = ['station_busy', 'safety_interlock: station_busy', 'experiment_busy', 'cap_session_busy',
      'cap_session_busy; pause and wait for completion', 'status_sample_busy'].includes(error.serverCode);
    deskState = null;
    deskReadPhase = busy ? 'busy' : 'error';
    deskReadError = busy ? '' : error.message;
  }
  async function readDeskStatus() {
    const sequence = ++deskSequence;
    const scope = state?.experiment_scope;
    deskReading = true; deskLastAttempt = Date.now();
    if (!deskState && deskReadPhase !== 'busy') deskReadPhase = 'loading';
    deskReadError = ''; deskAutoReadAttempted = true;
    renderControls();
    try {
      const value = await request('desk-operation', {action: 'status'});
      if (sequence !== deskSequence || scope!==state?.experiment_scope) return false;
      if (!value.ok) throw Object.assign(Error(errorText_({message: value.error || 'desk_connection_or_status_failed'})), {serverCode: value.error});
      if (Date.now()-deskLastAttempt>=10000) throw Error('设备读数已过期，正在重新读取 / Device sample expired. Reading again.');
      deskState = value.state; deskReadAt = deskLastAttempt; deskReadScope=scope; deskSynthetic = !!value.synthetic;
      lastDeskState = deskState;
      deskReadPhase = 'ready';
      return {state:deskState};
    } catch (error) {
      if (sequence !== deskSequence) return false;
      setDeskReadIssue(error);
      return {error:error.serverCode || 'desk_connection_or_status_failed'};
    } finally { if (sequence === deskSequence) deskReading = false; renderControls(); updateControls(); }
  }
  async function deskAction(action) {
    const owner = experiment.session_id;
    if (recoveryButtonState().reason[action]) return;
    if (action === 'status') return readDeskStatus();
    const view = deskState;
    if (!['acquire','release'].includes(action) && !window.confirm(DESK_ACTIONS[action][1] +
      (action === 'confirm_recovery' ? '\n' + JSON.stringify(view.recovery, null, 2) : ''))) return;
    unlockingJoints = true;
    const output = $('exp-unlock-result');
    output.textContent = '正在核对当前状态 / Checking current device status';
    try {
      const checked=await readDeskStatus();
      if (owner!==experiment.session_id) return;
      const why=recoveryButtonState(true).reason[action];
      if (!checked?.state || why || (action==='confirm_recovery' && view.recovery_view_id!==checked.state.recovery_view_id)) {
        output.textContent='未发送操作 / No command sent · '+(why || '设备状态已变化 / Device state changed');
        return;
      }
      deskState=null;
      if (action==='acquire') showDeskGrantPrompt();
      output.textContent = action==='unlock' ? '正在请求解锁，等待 Desk 确认关节制动器状态。 / Unlock requested. Waiting for Desk to confirm the brake state.'
        : '正在处理，请等待设备结果 / Waiting for device response';
      if (action==='unlock' && checked.state.has_control===false) output.textContent += '\n网页尚无控制权。若 Desk 显示交接请求，请在那里确认。 / Confirm in Desk if a handover request appears.';
      const body={action,confirmed:true};
      if (action==='confirm_recovery') body.recovery_view_id=view.recovery_view_id;
      const value=action==='unlock' ? await request('unlock',{confirmed:true}) :
        action==='release' ? await request('desk-control/release',{}) : await request('desk-operation',body);
      if (owner!==experiment.session_id) return;
      output.textContent=action==='unlock'?unlockResult(value):deskResult({...value,operation:value.operation || action});
      if (action==='acquire') finishDeskGrantPrompt(value.ok===true,output.textContent);
      await readDeskStatus();
    } catch (error) {
      if (owner!==experiment.session_id) return;
      setDeskReadIssue(error); output.textContent=error.message;
      if (action==='acquire' && deskGrantPending) finishDeskGrantPrompt(false,error.message);
    } finally { unlockingJoints=false; renderControls(); }
  }
  for (const [button,action] of Object.entries({status:'status',programming:'programming',
    recovery:'confirm_recovery',controller:'controller_recover'}))
    bind('exp-desk-'+button,()=>deskAction(action));
  bind('exp-desk-execution',()=>deskAction(recoveryButtonState().execution));
  bind('exp-unlock',()=>deskAction('unlock'));
  bind('exp-desk-acquire',()=>deskAction(recoveryButtonState().control));
  $('exp-start-config').onclick=()=>openStudioPanel('exp-fixed-initial',true);
  if ($('exp-next-position-save')) bind('exp-next-position-save', () =>
    request('experiment/capture-next-position', {confirmed: true}));
  bind('exp-fixed-initial-save', async () => {
    if (!confirm('确认机械臂和夹爪已摆到所有任务共用的起点？保存记录关节位置与夹爪开度，不发送动作。\nSave this arm and gripper pose as the shared start? Records joints and gripper opening; no motion.')) return;
    await request('initial-position/capture', {confirmed: true});
    await refresh();
  });
  bind('exp-return', async () => {
    await request('experiment/return', {session_id: experiment.session_id, confirmed: true});
  });
  bind('exp-pause', () => request('experiment/pause', {session_id: experiment.session_id}));
  bind('exp-end', () => request('experiment/end', {session_id: experiment.session_id}));

  /* ------------------------------------------------------------ model settings */
  const PROVIDERS = {openai: 'ChatGPT / OpenAI-compatible', claude: 'Claude Messages'};
  const defaultBase = provider => provider === 'claude' ? 'https://api.anthropic.com/v1' : 'https://api.openai.com/v1';

  $('exp-test-api').onclick = async () => {
    if (!settings || !settings.api_test_supported || apiTestBusy) return;
    const button = $('exp-test-api'), output = $('exp-api-test-result');
    const profileId = settings.profile_id, profile = settings.profiles[profileId];
    apiTestBusy = true;
    button.disabled = true;
    output.textContent = `正在测试 / Testing: ${profile.name} · ${profile.model}…`;
    const details = {
      ok: '网络、鉴权与模型响应通过 / Network, authentication and model response passed',
      model_request_timeout: '连接或响应超时 / Connection or response timed out',
      model_connection_failed: '网络连接失败，请检查 DNS、网络或代理 / Connection failed; check DNS, network or proxy',
      model_proxy_failed: '代理连接失败 / Proxy connection failed',
      model_tls_failed: 'TLS/证书验证失败 / TLS or certificate verification failed',
      model_transport_failed: '请求传输失败 / Request transport failed',
      model_configuration_error_key_missing: '未配置 API key / API key missing',
      model_configuration_error_key_format: 'API key 格式错误 / Invalid API key format',
      model_configuration_error_model_missing: '未配置模型名称 / Model name missing',
      model_configuration_error_request_header: '请求头配置无效 / Invalid request header configuration',
      model_configuration_error_http_401: '鉴权失败（HTTP 401） / Authentication failed (HTTP 401)',
      model_configuration_error_http_403: '访问被拒绝（HTTP 403） / Access denied (HTTP 403)',
      invalid_model_json: '服务已响应，但响应格式不符合要求 / Service responded with an invalid format',
      unexpected_model_response: '服务已响应，但模型未返回预期测试结果 / Model response did not match the test',
      agent_codex_not_installed: '未安装官方 Codex / Official Codex is missing',
      agent_claude_not_installed: '未安装官方 Claude Code / Official Claude Code is missing',
      agent_auth_failed: '官方代理认证失败 / Agent authentication failed',
      agent_rate_limited: '供应商限流或额度不足 / Provider quota or rate limit',
      agent_endpoint_incompatible: '所选端点不兼容官方代理协议 / Endpoint incompatible with the selected CLI',
      agent_request_timeout: '官方代理超过时间上限 / Agent deadline exceeded',
      agent_request_failed: '官方代理请求失败 / Agent request failed',
      agent_incomplete: '官方代理未报告正常结束 / Agent did not complete',
      model_test_failed: '测试失败 / Test failed'
    };
    try {
      const result = await request('experiment/test-api', {profile_id: profileId});
      const http = /^model_request_failed_http_(\d+)$/.exec(result.code);
      const detail = details[result.code] || (http ? `服务返回 HTTP ${http[1]} / Service returned HTTP ${http[1]}` : result.code);
      output.textContent = `${result.ok ? '通过 / Passed' : '失败 / Failed'} · ${result.profile_name} · ${result.model} · ${(result.elapsed_ms / 1000).toFixed(1)} s\n${detail}`;
    } catch (error) {
      output.textContent = '测试未完成 / Test did not complete: ' + error.message;
    } finally {
      apiTestBusy = false;
      button.disabled = false;
    }
  };

  function renderSettings() {
    if (!settings) return;
    $('exp-agent-capability').textContent = settings.coding_agents
      ? '生成与复盘均使用官方 coding agent。复盘最多 5 分钟。 / Both stages use an official coding agent. Review limit 5 minutes.'
      : '当前后台尚未加载 coding agent。请勿用旧后台启动新实验。 / Coding agent not loaded; reload the backend before starting.';
    $('exp-test-api').title = '官方 CLI 连通快测，限时 30 秒，不含编码或复盘 / 30-second official CLI connectivity check; no coding or review';
    $('exp-test-api').disabled = apiTestBusy || !settings.api_test_supported || !settings.coding_agents;
    if (!settings.api_test_supported) $('exp-api-test-result').textContent =
      '新功能等待后台重启后启用 / Backend restart required to enable this feature';
    const mode = $('exp-mode').value;
    $('exp-codex-fields').hidden = mode !== 'codex';
    $('exp-api-fields').hidden = mode !== 'api';
    const active = settings.profiles[settings.profile_id];
    $('exp-active-model').textContent = settings.mode === 'codex' ? '生效：Codex 额度 / Active: Codex plan'
      : settings.mode === 'fixture' ? '生效：Mock 软件模型 / Active: software fixture'
      : '生效：' + (active ? active.name : settings.profile_id) + ' / Active profile';
    const host = $('exp-profile-list');
    host.replaceChildren();
    for (const [id, profile] of Object.entries(settings.profiles)) {
      const row = el('div', 'exp-profile');
      row.dataset.active = settings.mode === 'api' && id === settings.profile_id ? 'yes' : 'no';
      const main = el('div', 'exp-profile-main');
      main.append(el('strong', '', profile.name || '（未命名） / (unnamed)'),
        el('small', '', `${PROVIDERS[profile.provider] || profile.provider} · ${profile.model || '未设模型 / no model'} · ` +
          (profile.environment_key_loaded ? '环境 key / env key' : '无 key / no key')));
      row.append(main);
      const edit = el('button', '', draft && draft.id === id ? '正在编辑 / Editing' : '编辑 / Edit');
      edit.type = 'button';
      edit.onclick = () => { loadDraft(id); };
      row.append(edit);
      const remove = el('button', 'danger', '删除 / Delete');
      remove.type = 'button';
      remove.onclick = () => deleteProfile(id, profile.name);
      row.append(remove);
      host.append(row);
    }
    $('exp-form').hidden = !draft;
    $('exp-form-title').textContent = draft && draft.id === null
      ? '新配置：填写名称后保存 / New profile — name it, then save'
      : '编辑配置 / Edit profile';
  }

  function loadDraft(id) {
    const profile = settings.profiles[id];
    draft = {id};
    $('exp-profile-name').value = profile.name || '';
    $('exp-provider').value = profile.provider;
    $('exp-base-url').value = profile.base_url || '';
    $('exp-api-model').value = profile.model || '';
    $('exp-api-reasoning').value = profile.reasoning || settings.reasoning || 'medium';
    $('exp-api-key').value = profile.api_key_env || (profile.provider === 'claude' ? 'ANTHROPIC_API_KEY' : 'ROBOT_MODEL_API_KEY');
    $('exp-key-status').textContent = profile.environment_key_loaded ? '服务端环境密钥可用 / Server key available' : '服务端未设置密钥 / Server key missing';
    renderSettings();
  }

  async function loadSettings() {
    settings = await request('experiment/settings');
    $('exp-mode').value = settings.mode;
    $('exp-codex-model').value = settings.codex_model;
    $('exp-reasoning').value = settings.reasoning;
    if (draft && draft.id !== null && !settings.profiles[draft.id]) draft = null;
    if (!draft && settings.mode === 'api') loadDraft(settings.profile_id);
    else renderSettings();
  }

  async function deleteProfile(id, name) {
    const others = Object.keys(settings.profiles).filter(key => key !== id);
    if (!others.length) return notice('至少要保留一套配置 / Keep at least one profile');
    if (!confirm(`删除配置「${name}」？已保存的 key 一并删除，无法撤销。\nDelete the profile "${name}"? Its saved key goes with it and this cannot be undone.`)) return;
    notice('');
    try {
      settings = await request('experiment/delete-profile',
        {delete_profile_id: id, profile_id: id === settings.profile_id ? others[0] : settings.profile_id, confirmed: true});
      if (draft && draft.id === id) draft = null;
      await loadSettings();
      notice('已删除配置 / Profile deleted');
    } catch (error) { notice(error.message); }
  }

  $('exp-mode').onchange = () => {
    // Switching to API with nothing open would leave Save with no profile to
    // save; open the active profile so the form is visible and Save just works.
    if ($('exp-mode').value === 'api' && !draft && settings) loadDraft(settings.profile_id);
    else renderSettings();
  };
  $('exp-provider').onchange = () => {
    if (draft && draft.id === null) { $('exp-base-url').value = defaultBase($('exp-provider').value); $('exp-api-key').value = $('exp-provider').value === 'claude' ? 'ANTHROPIC_API_KEY' : 'ROBOT_MODEL_API_KEY'; }
  };
  $('exp-new-profile').onclick = () => {
    draft = {id: null};
    $('exp-profile-name').value = '';
    $('exp-provider').value = 'openai';
    $('exp-base-url').value = defaultBase('openai');
    $('exp-api-model').value = '';
    $('exp-api-reasoning').value = 'medium';
    $('exp-api-key').value = 'ROBOT_MODEL_API_KEY';
    $('exp-key-status').textContent = '填写服务端环境变量名 / Enter the server environment variable name';
    renderSettings();
    $('exp-profile-name').focus();
  };
  $('exp-cancel-edit').onclick = async () => { draft = null; notice(''); await loadSettings(); };
  bind('exp-save-settings', async () => {
    const mode = $('exp-mode').value;
    const body = {mode, codex_model: $('exp-codex-model').value, reasoning: $('exp-reasoning').value};
    if (mode === 'api') {
      if (!draft) loadDraft(settings.profile_id);
      Object.assign(body, {provider: $('exp-provider').value, profile_name: $('exp-profile-name').value,
        profile_reasoning: $('exp-api-reasoning').value,
        profile: {base_url: $('exp-base-url').value, model: $('exp-api-model').value, api_key_env: $('exp-api-key').value.trim()}},
        draft.id === null ? {create_profile: true} : {profile_id: draft.id});
    }
    settings = await request('experiment/settings', body);
    draft = null;
    await loadSettings();
    notice('模型配置已保存 / Model settings saved');
  });

  /* --------------------------------------------------- what the agent receives */
  const PROMPT_ROWS = [
    ['api', '可用接口 / Available API', '机器生成：24 个公开函数的签名与语义 / Machine-generated: signatures and semantics'],
    ['observation', '观测 / Observation', '机器生成：机器人状态与相机标定 / Machine-generated: robot state and calibration'],
    ['history', '历史 / History', '机器生成：此前每一版的程序与反馈 / Machine-generated: previous versions and feedback'],
    ['experiment', '实验进度与推荐速度 / Experiment & speed', '第几版、剩余次数、授权状态，以及你填的推荐速度 / Attempt, budget, authorization, and your recommended speed']
  ];

  async function loadPrompt() {
    const summary = $('exp-prompt-summary'), body = $('exp-prompt-body');
    body.replaceChildren();
    summary.textContent = '正在读取 / Loading…';
    try {
      // Before a run exists, preview the first message from what is in the form.
      const owner = experiment.session_id;
      const payload = owner && !['completed','exhausted','stopped'].includes(experiment.status) && experiment.initial ? {}
        : {goal: $('exp-goal').value, criteria: $('exp-criteria').value};
      const data = await request('experiment/preview', payload);
      if (owner !== experiment.session_id) return;
      const context = data.context || {};
      const images = (data.blocks || []).filter(b => b.type === 'image');
      summary.replaceChildren();
      summary.append(el('strong', '', `system ${data.system_chars} 字符 + 任务与指导 ${data.task_message_chars || 0} 字符 + 配套上下文 ${data.context_chars} 字符 + ${images.length} 张相机图像`),
        el('span', '', ' / system → task & guidance → supporting context & images'));
      const table = el('table', 'exp-table');
      for (const [key, label, note] of PROMPT_ROWS) {
        if (context[key] === undefined) continue;
        const row = document.createElement('tr');
        const size = JSON.stringify(context[key]).length;
        row.append(el('th', '', label), el('td', '', `${size} 字符 — ${note}`));
        table.append(row);
      }
      body.append(table);
      const yours = el('div', 'exp-prompt-yours');
      yours.append(el('span', '', '先发送：任务与 AC guidance / Sent first: task & AC guidance'),
        el('pre', '', data.task_message || (context.task || {}).language || '(empty)'));
      body.append(yours);
      fold(body, 'system 消息全文 / Full system message', data.system);
      fold(body, '随后发送：配套上下文 JSON / Sent next: supporting context JSON', context);
    } catch (error) {
      summary.textContent = errorText_({message: error.message});
    }
  }
  $('exp-prompt-refresh').onclick = loadPrompt;

  /* ------------------------------------------------------------ saved cases */
  /* Selection is by NAME: each saved case is a named row you click. The name
     field is only used when saving, so picking and naming never share a box. */
  let presets = [], skillSet = {libraries: []}, selectedPreset = null, pendingReference = null;

  const presetById = id => presets.find(p => p.id === id);
  const TEXT_SUFFIX = /\.(md|markdown|txt|py|json|ya?ml|rst|cfg|ini|toml)$/i;

  function currentMatches(preset) {
    return preset && preset.goal === $('exp-goal').value.trim()
      && preset.criteria === $('exp-criteria').value.trim()
      && (preset.skills || '') === chosenLibrary()
      && Number(preset.speed || 0.05) === Number($('exp-speed').value)
      && Number(preset.reset_speed_factor ?? 0.3) === Number($('exp-reset-speed').value)
      && (preset.record || '') === [...recordWanted].join(',');
  }

  function locked() {
    return referenceFormBusy || !['idle', 'completed', 'exhausted', 'stopped'].includes(experiment.status || 'idle')
      || Boolean(experiment.busy);
  }

  function renderPresets() {
    const host = $('exp-preset-list');
    const filter = $('exp-preset-search').value.trim().toLowerCase();
    const shown = presets.filter(p => !filter || p.name.toLowerCase().includes(filter)
      || (p.goal || '').toLowerCase().includes(filter));
    $('exp-preset-count').textContent = presets.length ? presets.length + ' 个 / saved' : '暂无 / none';
    $('exp-preset-box').hidden = false;
    host.replaceChildren();
    if (!presets.length) {
      host.append(el('p', 'exp-trail-hint', '还没有常用任务。填好上面三步后，在下方「存为常用任务」里命名保存。 / None yet — fill the three steps, then name and save it below.'));
    } else if (!shown.length) {
      host.append(el('p', 'exp-trail-hint', '没有匹配的常用任务 / No case matches that search'));
    }
    for (const preset of shown) {
      const row = el('div', 'exp-preset-row');
      row.dataset.active = preset.id === selectedPreset ? 'yes' : 'no';
      const main = el('button', 'exp-preset-main');
      main.type = 'button';
      main.disabled = locked();
      main.append(el('strong', '', preset.name),
        el('small', '', (preset.goal || '').slice(0, 70) + (preset.skills ? ' · 参考资料 ' + preset.skills : '')));
      main.onclick = () => applyPreset(preset);
      row.append(main);
      const drop = el('button', 'danger', '删除 / Delete');
      drop.type = 'button';
      drop.disabled = locked();
      drop.onclick = () => deletePreset(preset);
      row.append(drop);
      host.append(row);
    }
    const picked = presetById(selectedPreset);
    const named = $('exp-preset-name').value.trim();
    $('exp-preset-save').disabled = locked() || !named || !$('exp-goal').value.trim() || !$('exp-criteria').value.trim();
    $('exp-preset-save').textContent = named && presets.some(p => p.name === named) ? '更新 / Update' : '保存 / Save';
    $('exp-preset-state').textContent = !named ? '填名称后可保存 / Name it to save'
      : picked && !currentMatches(picked) ? `「${picked.name}」已被修改 / "${picked.name}" has unsaved edits` : '';
  }

  function applyPreset(preset) {
    selectedPreset = preset.id;
    $('exp-goal').value = preset.goal;
    $('exp-criteria').value = preset.criteria;
    $('exp-preset-name').value = preset.name;
    $('exp-speed').value = preset.speed || 0.05;
    $('exp-reset-speed').value = preset.reset_speed_factor ?? 0.3;
    recordWanted = new Set((preset.record || '').split(',').map(x => x.trim()).filter(Boolean));
    renderRecordCameras();
    pendingReference = null;
    $('exp-skills-file').value = '';
    if (preset.skills && (skillSet.libraries || []).some(l => l.name === preset.skills)) {
      $('exp-skills-pick').value = preset.skills;
    } else {
      $('exp-skills-pick').value = '';
    }
    renderControls();
  }

  async function deletePreset(preset) {
    if (!confirm(`删除常用任务「${preset.name}」？\n\nDelete the saved case "${preset.name}"?`)) return;
    try {
      presets = (await request('experiment/presets-delete', {id: preset.id, confirmed: true})).presets || [];
      if (selectedPreset === preset.id) selectedPreset = null;
      renderPresets();
    } catch (error) { notice(error.message); }
  }

  async function loadPresets() {
    try { presets = (await request('experiment/presets')).presets || []; renderPresets(); }
    catch (error) { notice(error.message); }
  }

  $('exp-preset-search').oninput = renderPresets;
  $('exp-preset-name').oninput = renderPresets;
  for (const id of ['exp-goal', 'exp-criteria', 'exp-speed', 'exp-reset-speed']) $(id).oninput = renderControls;

  bind('exp-preset-save', async () => {
    const name = $('exp-preset-name').value.trim();
    if (!name) throw Error('先给这个任务起个名字 / Name this case first');
    if (pendingReference) await uploadPendingReference();
    presets = (await request('experiment/presets', {
      name, goal: $('exp-goal').value, criteria: $('exp-criteria').value,
      skills: chosenLibrary(), speed: Number($('exp-speed').value),
      reset_speed_factor: Number($('exp-reset-speed').value),
      record: [...recordWanted].join(',')})).presets || [];
    const saved = presets.find(p => p.name === name);
    selectedPreset = saved ? saved.id : null;
    renderPresets();
    notice('常用任务已保存 / Case saved');
  });

  /* ------------------------------------------------------ reference material */
  const chosenLibrary = () => pendingReference ? pendingReference.label : $('exp-skills-pick').value;

  function readZipEntries(bytes) {
    const view = new DataView(bytes.buffer), text = new TextDecoder();
    let eocd = -1;
    for (let i = bytes.length - 22; i >= 0 && i > bytes.length - 66000; i -= 1) {
      if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) throw Error('这不是一个有效的 zip 文件 / Not a valid zip file');
    let offset = view.getUint32(eocd + 16, true);
    const count = view.getUint16(eocd + 10, true), entries = [];
    for (let i = 0; i < count; i += 1) {
      if (view.getUint32(offset, true) !== 0x02014b50) break;
      const nameLength = view.getUint16(offset + 28, true);
      const extra = view.getUint16(offset + 30, true), comment = view.getUint16(offset + 32, true);
      const name = text.decode(bytes.subarray(offset + 46, offset + 46 + nameLength));
      entries.push({name, bytes: view.getUint32(offset + 24, true)});
      offset += 46 + nameLength + extra + comment;
    }
    return entries;
  }

  function renderSkillChoice() {
    const preview = $('exp-skills-preview'), picker = $('exp-skills-pick');
    picker.disabled = locked() || Boolean(pendingReference);
    $('exp-skills-choose').disabled = locked();
    preview.replaceChildren();
    if (pendingReference) {
      const head = el('div', 'exp-attach-chosen');
      head.append(el('strong', '', '已选择 / Chosen: ' + pendingReference.label),
        el('small', '', `${pendingReference.keep.length} 个文本文件 / text files · ${pendingReference.drop.length} 个跳过 / skipped · ${Math.round(pendingReference.size / 1024)} KB`));
      const clear = el('button', 'quiet', '取消选择 / Clear');
      clear.type = 'button';
      clear.disabled = locked();
      clear.onclick = () => { pendingReference = null; $('exp-skills-file').value = ''; renderSkillChoice(); renderPresets(); };
      head.append(clear);
      preview.append(head);
      const list = el('div', 'exp-skills-list');
      for (const entry of pendingReference.keep.slice(0, 40)) {
        const row = el('div', 'exp-skill-row');
        row.append(el('strong', '', entry.name), el('small', '', entry.bytes + ' B'));
        list.append(row);
      }
      if (pendingReference.keep.length > 40) list.append(el('p', 'exp-trail-hint', `…另有 ${pendingReference.keep.length - 40} 个 / more`));
      for (const entry of pendingReference.drop.slice(0, 8)) {
        list.append(el('p', 'exp-skill-skipped', '将忽略 / Ignored: ' + entry.name));
      }
      preview.append(list);
      preview.append(el('p', 'exp-trail-hint', '保存常用任务或开始实验时上传 / Uploaded when you save the case or start the experiment'));
      return;
    }
    const name = picker.value;
    const library = (skillSet.libraries || []).find(l => l.name === name);
    if (!library) {
      preview.append(el('p', 'exp-trail-hint', '本次不使用参考资料 / This run carries no reference material'));
      return;
    }
    preview.append(el('p', 'exp-records-path', `${library.file_count} 个文件 · ${Math.round((library.bytes || 0) / 1024)} KB · ${library.path}`));
    const list = el('div', 'exp-skills-list');
    for (const file of (library.files || []).slice(0, 40)) {
      const row = el('div', 'exp-skill-row');
      row.append(el('strong', '', file.title || file.file), el('small', '', file.file));
      list.append(row);
    }
    preview.append(list);
  }

  $('exp-skills-choose').onclick = () => $('exp-skills-file').click();
  $('exp-skills-pick').onchange = () => { pendingReference = null; renderSkillChoice(); renderPresets(); };
  async function addReferenceFiles(incoming) {
    const input = $('exp-skills-file');
    let files = Array.from(incoming);
    if (!files.length || locked()) return;
    referenceFormBusy = true;
    renderControls();
    notice('');
    try {
      const isZip = files.length === 1 && /\.zip$/i.test(files[0].name);
      if (pendingReference && (isZip || pendingReference.bytes)) throw Error('先清除已有选择再添加 ZIP / Clear the selection before adding a ZIP');
      if (!isZip && pendingReference?.files) files = [...pendingReference.files, ...files];
      const first = files[0];
      const size = files.reduce((total, file) => total + file.size, 0);
      if (files.length === 1 && /\.zip$/i.test(first.name)) {
        if (size > 8 * 1024 * 1024) throw Error('ZIP 最大 8 MiB / ZIP limit is 8 MiB');
        const bytes = new Uint8Array(await first.arrayBuffer());
        const entries = readZipEntries(bytes).filter(e => !e.name.endsWith('/'));
        const usable = e => TEXT_SUFFIX.test(e.name) && !e.name.split('/').some(p => p.startsWith('.'));
        const keep = entries.filter(usable), drop = entries.filter(e => !usable(e));
        if (!keep.length) throw Error('这个 ZIP 里没有可用的文本文件 / This ZIP has no usable text files');
        pendingReference = {label: first.name, size, keep, drop, bytes};
      } else {
        if (!files.every(f => /\.md$/i.test(f.name))) {
          throw Error('请选择一个 ZIP，或只选 .md 文件 / Choose one ZIP or only .md files');
        }
        if (size > 24 * 1024 * 1024) throw Error('这组文件超过 24 MiB / Batch exceeds 24 MiB');
        const names = new Set();
        const keep = [];
        for (const file of files) {
          if (file.name.startsWith('.') || /[\\/]/.test(file.name)) throw Error('无效文件名 / Invalid filename · ' + file.name);
          if (names.has(file.name)) throw Error('文件名重复 / Duplicate filename · ' + file.name);
          if (file.size > 256 * 1024) throw Error('文件超过 256 KiB / File exceeds 256 KiB · ' + file.name);
          names.add(file.name);
          keep.push({name: file.name, bytes: file.size});
        }
        const label = files.length === 1 ? first.name : first.name + ' +' + (files.length - 1);
        pendingReference = {label, size, keep, drop: [], files};
      }
    } catch (error) {
      notice(error.message);
    } finally {
      input.value = '';
      referenceFormBusy = false;
      renderControls();
    }
  };

  $('exp-skills-file').onchange = () => addReferenceFiles($('exp-skills-file').files);
  for (const type of ['dragenter', 'dragover']) $('exp-meta-drop').addEventListener(type, event => {
    event.preventDefault(); event.dataTransfer.dropEffect = locked() ? 'none' : 'copy';
  });
  $('exp-meta-drop').addEventListener('drop', event => {
    event.preventDefault(); if (!locked()) addReferenceFiles(event.dataTransfer.files);
  });

  async function uploadPendingReference() {
    const selection = pendingReference;
    let body;
    if (selection.files) {
      const markdown = [];
      const decoder = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true});
      for (const file of selection.files) {
        const bytes = await file.arrayBuffer();
        let content;
        try { content = decoder.decode(bytes); }
        catch { throw Error('文件需要使用 UTF-8 编码 / Save the file as UTF-8 · ' + file.name); }
        markdown.push({name: file.name, content});
      }
      body = {markdown_files: markdown};
    } else {
      let binary = '';
      for (let i = 0; i < selection.bytes.length; i += 0x8000) {
        binary += String.fromCharCode.apply(null, selection.bytes.subarray(i, i + 0x8000));
      }
      body = {name: selection.label.replace(/\.zip$/i, ''), archive_base64: btoa(binary)};
    }
    const value = await request('experiment/skills', body);
    pendingReference = null;
    renderSkills(value, value.active);
  }

  /* -------------------------------------------------------- stored libraries */
  function renderSkills(value, chosen = $('exp-skills-pick').value) {
    skillSet = value;
    const picker = $('exp-skills-pick');
    picker.replaceChildren();
    const none = document.createElement('option');
    none.value = ''; none.textContent = '不使用参考资料 / No reference material';
    picker.append(none);
    for (const library of value.libraries || []) {
      const option = document.createElement('option');
      option.value = library.name;
      option.textContent = `${library.name} · ${library.file_count} 个文件`;
      picker.append(option);
    }
    const names = (value.libraries || []).map(l => l.name);
    picker.value = names.includes(chosen) ? chosen : (value.active || '');
    const state = $('exp-skills-state');
    if (state) state.textContent = value.installed
      ? `启用中 / Active · ${value.active} · ${value.file_count} 个文件` : '未启用 / None active';
    const host = $('exp-skills-libraries');
    if (host) {
      host.replaceChildren();
      if (!(value.libraries || []).length) {
        host.append(el('p', 'exp-trail-hint', '暂无已保存的参考资料 / No saved reference libraries'));
      }
      for (const library of value.libraries || []) {
        const row = el('div', 'exp-profile');
        row.dataset.active = library.active ? 'yes' : 'no';
        const main = el('div', 'exp-profile-main');
        main.append(el('strong', '', library.name),
          el('small', '', `${library.file_count} 个文件 · ${Math.round((library.bytes || 0) / 1024)} KB · ${new Date((library.installed_s || 0) * 1000).toLocaleString()}`));
        row.append(main);
        const drop = el('button', 'danger', '删除 / Delete');
        drop.type = 'button';
        drop.onclick = async () => {
          if (!confirm(`删除参考资料「${library.name}」？\n\nDelete the reference material "${library.name}"?`)) return;
          try { renderSkills(await request('experiment/skills-remove', {confirmed: true, name: library.name})); }
          catch (error) { notice(error.message); }
        };
        row.append(drop);
        host.append(row);
      }
    }
    renderSkillChoice();
  }
  async function loadSkills() {
    try { renderSkills(await request('experiment/skills')); } catch (error) { notice(error.message); }
  }

  /* ------------------------------------------------------- recording toggles */
  let cameraNames = [], recordWanted = new Set();

  function renderRecordCameras() {
    const host = $('exp-record-cameras');
    host.replaceChildren();
    if (!cameraNames.length) {
      host.append(el('p', 'exp-trail-hint', '未检测到相机 / No cameras reported'));
      return;
    }
    for (const name of cameraNames) {
      const label = el('label', 'exp-check');
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = recordWanted.has(name);
      box.disabled = locked();
      box.onchange = () => {
        if (box.checked) recordWanted.add(name); else recordWanted.delete(name);
        renderPresets();
      };
      label.append(box, document.createTextNode(name));
      host.append(label);
    }
  }

  async function loadCameras() {
    try {
      const state = await request('state');
      const caps = state.capabilities || {};
      cameraNames = caps.cameras || [];
      renderRecordCameras();
    } catch (error) { /* the control panel reports connection problems already */ }
  }

  /* ----------------------------------------------------------- record archive */
  const RECORD_STATUS = {completed: 'Agent 已结束 / Agent ended', exhausted: '八次额度用尽 / Budget exhausted',
    stopped: '人工结束 / Ended by operator', error: '出错 / Error', waiting_operator: '等待人工 / Waiting',
    waiting_reset: '等待复位 / Waiting for reset', interrupted: '重启中断 / Interrupted'};

  let recordRows = [], recordPicked = new Set();

  function visibleRecords() {
    const query=$('exp-records-search').value.trim().toLowerCase();
    return recordRows.filter(row=>!query || [row.goal,row.criteria,row.operator_summary,...(row.tags || [])].join(' ').toLowerCase().includes(query));
  }
  function renderRecordBulk() {
    const count = recordPicked.size;
    $('exp-records-selected').textContent = count ? `已选 ${count} 条 / ${count} selected` : '未选择 / none selected';
    for (const id of ['exp-records-tag', 'exp-records-delete']) $(id).disabled = !count;
    const all = $('exp-records-all'), eligible = visibleRecords().filter(r => !r.locked).length;
    all.disabled = !eligible;
    all.checked = count > 0 && count === eligible;
    all.indeterminate = count > 0 && count < eligible;
  }

  function renderRecords() {
    const host = $('exp-records'), matches=visibleRecords();
    const eligible=new Set(matches.filter(row=>!row.locked).map(row=>row.session_id));
    recordPicked=new Set([...recordPicked].filter(id=>eligible.has(id)));
    host.replaceChildren();
    $('exp-records-path').textContent = recordRows.length
      ? '目录 / Directory: ' + (recordRows[0].directory || '').replace(/\/[^/]+$/, '') : '';
    if (!recordRows.length) {
      host.append(el('p', 'exp-trail-hint', '尚无实验记录 / No records yet'));
      renderRecordBulk();
      return;
    }
    if(!matches.length) host.append(el('p','exp-trail-hint','没有匹配的记录，请调整搜索词。 / No matching runs. Try a different search.'));
    for (const row of matches) {
      const box = el('details', 'exp-record-row');
      const outcome=row.completion_report?.outcome;
      const failed=outcome==='failure' || row.status==='error';
      box.dataset.success=row.succeeded?'yes':failed?'no':'unknown';
      const summary = el('summary');
      const pick = document.createElement('input');
      pick.type = 'checkbox';
      pick.className = 'exp-record-pick';
      pick.checked = recordPicked.has(row.session_id);
      pick.disabled = row.locked;
      if (row.locked) pick.title = '实验进行中，先结束才能删除 / Still running; end it before deleting';
      pick.onclick = event => {
        event.stopPropagation();
        if (pick.checked) recordPicked.add(row.session_id); else recordPicked.delete(row.session_id);
        renderRecordBulk();
      };
      summary.append(pick,
        el('span', 'exp-record-when', new Date((row.updated_s || 0) * 1000).toLocaleString()),
        el('span', `chat-tag ${failed && !row.succeeded ? 'error' : ''}`, row.succeeded ? 'AI 报告成功 / AI reported success' : failed ? '未完成 / Not complete' : row.locked ? '进行中 / In progress' : '结果未确认 / Outcome unknown'),
        el('span', 'exp-version-sum', row.goal || '(no goal)'));
      for (const tag of row.tags || []) summary.append(el('span', 'exp-record-tag', tag));
      if ((row.videos || []).length) summary.append(el('span', 'exp-record-meta', '🎥 ' + row.videos.length));
      summary.append(el('span', 'exp-record-meta',
        `${row.versions} 版 · ${RECORD_STATUS[row.status] || row.status}${row.synthetic ? ' · Mock' : ''}${row.active ? ' · 当前 / current' : ''}`));
      const body = el('div', 'exp-version-body');
      body.append(el('p', 'exp-records-path', '路径 / Path: ' + row.directory));
      const meta = row.record_summary || {};
      const refs = meta.references || {status:'unknown', names:[]};
      body.append(el('p', '', `计次 / Attempts ${row.attempts}/8 · 程序 / Programs ${meta.programs ?? row.versions} · 成功版 / Successful ${(meta.success_versions || []).join(', ') || '—'} · Meta ${refs.status}: ${(refs.names || []).join(', ')}`));
      body.append(el('p', '', `${meta.reason_code || row.status} · ${meta.reason || ''}`));
      if (row.operator_summary) summary.append(el('span', 'exp-summary-preview', row.operator_summary));
      const summaryInput = document.createElement('textarea'); summaryInput.value = row.operator_summary || '';
      summaryInput.setAttribute('aria-label', '实验者总结 / Operator summary');
      const summarySave = el('button', '', '保存总结 / Save summary');
      summarySave.disabled = !['completed','exhausted','stopped'].includes(row.status);
      summarySave.onclick = async () => {
        summarySave.disabled = true;
        try { await request('experiment/summary', {session_id:row.session_id, summary:summaryInput.value}); await loadRecords(); }
        catch(error) { notice(error.message); summarySave.disabled = false; }
      };
      body.append(summaryInput, summarySave);
      const actions = el('div', 'actions');
      const open = el('button', '', '查看记录 / View record');
      open.type = 'button';
      open.onclick = async () => {
        open.disabled = true;
        try {
          const full = await request('experiment/record?id=' + encodeURIComponent(row.session_id));
          for (const version of full.versions || []) {
            const replay = el('button', '', `复位重跑 / Rerun ${version.version} ${version.program_id || ''}`);
            const video = document.createElement('input'); video.type = 'checkbox';
            const label = el('label', 'exp-check', '录像 / Record'); label.append(video);
            replay.disabled = version.status !== 'finished' || experiment.busy ||
              (experiment.session_id !== row.session_id && !['idle','completed','exhausted','stopped'].includes(experiment.status));
            replay.onclick = event => replayVersion(event, version, row.session_id, full, video.checked);
            body.append(replay, label);
            for (const program of version.programs || []) appendProgramVideos(body, program, row.session_id);
            for (const replay of version.replays || []) appendProgramVideos(body, replay, row.session_id);
            for (const [camera, video] of Object.entries(version.programs ? {} : (version.videos || {}))) {
              const clip = el('div', 'exp-video');
              clip.append(el('strong', '', `${version.version} · ${camera}`));
              if (video.written) {
                const player = document.createElement('video');
                player.controls = true;
                player.preload = 'none';
                player.src = `/api/hardware/experiment/video?session=${encodeURIComponent(row.session_id)}&file=${encodeURIComponent(video.file)}`;
                clip.append(player);
                clip.append(el('small', '', `${video.frames} 帧 · ${video.seconds}s · ${video.fps}fps`));
              } else {
                clip.append(el('small', 'chat-error', '未写入 / not written' + (video.error ? ' · ' + video.error : '')));
              }
              body.append(clip);
            }
          }
          fold(body, '完整记录 / Full record', full, true);
        } catch (error) { body.append(el('p', 'chat-error', errorText_({message: error.message}))); }
        finally { open.disabled = false; }
      };
      const download = el('a', 'exp-download', '导出 zip / Export zip');
      download.href = '/api/hardware/experiment/export?id=' + encodeURIComponent(row.session_id);
      download.download = row.session_id + '.zip';
      const drop = el('button', 'danger', '删除记录 / Delete record');
      drop.type = 'button';
      drop.onclick = async () => {
        if (!confirm(`删除这次实验的全部记录和图像？无法撤销。\n${row.goal}\n\nDelete this run's records and images? This cannot be undone.`)) return;
        drop.disabled = true;
        try { await request('experiment/records-delete', {id: row.session_id, confirmed: true}); await loadRecords(); }
        catch (error) { notice(error.message); drop.disabled = false; }
      };
      actions.append(open, download, drop);
      body.append(actions);
      box.append(summary, body);
      host.append(box);
    }
    renderRecordBulk();
  }

  let recordsSequence = 0;
  async function loadRecords() {
    const sequence = ++recordsSequence;
    try {
      const rows = (await request('experiment/records')).records || [];
      if (sequence !== recordsSequence) return;
      recordRows = rows;
      const live = new Set(recordRows.filter(r=>!r.locked).map(r => r.session_id));
      recordPicked = new Set([...recordPicked].filter(id => live.has(id)));
      renderRecords();
    } catch (error) {
      if(sequence!==recordsSequence)return;
      recordRows=[];recordPicked.clear();renderRecordBulk();
      $('exp-records-path').textContent='';
      $('exp-records').replaceChildren(el('p','studio-guidance','历史记录未能读取 / Run history unavailable · '+error.message));
    }
  }

  $('exp-records-all').onchange = () => {
    // Never select a run that is still in progress; it cannot be deleted.
    recordPicked = $('exp-records-all').checked
      ? new Set(visibleRecords().filter(r => !r.locked).map(r => r.session_id)) : new Set();
    renderRecords();
  };
  bind('exp-records-tag', async () => {
    const tags = $('exp-records-tags').value.split(',').map(t => t.trim()).filter(Boolean);
    recordRows = (await request('experiment/records-tag',
      {ids: [...recordPicked], tags, confirmed: true})).records || [];
    renderRecords();
    notice(tags.length ? '标签已更新 / Tags applied' : '标签已清除 / Tags cleared');
  });
  bind('exp-records-delete', async () => {
    const ids = [...recordPicked];
    if (!confirm(`删除所选 ${ids.length} 条实验记录及其图像和录像？无法撤销。\n\nDelete ${ids.length} selected runs with their images and videos? This cannot be undone.`)) return;
    recordRows = (await request('experiment/records-delete-many', {ids, confirmed: true})).records || [];
    recordPicked = new Set();
    renderRecords();
    notice(`已删除 ${ids.length} 条记录 / Deleted ${ids.length} records`);
  });
  $('exp-records-refresh').onclick = loadRecords;
  $('exp-records-search').oninput = renderRecords;

  /* ---------------------------------------------------------------------- poll */
  async function refresh(force = false) {
    if (refreshing && !force) return;
    const sequence = ++refreshSequence;
    refreshing = true;
    try {
      let next;
      try {next=await request('experiment/state',undefined,pollHeaders);}
      catch (error) {
        if (sequence !== refreshSequence) return;
        experimentReadIssue=readDelay(error);
        experimentStatusError=true; ++deskSequence; deskState=null; deskAutoReadAttempted=false; deskReading=false; deskReadPhase='waiting';
        renderControls();return;
      }
      if (sequence !== refreshSequence) return;
      lastExperimentPoll=Date.now();experimentReadIssue='';
      experimentLoaded = true;
      experimentStatusError = false;
      const changed = next.session_id !== experiment.session_id;
      if (changed) {
        $('exp-versions').replaceChildren();
        clearTimeout(replayTimer); replayTimer = null; shown = 0;
        lastDeskState = null; deskReadAt = 0; deskReadError = '';
        if (deskGrantPending) finishDeskGrantPrompt(false, '实验已切换，请刷新设备状态 / Experiment changed; refresh device status');
        $('exp-note').value = '';
        for (const id of ['exp-note-status','exp-unlock-result','exp-prompt-body','exp-prompt-summary']) $(id).textContent = '';
        if (next.goal) $('exp-goal').value = next.goal;
        if (next.criteria) $('exp-criteria').value = next.criteria;
      }
      const settled = experiment.busy && !next.busy;
      const deskSettled = deskBusy() && !deskBusy(next);
      if (changed || deskSettled || deskBusy(next)) { ++deskSequence; deskAutoReadAttempted = false; deskReading = false; deskState = null; deskReadPhase = 'waiting'; }
      if (deskState && Date.now() - deskReadAt >= 10000) {
        deskState = null; deskReadPhase = 'expired';
      }
      experiment = next;
      render();
      // A finished run is a new archive entry; refresh the list once, not per poll.
      if ((changed || settled) && !$('history-panel').hidden && $('exp-records-card').open) loadRecords();
      if (!deskBusy(next) && next.desk_panel_supported && !unlockingJoints && (!deskAutoReadAttempted || !deskReading && Date.now()-deskLastAttempt >= 3000) && (!$('experiment-panel').hidden || !$('recovery-panel').hidden)) {
        deskAutoReadAttempted = true;
        readDeskStatus().catch(() => {});
      }
    } finally { if (sequence === refreshSequence) refreshing = false; }
  }

  document.addEventListener('studio-panel',event=>{
    if (['experiment-panel','recovery-panel','setup-panel','history-panel'].includes(event.detail)) refresh(true).catch(e=>notice(e.message));
    if(event.detail==='history-panel') loadRecords();
  });

  $('studio-stage-link').onclick=e=>{e.preventDefault();openStudioPanel(e.currentTarget.hash.slice(1),true);};
  buildFlow();
  render();
  loadSettings().catch(error => notice(error.message));
  loadPresets();
  loadSkills();
  loadCameras();
  if (!$('history-panel').hidden) loadRecords();
  refresh().catch(error => notice(error.message));
  setInterval(() => {
    if (document.hidden) return;
    if (['experiment-panel','recovery-panel','setup-panel','history-panel','cap-panel'].some(id=>!$(id).hidden)) refresh().catch(error => { $('exp-now-detail').textContent = error.message; });
    else if (experiment.desk_panel_supported && state && !runtimePollStale && !state.hand_busy && !state.cap_running &&
        !state.capabilities.busy && !calling && !unlockingJoints && !deskReading && Date.now()-deskLastAttempt>=3000)
      readDeskStatus().catch(()=>{});
  }, 1200);
})();
