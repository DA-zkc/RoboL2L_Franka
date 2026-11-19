'use strict';
/* Single-task physical experiment console.
 *
 * The flow diagram is the panel's instrument: it draws the approved experiment
 * graph once and then only toggles classes, so polling never relayouts. The
 * human gate in this graph is physical reset only - the operator confirms that
 * the scene and device are safe, and the agent then writes that version against
 * the fresh observation. There is no human code gate. */
(() => {
  const R = window.capRender;
  const el = R.el, fold = R.fold, errorText_ = R.errorText, feedbackBody = R.feedbackBody;
  const NS = 'http://www.w3.org/2000/svg';
  let experiment = {status: 'idle', attempts: 0}, settings = null;
  let refreshing = false, draft = null, jumpTo = null;

  /* ---------------------------------------------------------------- flow graph */
  /* Prologue runs once; the cycle repeats for every version v00..v07. */
  const PROLOGUE = ['START', 'SETUP', 'CLICK', 'SNAP'];
  const CYCLE = ['RESET', 'CONFIRM', 'OBSERVE', 'PLAN', 'CODE', 'GATE',
                 'RUN', 'RESULT', 'POST', 'SUCCESS', 'BUDGET', 'NEXT'];
  const NODES = {
    START:   {cx: 46, cy: 33, w: 72, h: 30, shape: 'pill', kind: 'terminal', one: '开始 / Start'},
    SETUP:   {x: 100, y: 14, w: 146, h: 38, kind: 'human', zh: '布置初始场景与任务', en: 'Prepare scene & task'},
    CLICK:   {x: 262, y: 14, w: 146, h: 38, kind: 'human', zh: '点击「开始实验」', en: 'Start the experiment'},
    SNAP:    {x: 424, y: 14, w: 172, h: 38, kind: 'machine', zh: '冻结任务初始状态', en: 'Freeze initial state'},
    RESET:   {x: 132, y: 104, w: 196, h: 42, kind: 'human', zh: '复位场景与机械臂', en: 'Restore scene & arm'},
    CONFIRM: {cx: 230, cy: 196, w: 168, h: 58, shape: 'diamond', kind: 'human', zh: '复位已确认？', en: 'Reset confirmed?'},
    WAIT:    {x: 415, y: 175, w: 170, h: 42, kind: 'human', zh: '等待人工处理，不派发', en: 'Waiting — no dispatch'},
    OBSERVE: {x: 132, y: 248, w: 196, h: 42, kind: 'machine', zh: '读取复位后的新观测', en: 'Fresh observation'},
    PLAN:    {x: 132, y: 316, w: 196, h: 42, kind: 'machine', zh: 'Agent 分析任务与反馈', en: 'Agent analyses feedback'},
    CODE:    {x: 132, y: 384, w: 196, h: 42, kind: 'machine', zh: 'PRE-A → 写程序 → PRE-B', en: 'Write this version'},
    GATE:    {cx: 230, cy: 478, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '机器检查通过？', en: 'Machine check passed?'},
    RUN:     {x: 132, y: 530, w: 196, h: 42, kind: 'machine', zh: 'Runtime 授权并执行', en: 'Authorize & execute'},
    RESULT:  {x: 132, y: 598, w: 196, h: 42, kind: 'machine', zh: '保存结果·轨迹·图像', en: 'Save results & evidence'},
    POST:    {x: 132, y: 666, w: 196, h: 42, kind: 'machine', zh: 'Agent 记录 POST', en: 'Agent records POST'},
    SUCCESS: {cx: 230, cy: 760, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '任务完成？', en: 'Task complete?'},
    BUDGET:  {cx: 230, cy: 854, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '已执行 8 版？', en: 'Eight versions used?'},
    NEXT:    {x: 132, y: 906, w: 196, h: 42, kind: 'machine', zh: '推进下一版，留存证据', en: 'Next version, keep evidence'},
    DONE:    {x: 415, y: 800, w: 170, h: 42, kind: 'machine', zh: '归档实验结果', en: 'Archive results'},
    END:     {cx: 500, cy: 900, w: 84, h: 30, shape: 'pill', kind: 'terminal', one: '结束 / End'}
  };
  /* `to` is the node an edge feeds, used to light the edge into the active node. */
  const EDGES = [
    {id: 'START>SETUP', to: 'SETUP', d: 'M82,33 H96', head: [100, 33, 'e']},
    {id: 'SETUP>CLICK', to: 'CLICK', d: 'M246,33 H258', head: [262, 33, 'e']},
    {id: 'CLICK>SNAP', to: 'SNAP', d: 'M408,33 H420', head: [424, 33, 'e']},
    {id: 'SNAP>RESET', to: 'RESET', d: 'M510,52 V70 a6,6 0 0 1 -6,6 H236 a6,6 0 0 0 -6,6 V96', head: [230, 100, 's']},
    {id: 'RESET>CONFIRM', to: 'CONFIRM', d: 'M230,146 V159', head: [230, 163, 's']},
    {id: 'CONFIRM>WAIT', to: 'WAIT', d: 'M314,196 H407', head: [411, 196, 'e'], label: ['否 / no', 358, 189]},
    {id: 'WAIT>RESET', to: 'RESET', d: 'M500,175 V126 a6,6 0 0 0 -6,-6 H338', head: [332, 120, 'w']},
    {id: 'CONFIRM>OBSERVE', to: 'OBSERVE', d: 'M230,225 V240', head: [230, 244, 's'], label: ['是 / yes', 244, 239]},
    {id: 'OBSERVE>PLAN', to: 'PLAN', d: 'M230,290 V308', head: [230, 312, 's']},
    {id: 'PLAN>CODE', to: 'CODE', d: 'M230,358 V376', head: [230, 380, 's']},
    {id: 'CODE>GATE', to: 'GATE', d: 'M230,426 V441', head: [230, 445, 's']},
    {id: 'GATE>CODE', to: 'CODE', d: 'M146,478 H70 a6,6 0 0 1 -6,-6 V411 a6,6 0 0 1 6,-6 H122', head: [128, 405, 'e'], label: ['否 / no', 104, 471]},
    {id: 'GATE>RUN', to: 'RUN', d: 'M230,507 V522', head: [230, 526, 's'], label: ['是 / yes', 244, 521]},
    {id: 'RUN>RESULT', to: 'RESULT', d: 'M230,572 V590', head: [230, 594, 's']},
    {id: 'RESULT>POST', to: 'POST', d: 'M230,640 V658', head: [230, 662, 's']},
    {id: 'POST>SUCCESS', to: 'SUCCESS', d: 'M230,708 V723', head: [230, 727, 's']},
    {id: 'SUCCESS>DONE', to: 'DONE', d: 'M314,760 H494 a6,6 0 0 1 6,6 V792', head: [500, 796, 's'], label: ['是 / yes', 356, 753]},
    {id: 'SUCCESS>BUDGET', to: 'BUDGET', d: 'M230,789 V817', head: [230, 821, 's'], label: ['否 / no', 244, 806]},
    {id: 'BUDGET>DONE', to: 'DONE', d: 'M314,854 H594 a6,6 0 0 0 6,-6 V827 a6,6 0 0 0 -6,-6 H591', head: [585, 821, 'w'], label: ['是 / yes', 400, 847]},
    {id: 'BUDGET>NEXT', to: 'NEXT', d: 'M230,883 V898', head: [230, 902, 's'], label: ['否 / no', 244, 896]},
    {id: 'NEXT>RESET', to: 'RESET', d: 'M132,927 H40 a6,6 0 0 1 -6,-6 V131 a6,6 0 0 1 6,-6 H122', head: [128, 125, 'e']},
    {id: 'DONE>END', to: 'END', d: 'M500,842 V881', head: [500, 885, 's']}
  ];

  const make = (tag, attrs, text) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const centre = node => [node.cx !== undefined ? node.cx : node.x + node.w / 2,
                          node.cy !== undefined ? node.cy : node.y + node.h / 2];
  const nodeElements = {}, edgeElements = {};

  function buildFlow() {
    const root = make('svg', {viewBox: '0 0 620 980', xmlns: NS});
    for (const edge of EDGES) {
      const group = make('g', {});
      group.append(make('path', {class: 'exp-edge', d: edge.d}));
      const [hx, hy, dir] = edge.head, s = 4.5;
      const points = dir === 's' ? `${hx},${hy} ${hx - s},${hy - s * 1.6} ${hx + s},${hy - s * 1.6}` :
        dir === 'e' ? `${hx},${hy} ${hx - s * 1.6},${hy - s} ${hx - s * 1.6},${hy + s}` :
                      `${hx},${hy} ${hx + s * 1.6},${hy - s} ${hx + s * 1.6},${hy + s}`;
      group.append(make('polygon', {class: 'exp-edge-head', points}));
      if (edge.label) group.append(make('text', {class: 'exp-edge-label', x: edge.label[1], y: edge.label[2]}, edge.label[0]));
      edgeElements[edge.id] = group;
      root.append(group);
    }
    for (const [id, node] of Object.entries(NODES)) {
      const group = make('g', {class: `exp-node k-${node.kind}`}), [cx, cy] = centre(node);
      if (node.shape === 'diamond') {
        group.append(make('polygon', {class: 'exp-shape',
          points: `${cx},${cy - node.h / 2} ${cx + node.w / 2},${cy} ${cx},${cy + node.h / 2} ${cx - node.w / 2},${cy}`}));
        group.append(make('polygon', {class: 'exp-ring',
          points: `${cx},${cy - node.h / 2 - 5} ${cx + node.w / 2 + 6},${cy} ${cx},${cy + node.h / 2 + 5} ${cx - node.w / 2 - 6},${cy}`}));
      } else {
        const x = node.x !== undefined ? node.x : cx - node.w / 2;
        const y = node.y !== undefined ? node.y : cy - node.h / 2;
        const radius = node.shape === 'pill' ? node.h / 2 : 8;
        group.append(make('rect', {class: 'exp-shape', x, y, width: node.w, height: node.h, rx: radius}));
        group.append(make('rect', {class: 'exp-ring', x: x - 4, y: y - 4, width: node.w + 8, height: node.h + 8,
          rx: radius + 3}));
      }
      if (node.one) {
        group.append(make('text', {class: 'exp-label', x: cx, y: cy + 4, 'text-anchor': 'middle'}, node.one));
      } else {
        group.append(make('text', {class: 'exp-label', x: cx, y: cy - 2, 'text-anchor': 'middle'}, node.zh));
        group.append(make('text', {class: 'exp-label-en', x: cx, y: cy + 11, 'text-anchor': 'middle'}, node.en));
        if (node.kind === 'human') group.append(make('text', {class: 'exp-glyph', x: cx - node.w / 2 + 9, y: cy - node.h / 2 + 13}, '✋'));
      }
      nodeElements[id] = group;
      root.append(group);
    }
    $('exp-flow').replaceChildren(root);
  }

  /* Status → where we are in the graph. `through` is how far the current pass got. */
  const STAGE = {
    idle:             {node: 'SETUP', actor: 'idle'},
    capturing:        {node: 'SNAP', actor: 'machine'},
    waiting_reset:    {node: 'CONFIRM', actor: 'human'},
    returning:        {node: 'RESET', actor: 'machine'},
    observing:        {node: 'OBSERVE', actor: 'machine'},
    generating:       {node: 'CODE', actor: 'machine'},
    executing:        {node: 'RUN', actor: 'machine'},
    feedback:         {node: 'RESULT', actor: 'machine'},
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
    waiting_reset: ['轮到你：复位场景并确认', 'Your turn — restore the scene, then confirm below. The agent writes the next version only after you confirm.'],
    returning: ['机械臂正在回到实验起点', 'The arm is planning back to the recorded initial joints.'],
    observing: ['正在读取复位后的新观测', 'Reading a fresh observation of the scene you just confirmed.'],
    generating: ['Agent 正在写这一版程序', 'The agent is analysing and writing this version. Machine checks run before dispatch.'],
    executing: ['Runtime 正在执行这一版', 'The runtime is executing this version.'],
    feedback: ['正在保存执行结果与证据', 'Saving results, trajectory and images.'],
    reviewing: ['Agent 正在分析执行结果', 'The agent is reading the feedback and fresh images.'],
    paused: ['已暂停派发，等你确认后继续', 'Dispatch is paused. Pause is not an emergency stop. Confirm a reset to continue.'],
    interrupted: ['进程重启过，需重新检查并确认', 'The process restarted. Nothing was replayed — inspect the device, then confirm a reset.'],
    waiting_operator: ['需要你处理后才能继续', 'The agent asked for help, or the run stopped. Resolve it, then confirm a reset.'],
    error: ['出错了，等你处理', 'The experiment stopped on an error. Nothing is dispatched until you confirm a reset.'],
    completed: ['Agent 报告任务完成', 'The agent reported completion. This is an AI-reported outcome, not an independent physical verification.'],
    exhausted: ['八版额度已用完', 'All eight versions have been executed. A ninth is never dispatched.'],
    stopped: ['实验已由你结束', 'You ended this experiment.']
  };
  const ACTORS = {idle: '尚未开始 / Not started', human: '轮到你 / Your turn',
    machine: '机器在做 / Machine working', done: '已结束 / Finished', error: '需要处理 / Needs attention'};

  function renderFlow() {
    const stage = STAGE[experiment.status] || STAGE.idle;
    const live = Boolean(experiment.session_id);
    const index = CYCLE.indexOf(stage.node);
    const done = new Set(stage.extra || []);
    // The prologue is done once a session exists; the cycle restarts each version.
    if (live) for (const id of PROLOGUE) done.add(id);
    else for (const id of PROLOGUE) { if (id === stage.node) break; done.add(id); }
    if (index >= 0) for (let i = 0; i < index; i += 1) done.add(CYCLE[i]);
    for (const id of stage.through || []) {
      for (let i = 0; i <= CYCLE.indexOf(id); i += 1) done.add(CYCLE[i]);
    }
    if (stage.stop && experiment.attempts > 0) for (const id of ['RESET', 'CONFIRM']) done.add(id);
    done.delete(stage.node);
    // A rejected program is the GATE "no" loop, not forward progress.
    const rejected = stage.node === 'CODE' && (experiment.gate || {}).rejected > 0;
    const edgeIn = rejected ? 'GATE>CODE' : EDGES.filter(e => e.to === stage.node).map(e => e.id)[0];

    for (const [id, group] of Object.entries(nodeElements)) {
      group.classList.toggle('is-active', id === stage.node);
      group.classList.toggle('is-done', done.has(id));
      group.classList.toggle('k-stop', id === stage.node && Boolean(stage.stop));
      if (id === stage.node) group.setAttribute('aria-current', 'step'); else group.removeAttribute('aria-current');
    }
    for (const edge of EDGES) {
      const group = edgeElements[edge.id];
      group.classList.toggle('is-active', edge.id === edgeIn);
      group.classList.toggle('is-done', edge.id !== edgeIn && done.has(edge.to));
      group.querySelector('.exp-edge-head').classList.toggle('is-active', edge.id === edgeIn);
    }
    return stage;
  }

  function scrollToActive(node) {
    const box = $('exp-flow'), target = nodeElements[node];
    if (!box || !target) return;
    // Never chase the active node when the graph nearly fits: scrolling a little
    // would push the Start terminal out of view and hide where the flow begins.
    const overflow = box.scrollHeight - box.clientHeight;
    if (overflow < Math.max(90, box.clientHeight * 0.25)) return;
    const scale = box.firstChild.getBoundingClientRect().height / 980;
    const [, cy] = centre(NODES[node]);
    const wanted = cy * scale - box.clientHeight / 2;
    if (Math.abs(wanted - box.scrollTop) < 40) return;
    box.scrollTo({top: Math.max(0, wanted),
      behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
  }

  /* ------------------------------------------------------------------ readouts */
  function renderBudget() {
    const slots = $('exp-budget'), versions = experiment.versions || [];
    slots.replaceChildren();
    for (let i = 0; i < 8; i += 1) {
      const version = versions[i], id = 'v' + String(i).padStart(2, '0');
      const fill = !version ? 'empty' : version.status !== 'finished' ? 'running'
        : version.feedback && version.feedback.ok ? 'ok' : 'failed';
      const slot = el('button', 'exp-slot', id);
      slot.type = 'button';
      slot.dataset.fill = fill;
      slot.dataset.jump = version ? 'yes' : 'no';
      slot.disabled = !version;
      slot.title = !version ? id + '：尚未执行 / not executed'
        : id + '：' + (fill === 'ok' ? '程序完成 / program completed'
          : fill === 'failed' ? '程序失败 / program failed' : '进行中 / running');
      if (version) slot.onclick = () => { jumpTo = id; render(); };
      slots.append(slot);
    }
    const used = versions.length;
    $('exp-budget-note').textContent = experiment.session_id
      ? `已执行 ${used} / 8 版 · ${experiment.synthetic ? 'Mock 软件验证 / Synthetic' : '实机 / Physical'}`
      : '八个版本 v00–v07 / Eight versions v00–v07';
  }

  const RECORDS = [['pre_a', 'PRE-A · 根因与改动 / Root cause & change'],
                   ['pre_b', 'PRE-B · 预测与风险 / Predictions & risks'],
                   ['post', 'POST · 结果分析 / Outcome analysis']];

  function renderVersions() {
    const host = $('exp-versions'), versions = experiment.versions || [];
    $('exp-versions-empty').hidden = versions.length > 0;
    for (const entry of versions) {
      const outcome = entry.status !== 'finished' ? 'running'
        : entry.feedback && entry.feedback.ok ? 'ok' : 'failed';
      const signature = JSON.stringify([outcome, entry.pre_a, entry.pre_b, entry.post, entry.rejected,
        (entry.feedback || {}).calls ? entry.feedback.calls.length : 0]);
      let box = host.querySelector(`[data-version="${entry.version}"]`);
      if (box && box.dataset.signature === signature) continue;
      const open = box ? box.open : versions.length === 1;
      if (!box) { box = el('details', 'exp-version'); box.dataset.version = entry.version; host.append(box); }
      box.dataset.outcome = outcome;
      box.dataset.signature = signature;
      const summary = el('summary');
      summary.append(el('span', 'exp-version-id', entry.version),
        el('span', `chat-tag ${outcome === 'failed' ? 'error' : ''}`,
          outcome === 'running' ? '执行中 / Running' : outcome === 'ok' ? '程序完成 / Completed' : '程序失败 / Failed'),
        el('span', 'exp-version-sum', entry.reason || ''));
      const body = el('div', 'exp-version-body');
      if (entry.rejected) body.append(el('p', 'exp-rejected',
        `机器检查退回 ${entry.rejected} 次后通过，未占用尝试次数 / Bounced by the machine check ${entry.rejected} time(s) before passing; no attempt spent`));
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
      box.replaceChildren(summary, body);
      box.open = open;
    }
    if (jumpTo) {
      const target = host.querySelector(`[data-version="${jumpTo}"]`);
      if (target) { target.open = true; target.scrollIntoView({block: 'center', behavior: 'smooth'}); }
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

  const TRAIL = {
    human_reset_confirmed: ['你确认了场景复位 / You confirmed the scene reset', 'human'],
    human_requested_arm_return: ['你要求机械臂回到起点 / You asked the arm to return', 'human'],
    arm_return_result: ['回位结果 / Arm return result', 'human'],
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
      if (entry.note) item.append(el('p', '', entry.note));
      if (entry.result) item.append(el('p', '', (entry.result.ok ? '成功 / OK' : '未成功 / Not completed') +
        (entry.result.error ? ' · ' + errorText_(entry.result.error) : '')));
      host.append(item);
    }
    $('exp-events').textContent = JSON.stringify({status: experiment.status, reason: experiment.reason,
      gate: experiment.gate, assistance_validation: experiment.assistance_validation, events: experiment.events || [], history: experiment.history || []}, null, 2);
  }

  /* ------------------------------------------------------------------ controls */
  function renderControls() {
    const status = experiment.status || 'idle';
    const terminal = ['idle', 'completed', 'exhausted', 'stopped'].includes(status);
    const waiting = ['waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'].includes(status) && !experiment.busy;
    const exhausted = (experiment.attempts || 0) >= 8;
    $('exp-start').disabled = !terminal || experiment.busy;
    $('exp-goal').disabled = !terminal;
    $('exp-criteria').disabled = !terminal;
    $('exp-confirm').disabled = !waiting || !experiment.initial;
    $('exp-confirm').textContent = exhausted ? '继续最终评估（不再执行） / Final assessment only'
      : '确认复位，开始写下一版 / Confirm reset & write next version';
    $('exp-return').disabled = !waiting || !experiment.initial;
    $('exp-pause').disabled = terminal;
    $('exp-end').disabled = terminal || experiment.busy;
    $('exp-reset-card').hidden = !experiment.session_id;
    const locked = !terminal || experiment.busy;
    for (const id of ['exp-save-settings', 'exp-new-profile', 'exp-mode', 'exp-cancel-edit']) $(id).disabled = locked;
    $('exp-profile-list').querySelectorAll('button').forEach(button => { button.disabled = locked; });
  }

  function render() {
    const stage = renderFlow();
    const [title, detail] = TITLES[experiment.status] || TITLES.idle;
    $('exp-now').dataset.actor = stage.actor;
    $('exp-actor').textContent = ACTORS[stage.actor];
    const configurationError = experiment.error_category === 'model_configuration';
    const protocolError = experiment.error_category === 'model_protocol';
    $('exp-now-title').textContent = configurationError ? '模型配置错误 / Model configuration error' : protocolError ? '模型协助请求错误 / Invalid assistance request' : title;
    $('exp-now-detail').textContent = (configurationError ? '请结束当前实验后修改模型配置；不会自动重试或派发。 / End this experiment to edit model settings; no automatic retry or dispatch.' : protocolError ? '模型未能提供有效的外部问题依据，已停止；不是要求你开启运动授权。 / The model failed to identify an external problem. Stopped; no manual motion authorization is requested.' : detail) + (experiment.reason ? '\n' + errorText_({message: experiment.reason}) : '');
    $('exp-device').textContent = !experiment.session_id ? '未启动 / Idle'
      : (experiment.synthetic ? 'Mock 软件验证 / Synthetic' : '实机 / Physical') + ' · ' + (experiment.attempts || 0) + ' / 8';
    renderBudget();
    renderVersions();
    renderInitial();
    renderTrail();
    renderControls();
    scrollToActive(stage.node);
  }

  function bind(id, fn) {
    $(id).onclick = async () => {
      const button = $(id);
      button.disabled = true;
      notice('');
      try { await fn(); await refresh(); } catch (error) { notice(error.message); } finally { renderControls(); }
    };
  }
  bind('exp-start', async () => {
    if (!$('exp-authorized').checked) throw Error('请确认初始场景与本次授权 / Confirm the initial scene and authorize this task');
    await request('experiment/start', {goal: $('exp-goal').value, criteria: $('exp-criteria').value, confirmed: true});
    $('exp-authorized').checked = false;
  });
  bind('exp-confirm', async () => {
    if (!$('exp-reset-confirmed').checked) throw Error('请先确认场景已复位 / Confirm the scene is restored first');
    await request('experiment/confirm-reset', {session_id: experiment.session_id, confirmed: true,
      note: $('exp-note').value, expected_attempt: experiment.attempts});
    $('exp-reset-confirmed').checked = false;
    $('exp-note').value = '';
  });
  bind('exp-return', async () => {
    if (!$('exp-return-safe').checked) throw Error('请先确认回位条件 / Confirm the arm may return first');
    await request('experiment/return', {session_id: experiment.session_id, confirmed: true});
    $('exp-return-safe').checked = false;
    $('exp-reset-confirmed').checked = false;
  });
  bind('exp-pause', () => request('experiment/pause', {session_id: experiment.session_id}));
  bind('exp-end', () => request('experiment/end', {session_id: experiment.session_id}));

  /* ------------------------------------------------------------ model settings */
  const PROVIDERS = {openai: 'ChatGPT / OpenAI-compatible', claude: 'Claude Messages'};
  const defaultBase = provider => provider === 'claude' ? 'https://api.anthropic.com/v1' : 'https://api.openai.com/v1';

  function renderSettings() {
    if (!settings) return;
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
          (profile.key_saved ? '已存 key / key saved' : profile.environment_key_loaded ? '环境 key / env key' : '无 key / no key')));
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
    $('exp-api-key').value = '';
    $('exp-clear-key').checked = false;
    $('exp-key-status').textContent = profile.key_saved ? '已保存 key；留空即保留 / Key saved; blank keeps it'
      : profile.environment_key_loaded ? '可用服务端环境 key / Server environment key available'
      : '尚无 key / No key stored';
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
    if (draft && draft.id === null) $('exp-base-url').value = defaultBase($('exp-provider').value);
  };
  $('exp-new-profile').onclick = () => {
    draft = {id: null};
    $('exp-profile-name').value = '';
    $('exp-provider').value = 'openai';
    $('exp-base-url').value = defaultBase('openai');
    $('exp-api-model').value = '';
    $('exp-api-reasoning').value = 'medium';
    $('exp-api-key').value = '';
    $('exp-clear-key').checked = false;
    $('exp-key-status').textContent = '新配置不会复制其他配置的 key / A new profile never copies a saved key';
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
        profile: {base_url: $('exp-base-url').value, model: $('exp-api-model').value, api_key: $('exp-api-key').value},
        clear_key: $('exp-clear-key').checked},
        draft.id === null ? {create_profile: true} : {profile_id: draft.id});
    }
    settings = await request('experiment/settings', body);
    draft = null;
    await loadSettings();
    notice('模型配置已保存 / Model settings saved');
  });

  /* ---------------------------------------------------------------------- poll */
  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
      const next = await request('experiment/state');
      if (next.session_id !== experiment.session_id) {
        $('exp-versions').replaceChildren();
        if (next.goal) $('exp-goal').value = next.goal;
        if (next.criteria) $('exp-criteria').value = next.criteria;
      }
      experiment = next;
      render();
    } finally { refreshing = false; }
  }

  buildFlow();
  render();
  loadSettings().catch(error => notice(error.message));
  refresh().catch(error => notice(error.message));
  setInterval(() => {
    if (!$('experiment-panel').hidden) refresh().catch(error => { $('exp-now-detail').textContent = error.message; });
  }, 1200);
})();
