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
    START:   {cx: 46, cy: 33, w: 72, h: 30, shape: 'pill', kind: 'terminal', one: "Start"},
    SETUP:   {x: 100, y: 14, w: 146, h: 38, kind: 'human', en: 'Prepare scene & task'},
    CLICK:   {x: 262, y: 14, w: 146, h: 38, kind: 'human', en: 'Start the experiment'},
    SNAP:    {x: 424, y: 14, w: 172, h: 38, kind: 'machine', en: 'Freeze initial state'},
    RESET:   {x: 132, y: 104, w: 196, h: 42, kind: 'human', en: 'Prepare props & safety'},
    CONFIRM: {cx: 230, cy: 196, w: 168, h: 58, shape: 'diamond', kind: 'human', en: 'Return authorized?'},
    WAIT:    {x: 415, y: 175, w: 170, h: 42, kind: 'human', en: 'Waiting — no dispatch'},
    RETURN:  {x: 132, y: 248, w: 196, h: 42, kind: 'machine', en: 'Arm/gripper reset & verify'},
    OBSERVE: {x: 415, y: 248, w: 196, h: 42, kind: 'machine', en: 'Fresh observation'},
    PLAN:    {x: 132, y: 316, w: 196, h: 42, kind: 'machine', en: 'Agent analyses feedback'},
    CODE:    {x: 132, y: 384, w: 196, h: 42, kind: 'machine', en: 'Write this version'},
    GATE:    {cx: 230, cy: 478, w: 168, h: 58, shape: 'diamond', kind: 'machine', en: 'Machine check passed?'},
    RUN:     {x: 132, y: 530, w: 196, h: 42, kind: 'machine', en: 'Authorize & execute'},
    RESULT:  {x: 132, y: 598, w: 196, h: 42, kind: 'machine', en: 'Check result; faults first'},
    POST:    {x: 132, y: 666, w: 196, h: 42, kind: 'machine', en: 'Agent records POST'},
    SUCCESS: {cx: 230, cy: 760, w: 168, h: 58, shape: 'diamond', kind: 'machine', en: 'Task complete?'},
    BUDGET:  {cx: 230, cy: 854, w: 168, h: 58, shape: 'diamond', kind: 'machine', en: 'Eight versions used?'},
    SKIP_RESET: {x: 415, y: 316, w: 170, h: 42, kind: 'machine', en: 'No motion: skip reset'},
    NEXT:    {x: 132, y: 906, w: 196, h: 42, kind: 'machine', en: 'Next version, keep evidence'},
    DONE:    {x: 415, y: 800, w: 170, h: 42, kind: 'machine', en: 'Archive results'},
    END:     {cx: 500, cy: 900, w: 84, h: 30, shape: 'pill', kind: 'terminal', one: "End"}
  };
  // Group adjacent recorded events into readable stages; event IDs stay intact.
  const FLOW_STAGES = [
    {id:'setup', nodes:['START','SETUP','CLICK'], zh:"Prepare scene & task", en:'Prepare scene & task', kind:'human'},
    {id:'capture', nodes:['SNAP'], zh:"Capture initial state", en:'Capture initial state', kind:'machine'},
    {id:'authorize', nodes:['RESET','CONFIRM','WAIT'], zh:"Safety check & authorize reset", en:'Safety check & authorize reset', kind:'human'},
    {id:'return', nodes:['RETURN'], zh:"Reset arm & gripper · verify", en:'Reset arm & gripper · verify', kind:'machine'},
    {id:'observe', nodes:['OBSERVE','SKIP_RESET'], zh:"Read fresh observation", en:'Read fresh observation', kind:'machine'},
    {id:'generate', nodes:['PLAN','CODE'], zh:"Analyse & write program", en:'Analyse & write program', kind:'machine'},
    {id:'check', nodes:['GATE'], zh:"Validate · revise if rejected", en:'Validate · revise if rejected', kind:'machine'},
    {id:'execute', nodes:['RUN'], zh:"Execute the checked program", en:'Execute the checked program', kind:'machine'},
    {id:'review', nodes:['RESULT','POST','SUCCESS'], zh:"Save feedback & assess outcome", en:'Save feedback & assess outcome', kind:'machine'},
    {id:'next', nodes:['BUDGET','NEXT'], zh:"Next version · up to eight", en:'Next version · up to eight', kind:'machine'},
    {id:'done', nodes:['DONE','END'], zh:"Archive results", en:'Archive results', kind:'terminal'}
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
      group.append(make('title', {}, step.nodes.map(id => NODES[id].en || NODES[id].one).join(' → ')),
        make('rect', {class:'exp-shape', x:44, y, width:272, height:39, rx:10}),
        make('text', {class:'exp-stage-number', x:60, y:y+25}, String(i+1).padStart(2,'0')),
        make('text', {class:'exp-label', x:196, y:y+25, 'text-anchor':'middle'}, step.en));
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
      make('text', {class:'exp-branch-label', x:16, y:570}, "No motion measured. Reset can be skipped."),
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
    idle: ["Describe the task, prepare the scene, then start.", 'Describe the task, prepare the scene, then start.'],
    capturing: ["Freezing the initial state. No motion is sent.", 'Freezing the initial state. No motion is sent.'],
    waiting_reset: ["Prepare props and clear held objects/contact, then authorize arm and gripper reset.", 'Prepare props and clear held objects/contact, then authorize arm and gripper reset.'],
    retrying: ["This version is uncounted; repair using the original observation.", 'This version is uncounted; repair using the original observation.'],
    returning: ["Restoring the recorded initial arm position and gripper opening.", 'Restoring the recorded initial arm position and gripper opening.'],
    observing: ["Reading a fresh observation of the scene you just confirmed.", 'Reading a fresh observation of the scene you just confirmed.'],
    generating: ["The agent is analysing and writing this version. Machine checks run before dispatch.", 'The agent is analysing and writing this version. Machine checks run before dispatch.'],
    executing: ["The runtime is executing this version.", 'The runtime is executing this version.'],
    handling_fault: ["Attempt stopped. Inspect the fault in Safety & recovery.", 'Attempt stopped. Inspect the fault in Safety & recovery.'],
    feedback: ["Saving results, trajectory and images.", 'Saving results, trajectory and images.'],
    reviewing: ["The agent is reading the feedback and fresh images.", 'The agent is reading the feedback and fresh images.'],
    paused: ["Dispatch is paused. Pause is not an emergency stop. Confirm a reset to continue.", 'Dispatch is paused. Pause is not an emergency stop. Confirm a reset to continue.'],
    interrupted: ["The process restarted. Nothing was replayed — inspect the device, then confirm a reset.", 'The process restarted. Nothing was replayed — inspect the device, then confirm a reset.'],
    waiting_operator: ["The agent asked for help, or the run stopped. Resolve it, then confirm a reset.", 'The agent asked for help, or the run stopped. Resolve it, then confirm a reset.'],
    error: ["The experiment stopped on an error. Nothing is dispatched until you confirm a reset.", 'The experiment stopped on an error. Nothing is dispatched until you confirm a reset.'],
    completed: ["Agent ended the experiment", "Ending does not imply success; inspect the outcome evidence."],
    exhausted: ["All eight versions have been executed. A ninth is never dispatched.", 'All eight versions have been executed. A ninth is never dispatched.'],
    stopped: ["You ended this experiment.", 'You ended this experiment.']
  };
  const ACTORS = {idle: "Not started", human: "Your turn",
    machine: "Machine working", done: "Finished", error: "Needs attention"};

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
      host.append(el('span', 'exp-trail-hint', "Steps appear here in order as the run advances"));
      return;
    }
    trail.forEach((item, index) => {
      if (index) host.append(el('span', 'exp-trail-sep', '←'));
      const node = NODES[item.node] || {};
      const chip = el('span', 'exp-trail-chip', node.one || node.en || item.node);
      chip.dataset.depth = String(index);
      chip.dataset.kind = node.kind || 'machine';
      chip.title = (node.en || '') + ' · ' + new Date((item.time || 0) * 1000).toLocaleTimeString();
      host.append(chip);
    });
    if (catching) host.append(el('span', 'exp-trail-catching',
      `Replaying ${shown}/${steps().length}`));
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
    ok:       ["AI reported success", "Explicit success and evidence; not independently verified"],
    unverified: ["Outcome unknown", "End signal without explicit success and evidence"],
    failed:   ["Not complete", "Program finished, task did not"],
    crashed:  ["Program error", "The program raised"],
    blocked:  ["Blocked", "The agent asked for help"],
    pending:  ["Awaiting review", "Executed, awaiting the verdict"],
    running:  ["Running", "Executing now"],
    empty:    ["Not executed", '']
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
      ? `${used}/8 attempts · ${programs} programs · ${won} successful versions · ${experiment.synthetic?"Software fixture":"Physical"}`
      : "Eight versions v00–v07";
  }

  const RECORDS = [['pre_a', "PRE-A · Root cause & change"],
                   ['pre_b', "PRE-B · Predictions & risks"],
                   ['post', "POST · Outcome analysis"]];

  const REPLAY_STATUS = {
    returning:"Resetting", observing:"Observing", executing:"Running",
    finished:"Program finished", execution_failed:"Execution failed",
    reset_failed:"Reset failed", paused:"Paused", interrupted:"Interrupted",
    error:"Error"
  };

  async function replayVersion(event, entry, sessionId, record = experiment, recordGlobal = false, recordDepth = false) {
    event.preventDefault();
    event.stopPropagation();
    if (event.currentTarget.disabled || replaySubmitting) return;
    const body = {session_id:sessionId, version:entry.version, expected_attempt:record.attempts,
      expected_replays:(entry.replays || []).length, confirmed:true, record_global:recordGlobal, ...(recordDepth && experiment.recording_channels?.includes("depth")?{record_global_depth:true}:{})};
    if (!window.confirm(`Reset arm and gripper and run archived ${entry.version} once? Restore the scene and clear held objects first.`)) return;
    replaySubmitting = true;
    renderControls();
    try {
      await request('experiment/replay', body);
      notice(`Replay requested for ${entry.version}`);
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
    if (failure) $('exp-model-failure').textContent = [failure.phase === 'review' ? "Review" : "Generation",
      failure.harness, failure.version, failure.program_id, failure.status, failure.code, failure.http_status ? 'HTTP '+failure.http_status : '', Number(failure.elapsed_s).toFixed(1)+' s', failure.request_id].filter(Boolean).join(' · ');
    $('exp-retry-model').hidden = !experiment.model_retry_supported;
    $('exp-retry-model').textContent = failure?.phase === 'review' ? "Retry original review (no motion)" : "Retry generation and continue (may move)";
    $('exp-retry-init').hidden = !experiment.initialization_retry_available;
    $('exp-retry-review').hidden = !experiment.review_retry_supported;
    $('exp-retry-review').disabled = !experimentLoaded || experimentStatusError || !!experiment.busy;
    $('exp-reset-speed').disabled = !['idle','completed','exhausted','stopped'].includes(experiment.status);
    if (experiment.same_scene_retry && experiment.status === 'generating') {
      $('exp-now-detail').textContent = "Repairing this version using the original observation; no budget charge or reset.";
    }
  }
  function appendProgramVideos(host, program, sessionId) {
    for (const [camera, video] of Object.entries(program.videos || {})) {
      host.append(el('small', '', `${program.program_id || ''} · ${camera}`));
      if (video.written) {
        const player = document.createElement('video'); player.controls = true; player.preload = 'none';
        player.src = `/api/hardware/experiment/video?session=${encodeURIComponent(sessionId)}&file=${encodeURIComponent(video.file)}`;
        host.append(player);
      } else host.append(el('small', 'chat-error', "Recording unavailable: " + (video.error || '')));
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
    $('exp-version-count').textContent = `${experiment.attempts || 0}/8 · ${versions.reduce((n,v)=>n+(v.programs||[v]).length,0)} programs`;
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
      const replayButton = el('button', 'exp-replay', `Rerun ${entry.program_id||""}`);
      const replayVideo = document.createElement('input'); replayVideo.type = 'checkbox';
      const replayVideoLabel = el('label', 'exp-check', "Global color");
      replayVideoLabel.append(replayVideo);
      replayVideoLabel.onclick = event => event.stopPropagation();
      replayButton.type = 'button';
      replayButton.setAttribute('aria-label', `Reset and rerun ${entry.version}`);
      replayButton.dataset.finished = String(entry.status === 'finished');
      const sessionId = experiment.session_id;
      replayButton.onclick = event => replayVersion(event, entry, sessionId, experiment, replayVideo.checked);
      const replayTools=el('span','exp-replay-tools');
      replayTools.append(replayVideoLabel);
      if(experiment.recording_channels?.includes("depth")){
        const depth=document.createElement('input'), label=el('label','exp-check','Global depth');depth.type='checkbox';
        label.append(depth);label.onclick=e=>e.stopPropagation();replayTools.append(label);
        replayButton.onclick=e=>replayVersion(e,entry,sessionId,experiment,replayVideo.checked,depth.checked);
      }
      replayTools.append(replayButton);
      summary.append(el('span', 'exp-version-id', entry.version),
        el('span', `chat-tag ${['failed', 'crashed'].includes(outcome) ? 'error' : ''}`, VERDICTS[outcome][0]), replayTools,
        el('span', 'exp-version-sum', entry.reason || ''));
      const latestReplay = entry.replays?.at(-1);
      if (latestReplay) summary.append(el('span', 'exp-version-sum', "Last replay · " +
        (REPLAY_STATUS[latestReplay.status] || latestReplay.status)));
      const body = el('div', 'exp-version-body');
      if (entry.motion) body.append(el('p', '', `${entry.counted?"Counted":"Uncounted"} · ${entry.motion.classification} · joint ${entry.motion.max_joint_travel_rad.toFixed(5)} rad · TCP ${entry.motion.max_initial_tcp_delta_m.toFixed(5)} m`));
      if (entry.programs) for (const program of entry.programs) {
        const detail = el('details', 'exp-program'); detail.dataset.program = program.program_id;
        detail.append(el('summary', '', `${program.program_id} · ${program.counted===null?"Pending":program.counted?"Counted":"Uncounted"} · ${program.reason||""}`));
        for (const [key, label] of RECORDS) if (program[key]) detail.append(el('strong', '', label), el('p', '', program[key]));
        detail.append(el('pre', '', program.source || ''));
        if (program.feedback) detail.append(feedbackBody(el('div', 'chat-body'), program.feedback));
        appendProgramVideos(detail, program, sessionId);
        body.append(detail);
      }
      if (entry.failure) body.append(el('p', 'exp-rejected', faultText(entry.failure)));
      if (entry.rejected) body.append(el('p', 'exp-rejected',
        `Bounced by the machine check ${entry.rejected} time(s) before passing; no attempt spent`));
      if (!entry.programs) {
      for (const [key, label] of RECORDS) {
        const record = el('div', 'exp-record');
        record.dataset.kind = key;
        if (!entry[key]) record.dataset.missing = 'yes';
        record.append(el('span', '', label),
          el('p', '', entry[key] || "The model did not provide this record"));
        body.append(record);
      }
      const source = el('details', 'exp-source');
      source.append(el('summary', '', `Program executed for ${entry.version}`),
        el('pre', '', entry.source || ''));
      body.append(source);
      if (entry.feedback) {
        body.append(el('strong', '', "Execution trace"));
        body.append(feedbackBody(el('div', 'chat-body'), entry.feedback));
      }
      }
      for (const replay of entry.replays || []) {
        const row = el('div', 'exp-record');
        const detail = replay.reason || replay.failure?.kind;
        row.append(el('span', '', "Replay · " + new Date(replay.requested_s * 1000).toLocaleTimeString()),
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
    ["Joint angles · rad", s => (s.joint_positions || {}).primary, v => v.map(n => n.toFixed(4)).join('  ')],
    ["TCP position · m", s => ((s.end_effector_poses || {}).primary || {}).position, v => v.map(n => n.toFixed(4)).join('  ')],
    ["TCP quaternion wxyz", s => ((s.end_effector_poses || {}).primary || {}).quaternion_wxyz, v => v.map(n => n.toFixed(4)).join('  ')],
    ["Gripper opening", s => (s.gripper_positions || {}).primary, v => Number(v).toFixed(3)],
    ["Base frame", s => s.base_frame, v => String(v)]
  ];

  function renderInitial() {
    const initial = experiment.initial, table = $('exp-initial-table');
    $('exp-initial').textContent = initial ? JSON.stringify(initial.observation, null, 2) : "Not captured";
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
      row.append(el('th', '', "Device binding"),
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
      image.alt = "Initial scene · " + item.camera;
      image.loading = 'lazy';
      figure.append(image, el('figcaption', '', item.camera));
      images.append(figure);
    }
  }

  function faultText(failure) {
    if (!failure) return '';
    if (failure.kind === 'user_safety_stop') return "This run stopped. Check the cause in Desk and resolve the hazard on site. Status & recovery shows the current recovery item and joint brakes.";
    if (failure.kind === 'controller_fault') {
      if (failure.mode_change_requested === false) return "Controller reflex stopped this attempt. Studio did not request a mode change. Inspect the scene and Safety & recovery. Motion remains blocked until recovery is verified and you authorize the next step.";
      if (!failure.programming) return "Controller reflex recorded. Inspect Safety & recovery for the current device state.";
      // Older records can contain a real mode-change receipt. Preserve its historical meaning.
      const mode = failure.programming;
      return "Attempt failed: controller reflex. " +
        (mode.ok ? "Programming verified. Resolve the fault and reset manually; restore Execution/FCI readiness in the device panel before the next authorization."
          : "Programming not confirmed; inspect and switch in the device panel. " + errorText_({message: mode.error || 'desk_programming_not_confirmed'})) +
        (mode.cleanup_warning ? ' ' + errorText_({message: mode.cleanup_warning}) : '');
    }
    return "Attempt failed: stop cause or motion outcome is unconfirmed. Remain stopped and inspect Desk and the scene.";
  }

  const TRAIL = {
    operator_note: ["Scene note saved (no motion authorization)", 'human'],
    reset_skipped_no_motion: ["No motion: reset authorization skipped", 'event'],
    execution_fault_handled: ["Execution fault handling", 'event'],
    human_desk_action: ["Device operation from this page", 'human'],
    human_started_experiment: ["You started the experiment", 'human'],
    human_unlocked_controller: ["Legacy: controller error recovery", 'human'],
    human_joint_unlock_result: ["Joint unlock result", 'human'],
    human_reset_authorized: ["You authorized return and the next version", 'human'],
    human_reset_confirmed: ["You confirmed the scene reset", 'human'],
    human_requested_arm_return: ["You asked the arm to return", 'human'],
    arm_return_result: ["Reset result", 'human'],
    pause_requested: ["You paused dispatch", 'human'],
    human_ended_experiment: ["You ended the experiment", 'end']
  };

  function renderTrail() {
    const host = $('exp-trail'), entries = experiment.interventions || [];
    host.replaceChildren();
    if (!entries.length) {
      host.append(el('li', 'exp-trail-empty', "No interventions recorded yet"));
    }
    for (const entry of entries) {
      const [label, kind] = TRAIL[entry.kind] || [entry.kind, 'event'];
      const item = el('li');
      item.dataset.kind = kind;
      item.append(el('strong', '', label),
        el('small', '', new Date(entry.time * 1000).toLocaleString() +
          (entry.before_attempt !== undefined ? ` · before version ${entry.before_attempt}` : '')));
      if (entry.kind === 'human_desk_action') item.append(el('p', '', deskResult(entry.receipt)));
      if (entry.kind === 'human_joint_unlock_result') item.append(el('p', '', unlockResult(entry.receipt)));
      if (entry.note) item.append(el('p', '', entry.note));
      if (entry.kind === 'execution_fault_handled') item.append(el('p', '', faultText(entry.result)));
      if (entry.result && entry.kind !== 'execution_fault_handled') item.append(el('p', '', (entry.result.ok ? "OK" : "Not completed") +
        (entry.result.error ? ' · ' + errorText_(entry.result.error) : '')));
      const gripper = entry.result?.gripper_return;
      if (gripper) item.append(el('p', '', "Gripper opening: " +
        "target " + (gripper.target_position * 80).toFixed(2) + " mm · measured " +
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
      button.title = !experiment.version_replay_supported ? "Reload backend to enable replay"
        : button.disabled ? "Available when idle" : button.getAttribute('aria-label');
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
    const deviceMessage={desk_recovery_pending:"Resolve the current Desk recovery.",
      desk_execution_required:"Switch to Execution to start.",
      desk_fci_inactive:"Enable FCI to start.",
      desk_brakes_locked:"Joint brakes are not all unlocked."}[deviceBlocker];
    if (deviceMessage) $('exp-start').disabled=true;
    const oldModelBackend = typeof settings !== 'undefined' && settings && settings.mode !== 'fixture' && !settings.coding_agents;
    if (oldModelBackend) $('exp-start').disabled = true;
    const startBlocker = oldModelBackend ? "Reload the backend before starting a coding-agent experiment" : missingGripper
      ? "Cannot start: the saved fixed pose has no gripper opening. Complete the fixed start settings first."
      : fixed?.required && !fixed.configured
        ? "Cannot start: save a valid fixed start pose first." : deviceMessage || (terminal && emptyTask ? "Add a goal and success criterion." : terminal && invalidSpeed ? "Speed factors must be above 0 and at most 1." : '');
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
        ? "Invalid one-time start. Record it again."
        : queue.reference ? "One-time start for the next run · " + queue.reference.sha256.slice(0, 12)
        : fixed?.configured ? "Next run uses the fixed start"
        : "Save the fixed start first";
    }
    $('exp-start-blocker').textContent = startBlocker;
    $('exp-start-blocker').hidden = !terminal || !startBlocker;
    $('studio-device-link').hidden = !terminal || !deviceMessage;
    $('exp-start-config').hidden = !(missingGripper || fixed?.required && !fixed.configured);
    if ($('exp-fixed-initial')) {
      $('exp-fixed-initial').hidden = !fixed?.required;
      $('exp-fixed-initial-status').textContent = missingGripper ? "Save the fixed pose again to include gripper opening" : fixed?.configured
        ? "Saved · " + new Date(fixed.reference.timestamp_s * 1000).toLocaleString() +
          ' · ' + fixed.reference.sha256.slice(0, 12)
        : fixed?.error ? errorText_({message: fixed.error}) : "Not saved; waiting for you to position the arm";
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
    $('exp-confirm').textContent = !experimentLoaded ? "Loading service status" : !resetSupported ? "Reload backend to enable arm & gripper reset" : exhausted ? "Final assessment only"
      : assistanceRequest() && experiment.attempts > 0 ? "Submit note, reset arm & gripper, reassess (moves)"
      : experiment.attempts > 0 ? "授权机械臂和夹爪复位并进入下一版（会运动） / Authorize arm & gripper reset, next version (moves)"
      : experiment.initial_position ? "Return to fixed start, reset gripper & begin (moves)"
      : "Confirm initial scene & first version";
    const assistance = assistanceRequest();
    $('exp-assistance').hidden = !assistance;
    $('exp-assistance').textContent = assistance ?
      "Agent requests more information: " + assistance.reason + '\nAgent is waiting for information: ' + assistance.reason +
      "Evidence cited by the agent: " + (assistance.evidence || '—') +
      "Answer the question in the note below. Return alone adds no scene information; reassessment may still request assistance." : '';
    $('exp-return').disabled = !waiting || !resetTarget || !resetSupported;
    renderRecoveryButtons();
    $('exp-desk-update').hidden = !experimentLoaded || !!experiment.execution_fci_supported;
    renderDeskPanel();
    for (const id of ['exp-retry-model','exp-retry-review','exp-retry-init'])
      $(id).disabled=!experimentLoaded || experimentStatusError || !!experiment.busy;
    $('exp-sample-status').textContent=experimentStatusError ?
      "Last known progress · "+sampleTime(lastExperimentPoll) : '';
    $('studio-run-setup').hidden = !terminal;
    $('studio-current-goal').hidden = terminal;
    $('studio-current-goal').textContent = terminal ? '' : experiment.goal || "Loading current task";
    $('exp-start').hidden = !terminal;
    $('exp-pause').hidden = terminal || experiment.status==='paused';
    $('exp-end').hidden = terminal;
    $('exp-pause').disabled = terminal;
    $('exp-end').disabled = terminal || experiment.status==='ending';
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
      if(dest){route.href='#'+dest;route.textContent=dest==='exp-settings'?"Model settings →":dest==='recovery-panel'?"View recovery →":"View cameras →";}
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
      const message=value.tool ? "Latest agent activity · "+value.tool+' · '+sampleTime(value.time*1000)
        : "Waiting for first tool call";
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
    $('exp-now-title').textContent = configurationError ? "Model configuration error" : protocolError ? "Invalid assistance request" : title;
    $('exp-now-detail').textContent = (configurationError ? "End this experiment to edit model settings; no automatic retry or dispatch." : protocolError ? "The model failed to identify an external problem. Stopped; no manual motion authorization is requested." : detail) + (experiment.reason ? '\n' + errorText_({message: experiment.reason}) : '');
    if(experiment.error_category==='camera'){
      const failure=experiment.camera_failure||{};
      $('exp-now-title').textContent="Camera observation interrupted";
      $('exp-now-detail').textContent="No valid fresh camera frame. Reauthorizing return does not fix the camera. Restore acquisition before continuing; no motion is dispatched.\n"+(failure.camera||'camera')+' · '+(failure.reason||'camera_stream_unavailable');
    }
    if (experiment.reason === 'model_response_validation_failed') {
      $('exp-now-title').textContent = "Model output validation failed";
      $('exp-now-detail').textContent = "Three correction attempts failed; no new program was dispatched or attempt consumed.\n" +
        ((experiment.gate || {}).last_error || '');
    }
    if (experiment.fault_handling && experiment.status === 'waiting_operator') {
      $('exp-now-title').textContent = experiment.fault_handling.kind==='user_safety_stop' ? "Run stopped. Check the work area." : "Run interrupted. Operator action needed.";
      $('exp-now-detail').textContent = faultText(experiment.fault_handling);
    }
    const assistance = assistanceRequest();
    if (assistance) {
      $('exp-now-title').textContent = "Agent requested information";
      $('exp-now-detail').textContent = assistance.reason + '\n' +
        (assistance.phase === 'generate' ? "No new action program or grasp was dispatched." :
          "Post-execution review requested assistance; inspect this attempt.") +
        "Evidence cited by the agent: " + (assistance.evidence || '—');
    }
    if (experiment.status === 'completed') {
      const report = experiment.completion_report || {outcome: 'unknown'};
      $('exp-now-title').textContent = report.outcome === 'success' ? "AI reported success (not independently verified)" :
        report.outcome === 'failure' ? "Ended; task incomplete" : "Ended; outcome unknown";
      $('exp-now-detail').textContent = (experiment.reason || '') + "Outcome evidence: " + (report.evidence || "Not provided");
    }
    if (experiment.active_replay_version) {
      $('exp-now-title').textContent = experiment.active_replay_version + "Replay · " +
        (REPLAY_STATUS[experiment.status] || experiment.status);
    }
    $('exp-device').textContent = !experiment.session_id ? "Idle"
      : (experiment.synthetic ? 'Mock' : "Live") + ' · ' + (experiment.attempts || 0) + ' / 8';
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
    $('exp-note-status').textContent = "Note saved for the next model request; no motion authorized or started.";
  });
  let unlockingJoints = false, deskState = null;
  // Display only. Recovery controls use deskState, which is invalidated when busy.
  let lastDeskState = null;
  let deskGrantPending = false;
  let deskReadPhase = 'waiting', deskReadError = '', deskReadAt = 0, deskAutoReadAttempted = false, deskLastAttempt = 0, deskReading = false, deskSynthetic = false;
  let deskReadScope, deskReadGeneration;
  function currentDeskReading() {
    return !runtimePollStale && deskReadScope===state?.experiment_scope && deskReadGeneration===state?.job_generation && Date.now()-deskReadAt<10000 ? deskState : null;
  }
  window.consoleDesk={current:currentDeskReading,generation:()=>deskReadGeneration,sampledAt:()=>deskReadAt,checking:()=>unlockingJoints || deskReading,changing:()=>unlockingJoints,read:readDeskStatus,updateButtons:renderRecoveryButtons};
  function showDeskGrantPrompt() {
    deskGrantPending = true;
    const dialog = $('exp-desk-grant-dialog');
    dialog.dataset.phase = 'waiting';
    $('exp-desk-grant-title').replaceChildren(el('span', '', 'Return to Desk and click Grant'));
    $('exp-desk-grant-instructions').hidden = false;
    $('exp-desk-grant-status').textContent = "Waiting for Desk to grant control, up to about 30 seconds…";
    $('exp-desk-grant-close').hidden = true;
    if (!dialog.open) dialog.showModal();
    $('exp-desk-grant-status').focus();
  }
  function finishDeskGrantPrompt(acquired, detail = '') {
    deskGrantPending = false;
    const dialog = $('exp-desk-grant-dialog');
    if (acquired) { dialog.close(); return; }
    dialog.dataset.phase = 'error';
    $('exp-desk-grant-title').replaceChildren(el('span', '', 'Control acquisition not confirmed'));
    $('exp-desk-grant-instructions').hidden = true;
    $('exp-desk-grant-status').textContent = detail + "Close this dialog and refresh device status. If control is still not acquired, request it again and promptly click Grant in Desk.";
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
    if (!value) return "No result";
    let text = value.ok && value.brake_state === 'Unlocked'
      ? value.synthetic ? "Mock unlock only; not physical evidence"
        : value.already_unlocked ? "Joints already unlocked (Desk verified)"
        : "Unlock successful: Desk verified all joint brakes released"
      : "Unlock not confirmed: " + errorText_({message: value.error});
    if (value.rejection_details && value.rejection_details.length) text += ' · ' + value.rejection_details.map(code => errorText_({message: code})).join('; ');
    if (value.cleanup_warning) text += ' · ' + errorText_({message: value.cleanup_warning});
    return text;
  }
  const DESK_ACTIONS = {
    unlock: ["Unlock joints","Is the work area clear and safe for releasing the joint brakes?"],
    acquire: ["Acquire control", "Request control for this service; click Grant in Desk."],
    programming: ["Switch to Programming", "Confirm switching the stopped robot to Programming? No automatic unlock or return."],
    execution: ["Execution & enable FCI", "Confirm manual reset is complete, the fault is resolved and the workspace is clear. Switch to Execution and automatically enable FCI after device checks. No automatic return or experiment start."],
    enable_fci: ["Enable FCI", "Confirm it is safe to activate the external control interface. This does not start an experiment or return motion."],
    controller_recover: ["Recover controller errors", "Confirm the cause of contact/collision is resolved and device error recovery is safe. This does not release an emergency stop or clear the experiment fault latch."],
    confirm_recovery: ["Confirm current recovery", "Confirm you have inspected the scene and addressed the cause requiring human action. Only acknowledge the displayed recovery, without automatic unlock or resume:"]
  };
  function deskResult(value) {
    if (!value) return "No result";
    const action = {set_mode_programming:'programming', set_mode_execution:'execution'}[value.operation] || value.operation;
    const title = (DESK_ACTIONS[action] || [action === 'release' ? "Release control" : "Device action"])[0];
    if (action==='controller_recover' && value.ok && value.command_sent===false &&
        value.mode_name==='idle' && value.has_errors===false)
      return "Controller already idle and error-free. No recovery command was sent.";
    let text = (value.synthetic ? "Synthetic: " : '') + title + '：' +
      (value.ok ? "Device verified success" : "Not completed or unconfirmed");
    if (action==='release' && value.ok && value.ownership_after==='unowned')
      return "Released. Desk reports no holder. To use Franka Desk, take control in its open page.";
    if (action === 'execution' && value.mode_result) {
      text = (value.synthetic ? "Synthetic: " : '') +
        (value.mode_result.ok ? "Execution verified" : "Execution not confirmed") + '\n' +
        (!value.fci_result ? "FCI activation not attempted"
          : value.fci_result.ok ? "FCI verified Active"
          : "FCI activation unconfirmed. Refresh Desk status first.");
    }
    if (value.operating_mode) text += ' · ' + value.operating_mode;
    if (value.fci) text += ' · FCI ' + value.fci;
    if (value.error) text += ' · ' + errorText_({message: value.error});
    if (value.rejection_details && value.rejection_details.length) text += ' · ' + value.rejection_details.map(code => errorText_({message: code})).join('; ');
    return text;
  }
  // A button with no blocking reason is available. Use the same decision for painting
  // and dispatch, including after a blocking confirmation dialog.
  function recoveryButtonState(checkingOwnRequest=false, runtime=state) {
    const d=currentDeskReading(), caps=runtime?.capabilities;
    const mode=d?.operating_mode, brakes=d?.brake_state, fci=d?.fci;
    const control=d?.has_control===true?'release':'acquire';
    const execution=mode==='Execution' && fci==='Inactive'?'enable_fci':'execution';
    const waiting="Awaiting current device readings";
    const pending="Resolve the current Desk recovery first";
    const noMode="Unavailable in this operating mode";
    const common=!experimentLoaded || experimentStatusError || !experiment.desk_panel_supported || !caps ||
      runtimePollStale || Date.now()-lastRuntimePoll>=10000 || Date.now()-lastExperimentPoll>=10000 ? waiting :
      (unlockingJoints && !checkingOwnRequest) || calling || window.studioManualBusy?.() ? "Another console request is in progress" :
      deskBusy() || runtime.hand_busy || runtime.cap_running ? "The experiment is using the station. Wait for it to finish." :
      caps.busy ? "The Runtime is in use. Wait for the current operation to finish." : null;
    const sample=common || (monitorControlPage && !window.studioLeaseReady() && "Reconnecting the control page") || (!d && waiting);
    const change=sample || (caps?.motion_enabled && "Revoke motion authorization first");
    const ordinary=mode==='Programming' || mode==='Execution';
    const clear=d?.recovery===null;
    const connection=runtime?.connection;
    const native=connection?.status==='error' && connection.error_details?.message==='robot_not_idle' ?
      connection.error_details.details?.robot_state : null;
    const fresh=stamp=>Number.isFinite(stamp) && Date.now()-stamp*1000>=0 && Date.now()-stamp*1000<10000;
    const measured=native && fresh(native.timestamp_s) && typeof native.has_errors==='boolean';
    const recoverable=measured && (native.mode_name==='reflex' || native.mode_name==='idle' && native.has_errors);
    const healthy=connection?.robot_state && ['state_read','observation_read'].includes(connection.status) && fresh(connection.checked_at_s);
    const moving=measured && ['move','guiding','automatic_error_recovery'].includes(native.mode_name) &&
      "Wait for motion or recovery to finish";
    const reason={
      status:common || (deskReading && "Status read in progress"),
      acquire:change || (d?.has_control!==false && "Acquisition not required or ownership unknown"),
      release:sample || (d?.has_control!==true && "No verified control to release"),
      programming:change || moving || (mode==='Programming' && "Already in Programming") || (mode!=='Execution' && noMode),
      unlock:sample || moving || (brakes==='Unlocked' && "Joints already unlocked") || (!ordinary && noMode) ||
        (!clear && pending) || (!['Locked','Mixed'].includes(brakes) && waiting),
      confirm_recovery:change || (!d?.recovery && "No Desk recovery to acknowledge") ||
        ((d.confirmable!==true || !d.recovery_view_id) && "This recovery cannot be acknowledged here"),
      controller_recover:change || (!ordinary && noMode) || (!clear && pending) || (!recoverable && (
        healthy || measured && native.mode_name==='idle' && !native.has_errors ? "No current controller error" :
        measured ? "Controller recovery does not apply to this stop or motion state" :
        "Awaiting a fresh controller reading")),
    };
    const run=change || moving || (recoverable && "Resolve the controller error first") || (!ordinary && noMode) || (!clear && pending) ||
      (brakes!=='Unlocked' && "Joints must be verified unlocked") ||
      (!['Active','Inactive'].includes(fci) && waiting);
    reason.enable_fci=run || (mode!=='Execution' && noMode) || (fci==='Active' && "FCI already active");
    reason.execution=run || (mode==='Execution' && "Already in Execution") ||
      (!experiment.execution_fci_supported && "Combined operation unavailable");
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
    $('exp-desk-status').textContent=deskReading?'Reading Desk…':'Refresh device status';
    $('exp-desk-acquire').textContent=owned===true?'Release control':owned===false?'Acquire control':'Control';
    $('exp-desk-execution').textContent=execution==='enable_fci'?'Enable FCI':current?.operating_mode==='Execution' && current.fci==='Active'?'In Execution · FCI active':'Execution & enable FCI';
    $('exp-desk-control-hint').hidden=!!reason.acquire;
    const summary=$('exp-controller-state');
    const description=reason.controller_recover || "Recoverable controller error detected";
    if (summary.textContent!==description) summary.textContent=description;
  }

  function renderDeskPanel() {
    let title, detail, badge, tone = 'ready';
    const monitorBusy = experimentLoaded && !experimentStatusError && experiment.desk_panel_supported && deskBusy();
    if (experimentStatusError) {
      title = "Experiment reading unavailable"; badge = "Awaiting update"; tone = 'busy';
      detail = experimentReadIssue+" · Last update "+sampleTime(lastExperimentPoll)+
        "Showing last known progress. Motion may continue. Retrying the status read.";
    } else if (!experimentLoaded) {
      title = "Connecting to the Runtime"; badge = "Connecting"; tone = 'loading';
      detail = "Loading experiment status. Please wait.";
    } else if (!experiment.desk_panel_supported) {
      title = "Runtime update required"; badge = "Unavailable"; tone = 'error';
      detail = "This backend does not support device recovery. Reload after ending the experiment.";
    } else if (deskBusy() && experiment.status === 'handling_fault') {
      title = "Device recovery in progress"; badge = "Recovery first"; tone = 'busy';
      detail = "Studio is reading the stop cause. Motion stays blocked. No mode change or automatic recovery is requested.";
    } else if (deskBusy()) {
      const stage = NODES[STAGE[experiment.status]?.node];
      title = stage?.en ? stage.en : "Experiment running";
      badge = "Recovery busy"; tone = 'busy';
      detail = "The monitor shows the latest measurements and their timestamps. Desk will be queried again when recovery becomes available.";
    } else if (deskReadPhase === 'loading') {
      title = "Reading device status"; badge = "Reading"; tone = 'loading';
      detail = "Reading mode, brakes and recovery information. No recovery or motion is requested.";
    } else if (unlockingJoints) {
      title = "Waiting for the confirmed operation"; badge = "Processing"; tone = 'loading';
      detail = "Wait for the operation result below; do not submit again.";
    } else if (deskReadPhase === 'busy') {
      title = "Device busy"; badge = "Busy"; tone = 'busy';
      detail = "An operation is in progress. Device status will refresh automatically.";
    } else if (deskReadPhase === 'sign-in') {
      title='Desk sign-in required'; badge='Sign in'; tone='waiting';
      detail=(deskReadError ? deskReadError+' ' : '')+'Open Manual control and select Sign in to Desk. Camera viewing stays available.';
    } else if (deskReadPhase === 'session') {
      title='Reconnecting to the Runtime'; badge='Retrying'; tone='busy';
      detail='Studio will read Desk again when the current Runtime session is available. No device command was sent.';
    } else if (deskReadPhase === 'error') {
      title = "Device status unavailable"; badge = "Check connection"; tone = 'error';
      detail = deskReadError + " · Retrying the status read automatically. Device condition is unknown.";
    } else if (deskReadPhase === 'expired') {
      title = "Device reading expired"; badge = "Stale"; tone = 'busy';
      detail = "Automatically resampling FCI, mode and ownership.";
    } else if (deskState && deskState.recovery) {
      title = "Desk recovery pending"; badge = "Your turn"; tone = 'busy';
      detail = deskState.confirmable
        ? "Open Safety & recovery and resolve the physical cause before confirming the displayed recovery."
        : "This fault requires a dedicated recovery procedure, not a generic confirmation.";
    } else if (deskState?.control_status === 'unowned' && deskState.has_control===false) {
      title="No control holder"; badge="Available";
      detail="Choose Acquire control here to use Studio, or take control in the open Franka Desk page. Releasing Studio control does not assign it to a Desk browser.";
    } else if (deskState?.control_status === 'this_session' && deskState.has_control===true) {
      title="Studio holds control"; badge=deskSynthetic?"Simulation":"Verified";
      detail="Desk confirms this Runtime owns control. Operating mode and motion interlocks still apply.";
    } else if (deskState?.control_status === 'other_session') {
      title = "Another session holds control"; badge = "Transfer needed"; tone = 'busy';
      detail = "The holder name does not show whether that session is still open. Request control and confirm Grant in the holding Desk session.";
    } else if (deskState) {
      title = "Current device state"; badge = deskSynthetic ? "Simulation" : "Desk sampled";
      detail = "Desk reading only. Motion requires a fresh, idle, error-free robot state.";
    } else {
      title = "Waiting for device status"; badge = "Pending"; tone = 'loading';
      detail = "Studio automatically reads Desk status when the station is idle.";
    }
    const safetyRead=$('studio-recovery-read');
    if(safetyRead){
      const fresh=currentDeskReading();
      safetyRead.textContent=tone==='ready' && fresh && !experimentStatusError && !unlockingJoints ?
        "Joint brakes · "+(fresh.brake_state || "Not reported")+". No pending Desk recovery prompt." : title;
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
        readings.push("TCP XYZ (m)  " + position.map(x => x.toFixed(3)).join(' · '));
      if (Number.isFinite(opening)) readings.push("Gripper  " + (opening * 80).toFixed(1) + ' mm');
      runtimeReading.textContent = readings.length && Number.isFinite(connection?.checked_at_s)
        ? [ (state.capabilities?.synthetic ? 'Mock · ' : '') + "Last sample · " +
          new Date(connection.checked_at_s * 1000).toLocaleString(), ...readings ].join('\n')
        : "No runtime measurement yet";
    }
    const stateHost = $('exp-desk-state');
    const historical = monitorBusy || deskReadPhase === 'expired';
    const reading = experimentStatusError ? null : historical ? lastDeskState : deskState;
    stateHost.hidden = !reading;
    $('exp-desk-stamp').hidden = !reading && !monitorBusy;
    $('exp-desk-stamp').textContent = reading
      ? (deskSynthetic ? 'Mock · ' : '') +
        (historical ? "Previous Desk reading · " : "Desk read at · ") +
        new Date(deskReadAt).toLocaleString()
      : "No Desk reading on this page yet. It will load when available.";
    if (reading) {
      const modes = {Programming:"Programming", Execution:"Execution", SafetyRecovery:"Safety recovery", SelfTest:"Self-test", Undefined:"Not ready"};
      const brakes = {Locked:"Locked", Unlocked:"Unlocked", Mixed:"Mixed"};
      const unknown = "Not reported";
      const values = [["Mode", modes[reading.operating_mode] || reading.operating_mode || unknown],
        ["Brakes", brakes[reading.brake_state] || reading.brake_state || unknown],
        ["FCI", {Active:"Active", Inactive:"Inactive"}[reading.fci] || reading.fci || unknown],
        ["This session", reading.has_control === true ? "Acquired" : reading.has_control === false ? "Not acquired" : unknown],
        ["Registered holder", reading.control_status === 'unowned' ? "Unowned"
          : reading.control_owner ? reading.control_owner + (reading.control_status === 'other_session' ? " · Other session" : '') : unknown]];
      stateHost.replaceChildren(...values.map(([label, value]) => {
        const item = el('div', 'desk-metric'); item.append(el('span', '', label), el('strong', '', value)); return item;
      }));
    }
    $('exp-desk-recovery-summary').hidden = !deskState || !deskState.recovery;
    if (deskState && deskState.recovery) {
      const r = deskState.recovery;
      $('exp-desk-recovery-details').textContent = [errorText_({message:r.type}),
        ...(r.safetyErrors || r.safeInputs || []).map(code => errorText_({message:code})),
        ...(r.joints ? ["Joints: " + r.joints.join(', ')] : [])].join('\n');
    }

  }
  function setDeskReadIssue(error) {
    // Use the backend reason. Other conflict responses can require operator attention.
    const busy = ['station_busy', 'safety_interlock: station_busy', 'experiment_busy', 'cap_session_busy',
      'cap_session_busy; pause and wait for completion', 'status_sample_busy'].includes(error.serverCode);
    const code=error.serverCode || error.message;
    const signIn=['desk_credentials_missing','desk_authentication_failed'].includes(code);
    const session=['current_session_required','session_changed','experiment_session_changed','panel_lease_expired'].includes(code);
    deskState = null;
    deskReadPhase = busy ? 'busy' : signIn ? 'sign-in' : session ? 'session' : 'error';
    deskReadError = code==='desk_authentication_failed' ? 'Desk rejected the account or password.' :
      (busy || session || signIn) ? '' : (error.messageZh || error.message);
  }
  async function readDeskStatus() {
    const sequence = ++deskSequence;
    const scope = state?.experiment_scope, generation=state?.job_generation;
    deskReading = true; deskLastAttempt = Date.now();
    if (!deskState && deskReadPhase !== 'busy') deskReadPhase = 'loading';
    deskReadError = ''; deskAutoReadAttempted = true;
    renderControls();
    try {
      const value = await request('desk-operation', {action: 'status'});
      if (sequence !== deskSequence || scope!==state?.experiment_scope || generation!==state?.job_generation) return false;
      if (!value.ok) throw Object.assign(Error(errorText_({message: value.error || 'desk_connection_or_status_failed'})), {serverCode: value.error});
      if (Date.now()-deskLastAttempt>=10000) throw Error("Device sample expired. Reading again.");
      deskState = value.state; deskReadAt = deskLastAttempt; deskReadScope=scope; deskReadGeneration=generation; deskSynthetic = !!value.synthetic;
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
    const label=DESK_ACTIONS[action]?.[0] || (action==='release' ? 'Release control' : 'Desk operation');
    const noCommand=label+" was not sent · ";
    const owner = experiment.session_id, scope=state?.experiment_scope, generation=jobGeneration;
    if (recoveryButtonState().reason[action]) return;
    if (action === 'status') return readDeskStatus();
    const view = deskState;
    if (!['acquire','release'].includes(action) && !window.confirm(DESK_ACTIONS[action][1] +
      (action === 'confirm_recovery' ? '\n' + JSON.stringify(view.recovery, null, 2) : ''))) return;
    unlockingJoints = true;
    const output = $('exp-unlock-result');
    output.dataset.surface=['unlock','controller_recover','confirm_recovery'].includes(action)?'safety':'connection';
    output.textContent = "Checking current device status";
    try {
      const checked=await readDeskStatus();
      if (owner!==experiment.session_id) return;
      if (!checked?.state) {
        const detail=deskReadPhase==='busy' ? "Desk status is busy. Wait for the next reading." :
          deskReadError || "Desk status changed. Check the current reading.";
        output.textContent=noCommand+detail;
        return;
      }
      // A polling snapshot taken during the status read can include that read's own Runtime lease.
      // Sample again after it returns. Never replay a command or reuse confirmation in a new session.
      const latest=await request('state');
      if (owner!==experiment.session_id || scope!==latest.experiment_scope || generation!==latest.job_generation ||
          scope!==state?.experiment_scope || generation!==jobGeneration) {
        output.textContent=noCommand+"The experiment changed. Check the current session.";
        return;
      }
      const why=recoveryButtonState(true,latest).reason[action];
      if (why || (action==='confirm_recovery' && view.recovery_view_id!==checked.state.recovery_view_id)) {
        output.textContent=noCommand+(why || "Device state changed. Review the new reading.");
        return;
      }
      deskState=null;
      if (action==='acquire') showDeskGrantPrompt();
      output.textContent = action==='unlock' ? "Unlock requested. Waiting for Desk to confirm the brake state."
        : "Waiting for device response";
      if (action==='unlock' && checked.state.has_control===false) output.textContent += "Confirm in Desk if a handover request appears.";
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
      const busy=["experiment_busy","station_busy","safety_interlock: station_busy","cap_session_busy; pause and wait for completion"].includes(error.serverCode);
      output.textContent=busy ? noCommand+"Station busy. Wait for the current operation to finish." :
        label+" was not confirmed. "+errorText_({message:error.serverCode || error.message})+" Check the current Desk reading before another request.";
      await readDeskStatus();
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
    if (!confirm("Save this arm and gripper pose as the shared start? Records joints and gripper opening; no motion.")) return;
    await request('initial-position/capture', {confirmed: true});
    await refresh();
  });
  bind('exp-return', async () => {
    await request('experiment/return', {session_id: experiment.session_id, confirmed: true});
  });
  bind('exp-pause', () => request('experiment/pause', {session_id: experiment.session_id}));
  bind('exp-end', () => request('experiment/end', {session_id: experiment.session_id, expected_replay_id: experiment.active_replay_id}));

  /* ------------------------------------------------------------ model settings */
  const PROVIDERS = {openai: 'ChatGPT / OpenAI-compatible', claude: 'Claude Messages'};
  const defaultBase = provider => provider === 'claude' ? 'https://api.anthropic.com/v1' : 'https://api.openai.com/v1';

  $('exp-test-api').onclick = async () => {
    if (!settings || !settings.api_test_supported || apiTestBusy) return;
    const button = $('exp-test-api'), output = $('exp-api-test-result');
    const profileId = settings.profile_id, profile = settings.profiles[profileId];
    apiTestBusy = true;
    button.disabled = true;
    output.textContent = `Testing: ${profile.name} · ${profile.model}…`;
    const details = {
      ok: "Network, authentication and model response passed",
      model_request_timeout: "Connection or response timed out",
      model_connection_failed: "Connection failed; check DNS, network or proxy",
      model_proxy_failed: "Proxy connection failed",
      model_tls_failed: "TLS or certificate verification failed",
      model_transport_failed: "Request transport failed",
      model_configuration_error_key_missing: "Set the API key in the Runtime environment before testing this profile",
      model_configuration_error_key_format: "Invalid API key format",
      model_configuration_error_model_missing: "Model name missing",
      model_configuration_error_request_header: "Invalid request header configuration",
      model_configuration_error_http_401: "Authentication failed (HTTP 401)",
      model_configuration_error_http_403: "Access denied (HTTP 403)",
      invalid_model_json: "Service responded with an invalid format",
      unexpected_model_response: "Model response did not match the test",
      agent_codex_not_installed: "Install the official Codex CLI on the Runtime host and run the test again",
      agent_claude_not_installed: "Install Claude Code on the Runtime host and run the test again",
      agent_auth_failed: "Check the API key configured on the Runtime host and its provider access",
      agent_rate_limited: "Check provider quota or wait for the rate limit to clear",
      agent_endpoint_incompatible: "Check the endpoint and model against the selected provider CLI",
      agent_request_timeout: "Agent deadline exceeded",
      agent_request_failed: "Check the profile endpoint, model access and provider availability before retrying",
      agent_incomplete: "Check the CLI connection and retry the profile test",
      model_test_failed: "Test failed"
    };
    try {
      const result = await request('experiment/test-api', {profile_id: profileId});
      const http = /^model_request_failed_http_(\d+)$/.exec(result.code);
      const detail = details[result.code] || (http ? `Service returned HTTP ${http[1]}` : result.code);
      output.textContent = `${result.ok?"Passed":"Failed"} · ${result.profile_name} · ${result.model} · ${(result.elapsed_ms/1000).toFixed(1)} s\n${detail}`;
    } catch (error) {
      output.textContent = "Test did not complete: " + error.message;
    } finally {
      apiTestBusy = false;
      button.disabled = false;
    }
  };

  let confirmingProfile = null;
  function renderSettings() {
    if (!settings) return;
    $('exp-agent-capability').textContent = settings.coding_agents
      ? "Both stages use an official coding agent. Review limit 5 minutes."
      : "Coding agent not loaded; reload the backend before starting.";
    $('exp-test-api').title = "30-second official CLI connectivity check; no coding or review";
    $('exp-test-api').disabled = apiTestBusy || !settings.api_test_supported || !settings.coding_agents;
    if (!settings.api_test_supported) $('exp-api-test-result').textContent =
      "Backend restart required to enable this feature";
    const mode = $('exp-mode').value;
    $('exp-codex-fields').hidden = mode !== 'codex';
    $('exp-api-fields').hidden = mode !== 'api';
    const active = settings.profiles[settings.profile_id];
    $('exp-active-model').textContent = settings.mode === 'codex' ? "Active: Codex plan"
      : settings.mode === 'fixture' ? "Active: software fixture"
      : "Active: " + (active ? active.name : settings.profile_id) + ' / Active profile';
    const host = $('exp-profile-list');
    host.replaceChildren();
    for (const [id, profile] of Object.entries(settings.profiles)) {
      const row = el('div', 'exp-profile');
      row.dataset.active = settings.mode === 'api' && id === settings.profile_id ? 'yes' : 'no';
      const main = el('div', 'exp-profile-main');
      main.append(el('strong', '', profile.name || "(unnamed)"),
        el('small', '', `${PROVIDERS[profile.provider]||profile.provider} · ${profile.model||"No model"} · ` +
          (profile.environment_key_loaded ? "env key" : "no key")));
      row.append(main);
      const edit = el('button', '', draft && draft.id === id ? "Editing" : "Edit");
      edit.type = 'button';
      edit.onclick = () => { loadDraft(id); };
      row.append(edit);
      const remove = el('button', 'danger', "Delete");
      remove.type = 'button';
      remove.disabled = Object.keys(settings.profiles).length < 2;
      remove.title = remove.disabled ? "Keep at least one profile." : "Review before deleting this profile.";
      remove.onclick = () => {confirmingProfile=id;renderSettings();};
      if(confirmingProfile===id){
        const confirmButton=el('button','danger','Confirm deletion'), cancel=el('button','','Cancel');
        confirmButton.type=cancel.type='button';
        confirmButton.onclick=()=>{confirmButton.disabled=true;confirmingProfile=null;deleteProfile(id);};
        cancel.onclick=()=>{confirmingProfile=null;renderSettings();};
        row.append(el('span','', 'Delete '+profile.name+'? The server environment stays unchanged.'),confirmButton,cancel);
      }else row.append(remove);
      host.append(row);
    }
    $('exp-form').hidden = !draft;
    $('exp-form-title').textContent = draft && draft.id === null
      ? "New profile — name it, then save"
      : "Edit profile";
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
    $('exp-key-status').textContent = profile.environment_key_loaded ? "Server key available" : "Server key missing";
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

  async function deleteProfile(id) {
    const others = Object.keys(settings.profiles).filter(key => key !== id);
    if (!others.length) return notice("Keep at least one profile");
    notice('');
    try {
      settings = await request('experiment/delete-profile',
        {delete_profile_id: id, profile_id: id === settings.profile_id ? others[0] : settings.profile_id, confirmed: true});
      if (draft && draft.id === id) draft = null;
      await loadSettings();
      notice("Profile deleted");
    } catch (error) { renderSettings();notice(error.message); }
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
    $('exp-key-status').textContent = "Enter the server environment variable name";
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
    notice("Model settings saved");
  });

  /* --------------------------------------------------- what the agent receives */
  const PROMPT_ROWS = [
    ['api', "Available API", "Machine-generated: signatures and semantics"],
    ['observation', "Observation", "Machine-generated: robot state and calibration"],
    ['history', "History", "Machine-generated: previous versions and feedback"],
    ['experiment', "Experiment & speed", "Attempt, budget, authorization, and your recommended speed"]
  ];

  async function loadPrompt() {
    const summary = $('exp-prompt-summary'), body = $('exp-prompt-body');
    body.replaceChildren();
    summary.textContent = "Loading…";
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
      summary.append(el('strong', '', `System ${data.system_chars} characters, task and guidance ${data.task_message_chars||0}, context ${data.context_chars}, ${images.length} camera images`),
        el('span', '', ' / system → task & guidance → supporting context & images'));
      const table = el('table', 'exp-table');
      for (const [key, label, note] of PROMPT_ROWS) {
        if (context[key] === undefined) continue;
        const row = document.createElement('tr');
        const size = JSON.stringify(context[key]).length;
        row.append(el('th', '', label), el('td', '', `${size} characters — ${note}`));
        table.append(row);
      }
      body.append(table);
      const yours = el('div', 'exp-prompt-yours');
      yours.append(el('span', '', "Sent first: task & AC guidance"),
        el('pre', '', data.task_message || (context.task || {}).language || '(empty)'));
      body.append(yours);
      fold(body, "Full system message", data.system);
      fold(body, "Sent next: supporting context JSON", context);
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
    $('exp-preset-count').textContent = presets.length ? presets.length + "saved" : "none";
    $('exp-preset-box').hidden = false;
    host.replaceChildren();
    if (!presets.length) {
      host.append(el('p', 'exp-trail-hint', "None yet — fill the three steps, then name and save it below."));
    } else if (!shown.length) {
      host.append(el('p', 'exp-trail-hint', "No case matches that search"));
    }
    for (const preset of shown) {
      const row = el('div', 'exp-preset-row');
      row.dataset.active = preset.id === selectedPreset ? 'yes' : 'no';
      const main = el('button', 'exp-preset-main');
      main.type = 'button';
      main.disabled = locked();
      main.append(el('strong', '', preset.name),
        el('small', '', (preset.goal || '').slice(0, 70) + (preset.skills ? " · Reference material " + preset.skills : '')));
      main.onclick = () => applyPreset(preset);
      row.append(main);
      const drop = el('button', 'danger', "Delete");
      drop.type = 'button';
      drop.disabled = locked();
      drop.onclick = () => deletePreset(preset);
      row.append(drop);
      host.append(row);
    }
    const picked = presetById(selectedPreset);
    const named = $('exp-preset-name').value.trim();
    $('exp-preset-save').disabled = locked() || !named || !$('exp-goal').value.trim() || !$('exp-criteria').value.trim();
    $('exp-preset-save').textContent = named && presets.some(p => p.name === named) ? "Update" : "Save";
    $('exp-preset-state').textContent = !named ? "Name it to save"
      : picked && !currentMatches(picked) ? `"${picked.name}" has unsaved edits` : '';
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
    if (!confirm(`Delete the saved case "${preset.name}"?`)) return;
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
    if (!name) throw Error("Name this case first");
    if (pendingReference) await uploadPendingReference();
    presets = (await request('experiment/presets', {
      name, goal: $('exp-goal').value, criteria: $('exp-criteria').value,
      skills: chosenLibrary(), speed: Number($('exp-speed').value),
      reset_speed_factor: Number($('exp-reset-speed').value),
      record: [...recordWanted].join(',')})).presets || [];
    const saved = presets.find(p => p.name === name);
    selectedPreset = saved ? saved.id : null;
    renderPresets();
    notice("Case saved");
  });

  /* ------------------------------------------------------ reference material */
  const chosenLibrary = () => pendingReference ? pendingReference.label : $('exp-skills-pick').value;

  function readZipEntries(bytes) {
    const view = new DataView(bytes.buffer), text = new TextDecoder();
    let eocd = -1;
    for (let i = bytes.length - 22; i >= 0 && i > bytes.length - 66000; i -= 1) {
      if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) throw Error("Not a valid zip file");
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
      head.append(el('strong', '', "Chosen: " + pendingReference.label),
        el('small', '', `${pendingReference.keep.length} text files · ${pendingReference.drop.length} skipped · ${Math.round(pendingReference.size/1024)} KB`));
      const clear = el('button', 'quiet', "Clear");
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
      if (pendingReference.keep.length > 40) list.append(el('p', 'exp-trail-hint', `…${pendingReference.keep.length-40} more`));
      for (const entry of pendingReference.drop.slice(0, 8)) {
        list.append(el('p', 'exp-skill-skipped', "Ignored: " + entry.name));
      }
      preview.append(list);
      preview.append(el('p', 'exp-trail-hint', "Uploaded when you save the case or start the experiment"));
      return;
    }
    const name = picker.value;
    const library = (skillSet.libraries || []).find(l => l.name === name);
    if (!library) {
      preview.append(el('p', 'exp-trail-hint', "This run carries no reference material"));
      return;
    }
    preview.append(el('p', 'exp-records-path', `${library.file_count} files · ${Math.round((library.bytes||0)/1024)} KB · ${library.path}`));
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
      if (pendingReference && (isZip || pendingReference.bytes)) throw Error("Clear the selection before adding a ZIP");
      if (!isZip && pendingReference?.files) files = [...pendingReference.files, ...files];
      const first = files[0];
      const size = files.reduce((total, file) => total + file.size, 0);
      if (files.length === 1 && /\.zip$/i.test(first.name)) {
        if (size > 8 * 1024 * 1024) throw Error("ZIP limit is 8 MiB");
        const bytes = new Uint8Array(await first.arrayBuffer());
        const entries = readZipEntries(bytes).filter(e => !e.name.endsWith('/'));
        const usable = e => TEXT_SUFFIX.test(e.name) && !e.name.split('/').some(p => p.startsWith('.'));
        const keep = entries.filter(usable), drop = entries.filter(e => !usable(e));
        if (!keep.length) throw Error("This ZIP has no usable text files");
        pendingReference = {label: first.name, size, keep, drop, bytes};
      } else {
        if (!files.every(f => /\.md$/i.test(f.name))) {
          throw Error("Choose one ZIP or only .md files");
        }
        if (size > 24 * 1024 * 1024) throw Error("Batch exceeds 24 MiB");
        const names = new Set();
        const keep = [];
        for (const file of files) {
          if (file.name.startsWith('.') || /[\\/]/.test(file.name)) throw Error("Invalid filename · " + file.name);
          if (names.has(file.name)) throw Error("Duplicate filename · " + file.name);
          if (file.size > 256 * 1024) throw Error("File exceeds 256 KiB · " + file.name);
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
        catch { throw Error("Save the file as UTF-8 · " + file.name); }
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
    none.value = ''; none.textContent = "No reference material";
    picker.append(none);
    for (const library of value.libraries || []) {
      const option = document.createElement('option');
      option.value = library.name;
      option.textContent = `${library.name} · ${library.file_count} files`;
      picker.append(option);
    }
    const names = (value.libraries || []).map(l => l.name);
    picker.value = names.includes(chosen) ? chosen : (value.active || '');
    const state = $('exp-skills-state');
    if (state) state.textContent = value.installed
      ? `Active · ${value.active} · ${value.file_count} files` : "Active · ${value.active} · ${value.file_count} files";
    const host = $('exp-skills-libraries');
    if (host) {
      host.replaceChildren();
      if (!(value.libraries || []).length) {
        host.append(el('p', 'exp-trail-hint', "No saved reference libraries"));
      }
      for (const library of value.libraries || []) {
        const row = el('div', 'exp-profile');
        row.dataset.active = library.active ? 'yes' : 'no';
        const main = el('div', 'exp-profile-main');
        main.append(el('strong', '', library.name),
          el('small', '', `${library.file_count} files · ${Math.round((library.bytes||0)/1024)} KB · ${new Date((library.installed_s||0)*1000).toLocaleString()}`));
        row.append(main);
        const drop = el('button', 'danger', "Delete");
        drop.type = 'button';
        drop.onclick = async () => {
          if (!confirm(`Delete the reference material "${library.name}"?`)) return;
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
      host.append(el('p', 'exp-trail-hint', "No cameras reported"));
      return;
    }
    for(const camera of cameraNames) for(const depth of (experiment.recording_channels?.includes("depth")?[false,true]:[false])){
      const name=depth?camera+":depth":camera;
      const label = el('label', 'exp-check');
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = recordWanted.has(name);
      box.disabled = locked();
      box.onchange = () => {
        if (box.checked) recordWanted.add(name); else recordWanted.delete(name);
        renderPresets();
      };
      label.append(box, document.createTextNode(camera+(depth?" depth":" color")));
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
  const RECORD_STATUS = {completed: "Agent ended", exhausted: "Budget exhausted",
    stopped: "Ended by operator", error: "Error", waiting_operator: "Waiting",
    waiting_reset: "Waiting for reset", interrupted: "Interrupted"};

  let recordRows = [], recordPicked = new Set();

  function visibleRecords() {
    const query=$('exp-records-search').value.trim().toLowerCase();
    return recordRows.filter(row=>!query || [row.goal,row.criteria,row.operator_summary,...(row.tags || [])].join(' ').toLowerCase().includes(query));
  }
  function renderRecordBulk() {
    const count = recordPicked.size;
    $('exp-records-selected').textContent = count ? `${count} selected` : "none selected";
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
      ? "Directory: " + (recordRows[0].directory || '').replace(/\/[^/]+$/, '') : '';
    if (!recordRows.length) {
      host.append(el('p', 'exp-trail-hint', "No records yet"));
      renderRecordBulk();
      return;
    }
    if(!matches.length) host.append(el('p','exp-trail-hint',"No matching runs. Try a different search."));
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
      if (row.locked) pick.title = "Still running; end it before deleting";
      pick.onclick = event => {
        event.stopPropagation();
        if (pick.checked) recordPicked.add(row.session_id); else recordPicked.delete(row.session_id);
        renderRecordBulk();
      };
      summary.append(pick,
        el('span', 'exp-record-when', new Date((row.updated_s || 0) * 1000).toLocaleString()),
        el('span', `chat-tag ${failed && !row.succeeded ? 'error' : ''}`, row.succeeded ? "AI reported success" : failed ? "Not complete" : row.locked ? "In progress" : "Outcome unknown"),
        el('span', 'exp-version-sum', row.goal || '(no goal)'));
      for (const tag of row.tags || []) summary.append(el('span', 'exp-record-tag', tag));
      if ((row.videos || []).length) summary.append(el('span', 'exp-record-meta', '🎥 ' + row.videos.length));
      summary.append(el('span', 'exp-record-meta',
        `${row.versions} versions · ${RECORD_STATUS[row.status]||row.status}${row.synthetic?" · Mock":""}${row.active?" · Current":""}`));
      const body = el('div', 'exp-version-body');
      body.append(el('p', 'exp-records-path', "Path: " + row.directory));
      const meta = row.record_summary || {};
      const refs = meta.references || {status:'unknown', names:[]};
      body.append(el('p', '', `Attempts ${row.attempts}/8 · Programs ${meta.programs ?? row.versions} · Successful ${(meta.success_versions || []).join(', ') || '—'} · Meta ${refs.status}: ${(refs.names || []).join(', ')}`));
      body.append(el('p', '', `${meta.reason_code || row.status} · ${meta.reason || ''}`));
      if (row.operator_summary) summary.append(el('span', 'exp-summary-preview', row.operator_summary));
      const summaryInput = document.createElement('textarea'); summaryInput.value = row.operator_summary || '';
      summaryInput.setAttribute('aria-label', "Operator summary");
      const summarySave = el('button', '', "Save summary");
      summarySave.disabled = !['completed','exhausted','stopped'].includes(row.status);
      summarySave.onclick = async () => {
        summarySave.disabled = true;
        try { await request('experiment/summary', {session_id:row.session_id, summary:summaryInput.value}); await loadRecords(); }
        catch(error) { notice(error.message); summarySave.disabled = false; }
      };
      body.append(summaryInput, summarySave);
      const actions = el('div', 'actions');
      const open = el('button', '', "View record");
      open.type = 'button';
      open.onclick = async () => {
        open.disabled = true;
        try {
          const full = await request('experiment/record?id=' + encodeURIComponent(row.session_id));
          for (const version of full.versions || []) {
            const replay = el('button', '', `Rerun ${version.version} ${version.program_id || ''}`);
            const video = document.createElement('input'); video.type = 'checkbox';
            const label = el('label', 'exp-check', "Global color"); label.append(video);
            replay.disabled = version.status !== 'finished' || experiment.busy ||
              (experiment.session_id !== row.session_id && !['idle','completed','exhausted','stopped'].includes(experiment.status));
            replay.onclick = event => replayVersion(event, version, row.session_id, full, video.checked);
            body.append(replay, label);
            if(experiment.recording_channels?.includes("depth")){
              const depth=document.createElement('input'), dl=el('label','exp-check','Global depth');depth.type='checkbox';dl.append(depth);body.append(dl);
              replay.onclick=e=>replayVersion(e,version,row.session_id,full,video.checked,depth.checked);
            }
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
                clip.append(el('small', '', `${video.frames} frames · ${video.seconds}s · ${video.fps}fps`));
              } else {
                clip.append(el('small', 'chat-error', "not written" + (video.error ? ' · ' + video.error : '')));
              }
              body.append(clip);
            }
          }
          fold(body, "Full record", full, true);
        } catch (error) { body.append(el('p', 'chat-error', errorText_({message: error.message}))); }
        finally { open.disabled = false; }
      };
      const download = el('a', 'exp-download', "Export zip");
      download.href = '/api/hardware/experiment/export?id=' + encodeURIComponent(row.session_id);
      download.download = row.session_id + '.zip';
      const drop = el('button', 'danger', "Delete record");
      drop.type = 'button';
      drop.onclick = async () => {
        if (!confirm(`Delete this run's records and images? This cannot be undone.`)) return;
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
      $('exp-records').replaceChildren(el('p','studio-guidance',"Run history unavailable · "+error.message));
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
    notice(tags.length ? "Tags applied" : "Tags cleared");
  });
  bind('exp-records-delete', async () => {
    const ids = [...recordPicked];
    if (!confirm(`Delete ${ids.length} selected runs with their images and videos? This cannot be undone.`)) return;
    recordRows = (await request('experiment/records-delete-many', {ids, confirmed: true})).records || [];
    recordPicked = new Set();
    renderRecords();
    notice(`Deleted ${ids.length} records`);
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
        if (deskGrantPending) finishDeskGrantPrompt(false, "Experiment changed; refresh device status");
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
      if (!$('station-widgets').hidden && !deskBusy(next) && next.desk_panel_supported && !unlockingJoints && !window.studioManualBusy?.() && (!deskAutoReadAttempted || !deskReading && Date.now()-deskLastAttempt >= 3000) && (!$('experiment-panel').hidden || !$('recovery-panel').hidden)) {
        deskAutoReadAttempted = true;
        readDeskStatus().catch(() => {});
      }
    } finally { if (sequence === refreshSequence) refreshing = false; }
  }

  document.addEventListener('studio-panel',event=>{
    if (['experiment-panel','recovery-panel','setup-panel','history-panel','run-evidence','preset-editor'].includes(event.detail)) refresh(true).catch(e=>notice(e.message));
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
    if (document.hidden || $('station-widgets').hidden) return;
    if (['experiment-panel','recovery-panel','setup-panel','history-panel','cap-panel','run-evidence','preset-editor'].some(id=>$(id) && !$(id).hidden)) refresh().catch(error => { $('exp-now-detail').textContent = error.message; });
    else if (experiment.desk_panel_supported && state && !runtimePollStale && !state.hand_busy && !state.cap_running &&
        !state.capabilities.busy && !calling && !unlockingJoints && !window.studioManualBusy?.() && !deskReading && Date.now()-deskLastAttempt>=3000)
      readDeskStatus().catch(()=>{});
  }, 1200);
})();
