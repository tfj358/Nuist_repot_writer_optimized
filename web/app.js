/* ReportWriter · 前端 */
const $ = (id) => document.getElementById(id);

const state = {
  drivers: [], defaultDriver: 'dsh',
  mode: 'report',              // report | notes
  taskId: null,
  materials: [],
  running: false,
  logSeq: 0,
  timer: null,
  lastFiles: [],
  auth: null,
  template: null,
  pasteAtRun: '',
  coverHistory: [],
  coverTemplate: null,
};

/* 设置面板状态 */
const configState = {
  fields: [],
  values: {},
  effective: {},
  path: '',
};

/* 课件抽取范围弹窗状态 */
const rangeState = {
  files: [],
  busy: false,
};

/* 复习笔记页面的独立状态（和实验报告互不干扰） */
const noteState = {
  taskId: null,
  materials: [],
  running: false,
  timer: null,
  logSeq: 0,
  files: [],
  skillRoot: '',
  skillOk: true,
  chapterCandidates: [],
  savedChapters: null,
  chaptersTouched: false,
  chaptersExplicit: false,
  chapterSeq: 0,
  review: {},
};

function noteRoleOf(m) {
  return (m && m.role) || 'courseware';
}

function switchMode(mode) {
  if (mode !== 'report' && mode !== 'notes') return;
  state.mode = mode;
  const note = mode === 'notes';
  $('reportLayout').hidden = note;
  $('noteLayout').hidden = !note;
  document.querySelectorAll('#topTabs .tab').forEach((t) => {
    const on = t.dataset.mode === mode;
    t.classList.toggle('active', on);
    t.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  if (note) {
    renderNoteMats();
    noteModels.refreshAuthLine();
  } else {
    refreshPreview();
  }
}

function storedPreference(key) {
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    return saved && typeof saved === 'object' ? saved : null;
  } catch {
    return null;
  }
}

function modelDefaults(driver, notes) {
  // Retain different model choices saved by earlier versions of the two pages.
  const report = storedPreference('reportwriter.' + driver) || {};
  return notes ? storedPreference('reportwriter.notes.' + driver) || report : report;
}

function fillModels(models, select, selected, query = '', fallback = '沿用执行器默认设置') {
  const options = [new Option(fallback, '')];
  const search = query.trim().toLowerCase();
  for (const model of models) {
    const name = model.name + ' · ' + model.id;
    if (model.id === selected || name.toLowerCase().includes(search)) {
      options.push(new Option(name, model.id));
    }
  }
  select.replaceChildren(...options);
  select.value = models.some(model => model.id === selected) ? selected : '';
}

function fillEfforts(models, source, target, value = '') {
  const labels = {off:'关闭', none:'关闭', minimal:'最低', low:'低', medium:'中', high:'高', xhigh:'超高', max:'最高', ultra:'Ultra'};
  const levels = models.find(model => model.id === source.value)?.efforts || [];
  target.replaceChildren(new Option('沿用默认设置', ''),
    ...levels.map(level => new Option(labels[level] ? labels[level] + ' · ' + level : level, level)));
  target.value = levels.includes(value) ? value : '';
}

function createModelControls(taskState) {
  const notes = taskState === noteState;
  let models = [];
  let modelSeq = 0;
  let loading = false;
  const driver = $(notes ? 'nDriver' : 'fDriver');
  const permission = $(notes ? 'nPermission' : 'fPermission');
  const keyField = $(notes ? 'nDshKeyField' : 'dshKeyField');
  const footer = $(notes ? 'nFootInfo' : 'footInfo');
  const apiKey = $(notes ? 'nApiKey' : 'fApiKey');
  const authLine = $(notes ? 'nAuthLine' : 'authLine');
  const pauseBox = $(notes ? 'nPauseBox' : 'pauseBox');
  const modelSelect = $(notes ? 'nModel' : 'fModel');
  const effortSelect = $(notes ? 'nEffort' : 'fEffort');
  const reviewModel = $(notes ? 'nReviewModel' : 'reviewModel');
  const reviewEffort = $(notes ? 'nReviewEffort' : 'reviewEffort');
  const search = $(notes ? 'nModelSearch' : 'modelSearch');
  const refresh = $(notes ? 'nRefreshModels' : 'refreshModels');
  const modelHint = $(notes ? 'nModelHint' : 'modelHint');

  function driverLabel() {
    return {codex: 'Codex', dsh: 'DeepSeek Harness', workbuddy: 'WorkBuddy'}[driver.value] || '';
  }

  function updateDriverUI() {
    keyField.hidden = driver.value !== 'dsh';
    const wb = driver.value === 'workbuddy';
    permission.disabled = wb;
    permission.options[0].textContent = wb ? '只读材料，由软件保存文件' : '标准（仅任务目录，推荐）';
    if (wb) permission.value = 'workspace-write';
    refreshAuthLine();
    if (notes) {
      updateNotePermWarn();
    } else {
      updatePermWarn();
      if (!state.running) $('runHint').textContent = '使用 ' + driverLabel() + ' · Ctrl + Enter 开始';
    }
    footer.textContent = driverLabel() + (notes ? ' · exam-cram-notes' : ' · nuist-stem-lab-report');
  }

  function refreshAuthLine() {
    const el = authLine;
    const key = apiKey.value.trim();
    if (key && driver.value === 'dsh') {
      el.hidden = false;
      el.className = 'auth-line ok';
      el.textContent = '将使用本次填写的 DEEPSEEK_API_KEY（只传给本次 DSH 进程，不保存）';
      return;
    }
    const selected = state.drivers.find((d) => d.id === driver.value);
    const auth = selected?.auth || (driver.value === 'dsh' ? state.auth : null);
    if (!auth) { el.hidden = true; return; }
    el.hidden = false;
    if (selected?.available === false || auth.mode === 'missing' || auth.mode === 'account_stale') {
      el.className = 'auth-line bad';
      el.textContent = `⚠ ${auth.note || `${driverLabel()} 未就绪`}`;
    } else {
      el.className = 'auth-line ok';
      el.textContent = `${driverLabel()}：${auth.note || '已就绪'}`;
    }
  }

  function modelSelection() {
    const selection = { model: modelSelect.value, effort: effortSelect.value };
    selection.review_model = reviewModel.value;
    selection.review_effort = reviewEffort.value;
    return selection;
  }

  function lockModelControls(locked) {
    reviewModel.disabled = locked;
    reviewEffort.disabled = locked || !reviewModel.value;
    for (const control of [modelSelect, effortSelect, search, refresh]) {
      control.disabled = locked;
    }
  }

  async function loadModels(selection = modelDefaults(driver.value, notes)) {
    const seq = ++modelSeq;
    loading = true;
    modelSelect.replaceChildren(new Option('加载中…', ''));
    effortSelect.replaceChildren(new Option('默认', ''));
    lockModelControls(true);
    try {
      const data = await api('/api/models?driver=' + encodeURIComponent(driver.value));
      if (seq !== modelSeq) return;
      models = data.models;
      search.value = '';
      populateModels(selection.model || '');
      renderEfforts(selection.effort);
      reviewModel.replaceChildren(new Option('沿用写作模型及思考强度', ''),
        ...models.map(m => new Option(m.name + ' · ' + m.id, m.id)));
      reviewModel.value = selection.review_model || '';
      if (!reviewModel.value) reviewModel.value = '';
      renderEfforts(selection.review_effort, reviewModel, reviewEffort);
      if (selection.review_model && !reviewModel.value) toast('原复核模型不可用，已恢复沿用写作模型');
      if (selection.model && modelSelect.value !== selection.model) {
        toast('原模型已不在目录中，已恢复默认设置');
      } else if (selection.effort && effortSelect.value !== selection.effort) {
        toast('所选模型已不支持原思考强度，已恢复默认档位');
      }
      modelHint.dataset.note = data.note || '';
      updateModelHint();
    } catch (error) {
      if (seq !== modelSeq) return;
      modelSelect.replaceChildren(new Option('沿用执行器默认设置', ''));
      models = [];
      reviewModel.replaceChildren(new Option('沿用写作模型及思考强度', ''));
      renderEfforts('', reviewModel, reviewEffort);
      modelHint.textContent = error.message;
    } finally {
      if (seq === modelSeq) {
        loading = false;
        lockModelControls(taskState.running || (driver.disabled && pauseBox.hidden));
      }
    }
  }

  function populateModels(selected = modelSelect.value) {
    fillModels(models, modelSelect, selected, search.value);
  }

  function renderEfforts(value = '', source = modelSelect, target = effortSelect) {
    fillEfforts(models, source, target, value);
  }

  function updateModelHint() {
    const model = models.find(m => m.id === modelSelect.value);
    const hint = modelHint;
    const reviewing = (!notes && $('fPhotos').checked) ||
      ($(notes ? 'nPdf' : 'fPdf').checked && $(notes ? 'nReview' : 'fReview').checked);
    const pics = taskState.materials.some(m => m.kind === '图片' || m.images?.length || m.scan_pages?.length);
    hint.style.color = (pics || reviewing) && model?.images === false ? 'var(--red)' : '';
    const reviewer = models.find(m => m.id === reviewModel.value) || model;
    if (reviewing && reviewer?.images === false) {
      hint.style.color = 'var(--red)';
      hint.textContent = '复核模型需要支持图片输入才能核对原图或 PDF';
    } else if (!model) {
      hint.textContent = hint.dataset.note || '使用当前执行器的模型、渠道与思考设置';
    } else if (model.images === false) {
      hint.textContent = notes ? '不支持图片理解，扫描课件、试卷和 PDF 逐页复核请选视觉模型' : '不支持图片理解，实验截图、扫描件及 PDF 逐页复核需要视觉模型';
    } else {
      hint.textContent = model.images ? '支持图片理解' : '图片理解能力未知';
    }
  }

  search.oninput = () => populateModels();
  refresh.onclick = () => loadModels(modelSelection());
  modelSelect.onchange = () => {
    renderEfforts();
    updateModelHint();
  };
  reviewModel.onchange = () => {
    renderEfforts('', reviewModel, reviewEffort);
    reviewEffort.disabled = !reviewModel.value;
    updateModelHint();
  };
  driver.onchange = () => {
    updateDriverUI();
    loadModels();
  };

  apiKey.addEventListener('input', refreshAuthLine);
  return {
    driverLabel, updateDriverUI, refreshAuthLine, loadModels, modelSelection,
    lockModelControls, updateModelHint,
    get loading() { return loading; },
  };
}

const reportModels = createModelControls(state);
const noteModels = createModelControls(noteState);

function updatePermWarn() {
  const danger = $('fPermission').value === 'danger-full-access';
  const el = $('permWarn');
  el.hidden = !danger;
  if (danger) {
    el.textContent = '⚠ 完全访问会关闭所选驱动的命令沙箱和审批，模型可以执行任意本机命令（包括 MATLAB）。仅在你信任当前任务时使用。';
  }
}

function updateNotePermWarn() {
  const danger = $('nPermission').value === 'danger-full-access';
  const el = $('nPermWarn');
  el.hidden = !danger;
  if (danger) {
    el.textContent = '⚠ 完全访问会关闭所选驱动的命令沙箱和审批，模型可以执行任意本机命令。仅在你信任当前任务时使用。';
  }
}

/* ---------------- 基础工具 ---------------- */
function toast(msg, ms = 2600) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => (el.hidden = true), ms);
}

const versions = new Map();
const reportDrafts = new Map();
let noteWrites = 0, noteQueue = Promise.resolve(), starting = false, switching = false;
function busyUI() {
  return importing || noteWrites || starting || switching || state.running || noteState.running || rstate.running;
}
function queueNote(action) {
  if (noteState.running || starting || switching) return toast('请先等待当前操作结束');
  noteWrites++;
  $('nRun').disabled = true;
  noteQueue = noteQueue.then(action).catch(e => toast(e.message, 6000)).finally(() => {
    noteWrites--;
    if (!noteWrites) renderNoteMats();
  });
  return noteQueue;
}
async function summarizeInputs(note) {
  const key = note ? 'notesSummary' : 'reportSummary';
  const ticket = $(key).ticket = Symbol();
  const lines = [];
  const materials = note ? noteState.materials : state.materials;
  if (note) {
    lines.push('课程 · ' + $('nCourse').value, '章节 · ' + (collectNoteChaptersForRun().join('、') || '全部章节'));
  } else {
    const params = new URLSearchParams({course: $('fCourse').value, title: $('fTitle').value, key: $('fCourseKey').value});
    try { lines.push('课程资源 · ' + (await api('/api/course-preview?' + params)).course); }
    catch (err) { lines.push(err.message); }
    lines.push('正文模板 · ' + (state.template?.name || '按课程或通用规则'));
    if ($('pasteText').value.trim()) lines.push('另有粘贴材料 ' + $('pasteText').value.trim().length + ' 字');
  }
  for (const [i, m] of materials.entries()) {
    const role = note ? (noteRoleOf(m) === 'paper' ? '试卷' : '课件') : materialRoleLabels[materialRole(m)];
    lines.push([String(i+1) + '. ' + role, m.name, m.format_only && '仅供排版', m.image_hint,
      m.range && '页码 ' + m.range].filter(Boolean).join(' · '));
  }
  if ($(key).ticket === ticket) $(key).textContent = lines.join('\n');
}

async function launchOnce(action) {
  if (busyUI()) return toast('当前操作还未完成，请稍候');
  starting = true;
  try { await action(); } catch (error) { toast(error.message, 6000); }
  finally { starting = false; }
}

async function api(path, opts = {}) {
  if (opts.method === 'POST') {
    const match = path.match(/^\/api\/task\/([^/]+)\/(upload|materials|template|run|resume|revise|replay\/start|note\/export)/);
    const tid = match?.[1] || (path === '/api/cover' ? state.taskId : path === '/api/note/task' ? noteState.taskId : null);
    if (versions.has(tid)) opts.headers = {...opts.headers, 'X-Material-Version': versions.get(tid)};
  }
  const res = await fetch(path, opts);
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    const data = await res.json();
    if (data.error === '未知接口' && path.includes('/materials/')) {
      throw new Error('连接到了旧版后台，请从桌面重新打开 ReportWriter。');
    }
    if (data.ok === false) throw new Error(data.error || '请求失败');
    if (data.taskId && data.material_version) versions.set(data.taskId, data.material_version);
    if (opts.method === 'POST' && data.task?.material_version) versions.set(data.task.id, data.task.material_version);
    return data;
  }
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res;
}

function setState(pill, text) {
  $('card2').inert = pill === 'running';
  $('reportDraft').hidden = true;
  state.previewVersion = '';
  $('revisionPanel').inert = pill === 'running' || pill === 'paused';
  const p = $('statePill');
  p.dataset.state = pill;
  p.textContent = text;
}

/* ---------------- 表单 ---------------- */
const FIELDS = [
  ['number','fNumber'], ['college','fCollege'], ['major','fMajor'], ['course', 'fCourse'], ['title', 'fTitle'], ['name', 'fName'],
  ['cls', 'fCls'], ['sid', 'fSid'], ['teacher', 'fTeacher'], ['date', 'fDate'],
  ['school', 'fSchool'], ['school_font', 'fSchoolFont'], ['school_color', 'fSchoolColor'],
];

let autoDate = true;
function setReportDate(day = '') {
  autoDate = !day;
  $('fDate').value = isoDay(day) || todayStr();
  $('datePicker').value = $('fDate').value;
}

function refreshToday() {
  if (autoDate && $('fDate').value !== todayStr()) {
    setReportDate();
    schedulePreview();
  }
}

function readInfo() {
  refreshToday();
  const info = {};
  for (const [k, id] of FIELDS) info[k] = $(id).value.trim();
  return info;
}

function writeInfo(info = {}) {
  for (const [k, id] of FIELDS) {
    const el = $(id);
    if (info[k] === undefined || info[k] === null) continue;
    // 历史任务里可能是空串（当年没这两项）：select / 颜色控件不认空值，跳过交给默认值
    if (!info[k] && (el.tagName === 'SELECT' || el.type === 'color')) continue;
    // select 只认得已存在的 option，旧字体名对不上就别动
    if (el.tagName === 'SELECT' && ![...el.options].some((o) => o.value === info[k])) continue;
    if (k !== 'date') el.value = info[k];
  }
  setReportDate(info.date);
}

// 实验日期默认采用本机当天，其他封面字段可留空。
function isoDay(value) {
  const s = String(value || '').trim();
  const parts = s.match(/^(\d{4})\s*[-./年]\s*(\d{1,2})\s*[-./月]\s*(\d{1,2})\s*日?$/);
  return parts ? parts.slice(1).map(v => v.padStart(2,'0')).join('-') : s;
}

function validate(info) {
  info.date = isoDay(info.date) || todayStr();
  $('datePicker').value = info.date;
  if (info.date && !$('datePicker').value) {
    toast('请填写有效的实验日期，例如 2026-12-01');
    $('fDate').focus();
    return false;
  }
  $('fDate').value = info.date;
  return true;
}

/* ---------------- 封面填写历史 ---------------- */
function coverHistoryLabel(r) {
  const bits = [r.course, r.title, r.name].filter(Boolean);
  if (r.sid) bits.push(`学号 …${r.sid.slice(-4)}`);
  if (r.date) bits.push(isoDay(r.date));
  return bits.join(' · ') || '未命名记录';
}

function renderCoverHistory(records) {
  state.coverHistory = Array.isArray(records) ? records : [];
  const sel = $('fCoverHistory');
  sel.innerHTML = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = '选择之前的填写记录…';
  sel.appendChild(placeholder);
  state.coverHistory.forEach((r, i) => {
    const opt = document.createElement('option');
    opt.value = String(i);
    opt.textContent = coverHistoryLabel(r);
    opt.title = [r.cls, r.sid, r.teacher].filter(Boolean).join(' · ');
    sel.appendChild(opt);
  });
  $('btnClearCoverHistory').hidden = state.coverHistory.length === 0;
}

function fillCoverFromHistory(index) {
  const r = state.coverHistory[Number(index)];
  if (!r) return;
  const map = {
    number: 'fNumber', college: 'fCollege', major: 'fMajor',
    course: 'fCourse', title: 'fTitle', name: 'fName', cls: 'fCls',
    sid: 'fSid', teacher: 'fTeacher', school: 'fSchool',
  };
  for (const [k, id] of Object.entries(map)) {
    if (r[k] !== undefined) $(id).value = r[k] || '';
  }
  setReportDate();
  if (r.school_font && [...$('fSchoolFont').options].some((o) => o.value === r.school_font)) {
    $('fSchoolFont').value = r.school_font;
  }
  if (/^#[0-9a-fA-F]{6}$/.test(r.school_color || '')) {
    $('fSchoolColor').value = r.school_color;
  }
  refreshPreview();
  toast('已填入封面记录，实验日期已设为今天');
}

async function clearCoverHistory() {
  if (!state.coverHistory.length) return;
  if (!confirm('清除所有本地封面填写记录？此操作不可恢复。')) return;
  try {
    await api('/api/cover/history/clear', { method: 'POST' });
    renderCoverHistory([]);
    toast('已清除历史填写记录');
  } catch (e) {
    toast(`清除失败：${e.message}`);
  }
}

/* ---------------- 课程封面模板 ---------------- */
const tpl = { id: null, name: '', data: null };

function tplMode() {
  const el = document.querySelector('input[name="tplMode"]:checked');
  return el ? el.value : 'builtin';
}

function locValue(loc) {
  if (!loc) return '';
  if (loc.kind === 'para') return `para:${loc.index}`;
  return `cell:${loc.table}:${loc.row}:${loc.cell}`;
}

function parseLoc(v) {
  if (!v) return null;
  if (v.startsWith('para:')) return { kind: 'para', index: Number(v.slice(5)) };
  const n = v.split(':').map(Number);
  return { kind: 'cell', table: n[1], row: n[2], cell: n[3] };
}

function tplFieldDefs() {
  return [
    ['course', '实验课名称'], ['title', '实验名称'], ['name', '姓名'],
    ['cls', '班级'], ['sid', '学号'], ['teacher', '任课教师'], ['date', '实验日期'],
  ];
}

function renderTplMap() {
  const box = $('tplMapList');
  box.innerHTML = '';
  const d = tpl.data;
  if (!d) return;
  const opts = [];
  (d.paragraphs || []).forEach((p) => opts.push({
    v: `para:${p.index}`, t: `第 ${p.index + 1} 段：${p.text.slice(0, 34)}`,
  }));
  (d.cells || []).forEach((c) => opts.push({
    v: `cell:${c.table}:${c.row}:${c.cell}`,
    t: `表 ${c.table + 1} · 第${c.row + 1}行第${c.cell + 1}列：${c.text.slice(0, 24)}`,
  }));
  for (const [key, label] of tplFieldDefs()) {
    const row = document.createElement('div');
    row.className = 'tpl-row-item';
    const lab = document.createElement('span');
    lab.className = 'tpl-field-label';
    lab.textContent = label;
    const sel = document.createElement('select');
    sel.dataset.field = key;
    const o0 = document.createElement('option');
    o0.value = '';
    o0.textContent = '（不填）';
    sel.appendChild(o0);
    for (const o of opts) {
      const op = document.createElement('option');
      op.value = o.v;
      op.textContent = o.t;
      sel.appendChild(op);
    }
    const val = locValue((d.suggestions || {})[key]);
    if (val && [...sel.options].some((o) => o.value === val)) sel.value = val;
    row.append(lab, sel);
    box.appendChild(row);
  }
}

function collectTplMapping() {
  const map = {};
  $('tplMapList').querySelectorAll('select[data-field]').forEach((sel) => {
    const loc = parseLoc(sel.value);
    if (loc) map[sel.dataset.field] = loc;
  });
  return map;
}

async function uploadCoverTemplate(file) {
  const fd = new FormData();
  fd.append('file', file);
  const r = await fetch('/api/template/upload', { method: 'POST', body: fd });
  let d = null;
  try { d = await r.json(); } catch (_) { /* 非 JSON */ }
  if (!r.ok || !d || d.ok === false) {
    throw new Error((d && d.error) || `HTTP ${r.status}`);
  }
  tpl.id = d.id;
  tpl.name = d.name;
  tpl.data = d;
  state.coverTemplate = null;
  $('tplName').textContent = d.name;
  $('tplMap').hidden = false;
  renderTplMap();
  const n = Object.keys(d.suggestions || {}).length;
  $('tplWarn').hidden = n > 0;
  if (n === 0) {
    $('tplWarn').textContent = '没自动识别到字段：请在下面手动选择每个字段要填的位置（常见原因：模板是图片/扫描件，或字段用了文本框）';
  }
  toast(`模板已导入：自动识别 ${n}/7 个字段`);
}

/* ---------------- 封面预览 ---------------- */
let previewTimer = null;

function schedulePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(refreshPreview, 260);
}

let previewBlobUrl = null;
let previewSeq = 0;

/* 预览走 POST：个人信息不进 URL（否则会留在浏览器历史里） */
async function refreshPreview() {
  const info = readInfo();
  const seq = ++previewSeq;
  try {
    const r = await fetch('/api/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(info),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const blob = await r.blob();
    if (seq !== previewSeq) return;
    if (previewBlobUrl) URL.revokeObjectURL(previewBlobUrl);
    previewBlobUrl = URL.createObjectURL(blob);
    $('previewImg').src = previewBlobUrl;
  } catch (e) {
    if (seq === previewSeq) console.warn('预览生成失败：', e.message);
  }
}

/* ---------------- 生成封面 ---------------- */
function coverKey(info) {
  const mode = tplMode();
  const template = mode === 'custom' && tpl.id ? [tpl.id, collectTplMapping()] : null;
  return JSON.stringify([info, mode, template]);
}

async function makeCover(silent = false) {
  const info = readInfo();
  if (!validate(info)) return null;
  const key = coverKey(info);
  const payload = { info, taskId: state.taskId, template_mode: tplMode() };
  if (tplMode() === 'custom') {
    if (tpl.id) {
      const mapping = collectTplMapping();
      if (!Object.keys(mapping).length) {
        toast('字段映射是空的：请在下方至少给一个字段选择位置');
        return null;
      }
      payload.template = { id: tpl.id, mapping };
    } else if (!state.coverTemplate) {
      toast('请先点「选择模板…」导入课程发的封面模板');
      return null;
    }
  }
  try {
    const data = await api('/api/cover', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    state.taskId = data.task.id;
    setMaterials(data.task);
    state.coverTemplate = data.task.cover_template || null;
    state.coverKey = key;
    if (Array.isArray(data.cover_history)) renderCoverHistory(data.cover_history);
    const kind = state.coverTemplate ? '课程模板' : '内置模板';
    const course = data.task.info.course || '';
    $('coverState').textContent = `已生成 · ${kind}${course ? ' · ' + course : ''}`;
    $('card2').classList.remove('disabled');
    loadReplayEnv();
    if (!silent) toast('已生成封面');
    return state.taskId;
  } catch (e) {
    toast(`生成封面失败：${e.message}`);
    return null;
  }
}

/* ---------------- 材料 ---------------- */
const materialRoleLabels = {
  task: '任务要求', image: '图片证据', data: '数据记录', extra: '补充说明',
};
const allRoles = Object.keys(materialRoleLabels);
let materialRoleOrder = [...allRoles];
let materialPresets = {};
let materialSave = Promise.resolve(true);
let orderRevision = 0;
let dragging = null;
let importing = false;

async function editMaterials(action) {
  if (importing || switching || state.running || rstate.running) return toast('请等待当前操作完成');
  importing = true;
  $('matList').inert = true;
  document.querySelector('.material-orderbar').inert = true;
  try {
    if (!await materialSave) return toast('顺序保存失败，请重新调整后再试');
    await action();
  } finally {
    importing = false;
    $('matList').inert = false;
    document.querySelector('.material-orderbar').inert = false;
  }
}


function isImageMaterial(m) {
  const kind = String((m && m.kind) || '');
  const path = String((m && m.path) || '').toLowerCase();
  return kind === '图片' || /\.(png|jpe?g|bmp|gif|webp|tiff?)$/.test(path);
}

function materialRole(m) {
  if (m?.role === 'template') return 'extra';
  if (m && materialRoleLabels[m.role]) return m.role;
  if (isImageMaterial(m)) return 'image';
  if (['文本', 'Markdown'].includes(String((m && m.kind) || '')) || /\.(md|markdown|txt|csv)$/.test(String((m && m.path) || '').toLowerCase())) return 'data';
  if (['PDF', 'Word', 'PPT'].includes(String((m && m.kind) || ''))) return 'task';
  return 'extra';
}

function orderStatus(message, failed = false) {
  $('orderStatus').textContent = message;
  $('orderStatus').classList.toggle('error', failed);
}

function orderedItems() {
  return materialRoleOrder.flatMap(role => state.materials.filter(m => materialRole(m) === role));
}

function saveMaterialOrder(redraw = true) {
  if (!state.taskId || state.running) return;
  const id = state.taskId;
  const revision = ++orderRevision;
  state.materials = orderedItems();
  if (redraw) renderMats();
  const body = JSON.stringify({groups: materialRoleOrder, items: state.materials.map(m => ({
    path: m.path, role: materialRole(m), image_hint: m.image_hint || '',
  }))});
  orderStatus('正在保存顺序和图片用途…');
  materialSave = materialSave.then(async () => {
    try {
      await api('/api/task/' + id + '/materials/order', {
        method: 'POST', headers: {'Content-Type':'application/json'}, body,
      });
      if (revision === orderRevision) orderStatus('读取顺序和图片用途已保存');
      return true;
    } catch (e) {
      if (revision === orderRevision) orderStatus('保存失败，请重新调整后再开始。' + e.message, true);
      return false;
    }
  });
}

function applyMaterialPreset(preset) {
  if (!state.taskId || state.running) return;
  if (!materialPresets[preset]) return toast('未载入排序预设，请重新打开新版 ReportWriter');
  materialRoleOrder = [...materialPresets[preset]];
  saveMaterialOrder();
}

function moveGroup(role, index) {
  if (index < 0 || index >= materialRoleOrder.length) return;
  materialRoleOrder.splice(materialRoleOrder.indexOf(role), 1);
  materialRoleOrder.splice(index, 0, role);
  saveMaterialOrder();
}

function moveFile(file, role, before = null) {
  if (file === before) return;
  const list = state.materials.filter(m => m !== file);
  file.role = role;
  if (role !== 'extra') delete file.format_only;
  list.splice(before ? list.indexOf(before) : list.length, 0, file);
  state.materials = list;
  saveMaterialOrder();
}

function materialDrag(node, role, file = null) {
  node.draggable = true;
  node.ondragstart = e => {
    if (e.target.closest('input,select,button')) return e.preventDefault();
    dragging = {role, file};
    e.dataTransfer.setData('application/x-reportwriter', 'move');
    e.dataTransfer.effectAllowed = 'move';
    node.classList.add('dragging');
  };
  node.ondragend = () => {
    dragging = null;
    node.classList.remove('dragging');
    document.querySelectorAll('#matList .drop-target').forEach(el => el.classList.remove('drop-target'));
  };
  node.ondragover = e => {
    if (!dragging) return;
    e.preventDefault();
    node.classList.add('drop-target');
  };
  node.ondragleave = () => node.classList.remove('drop-target');
  node.ondrop = e => {
    if (!dragging || e.dataTransfer.files.length) return;
    e.preventDefault();
    e.stopPropagation();
    const from = dragging;
    dragging = null;
    node.classList.remove('drop-target');
    if (!from.file) return moveGroup(from.role, materialRoleOrder.indexOf(role));
    let before = file;
    if (file && e.clientY > node.getBoundingClientRect().top + node.offsetHeight / 2) {
      const group = state.materials.filter(m => materialRole(m) === role);
      before = group[group.indexOf(file) + 1] || null;
    }
    moveFile(from.file, role, before);
  };
}

function setMaterials(task) {
  if (task.material_version) versions.set(task.id, task.material_version);
  state.materials = task.materials || [];
  state.qualitySummary=task.quality_summary;qualityPreview("f");
  const groups = task.material_groups || state.materials.map(materialRole);
  materialRoleOrder = [...new Set([...groups.filter(role => allRoles.includes(role)), ...allRoles])];
  orderRevision++;
  materialSave = Promise.resolve(true);
  orderStatus(!task.material_groups && state.materials.length
    ? '旧任务按文件序号读取。调整后按分组顺序保存。' : '');
  renderMats();
}

// Do not reload settings, the full log, or external software on each edit.
function refreshMaterials(task) {
  if (task.id !== state.taskId) return;
  setMaterials(task);
  state.template = task.template || null;
  renderTemplate();
  renderReplayFiles();
}

function icoOf(kind) {
  return {
    图片: '🖼', PDF: '📄', Word: '📝', PPT: '📽', 文本: '📃',
    MATLAB: '🧮', LabVIEW: '🧪', CAD: '📐', EDA: '🔌',
    Keil工程: '🛠', HDL: '🧩', 固件: '💾', Arduino: '🤖',
    压缩包: '🗜', 复现: '📸',
  }[kind] || '📦';
}

function renderTemplate() {
  const tpl = state.template;
  $('templateEmpty').hidden = !!tpl;
  $('templateFile').hidden = !tpl;
  if (!tpl) return;
  $('templateName').textContent = tpl.name || '实验报告模板';
  $('templateSub').textContent =
    [tpl.kind, tpl.size, tpl.note].filter(Boolean).join(' · ');
}

function renderMats() {
  if ($('reportSummary').parentElement.open) summarizeInputs(false);
  const ul = $('matList');
  ul.innerHTML = '';
  document.querySelectorAll('[data-material-preset]').forEach(button => {
    button.disabled = !state.taskId;
  });
  if (!state.taskId) return;
  const numbers = new Map(state.materials.map((m, i) => [m, i + 1]));
  for (const [idx, role] of materialRoleOrder.entries()) {
    const items = state.materials.filter(m => materialRole(m) === role);
    const header = document.createElement('li');
    header.className = 'mat-group-title';
    header.dataset.role = role;
    header.innerHTML = '<span></span><button class="btn ghost tiny group-up">↑ 上移组</button>' +
      '<button class="btn ghost tiny group-down">↓ 下移组</button>';
    header.firstChild.textContent = (idx + 1) + '. ' + materialRoleLabels[role] + '  (' + items.length + ')';
    const up = header.querySelector('.group-up'), down = header.querySelector('.group-down');
    up.disabled = idx === 0;
    down.disabled = idx === materialRoleOrder.length - 1;
    up.onclick = () => moveGroup(role, idx - 1);
    down.onclick = () => moveGroup(role, idx + 1);
    materialDrag(header, role);
    ul.appendChild(header);
    items.forEach((m, pos) => {
      const li = document.createElement('li');
      li.className = 'mat';
      materialDrag(li, role, m);
      const imgCount = (m.images || []).length;
      const canHint = isImageMaterial(m);
      li.innerHTML = `
        <div class="ico">${icoOf(m.kind)}</div>
        <div class="meta">
          <div class="nm"></div>
          <div class="sub"></div>
          <div class="mat-controls">
            <select class="mat-role" aria-label="材料组"></select>
            ${canHint ? '<input class="mat-image-hint" maxlength="200" placeholder="图片用途，例如工程图样、结果波形">' : ''}
            <button class="btn ghost tiny mat-up" title="上移">↑</button>
            <button class="btn ghost tiny mat-down" title="下移">↓</button>
          </div>
        </div>
        <button class="del" title="移除">×</button>`;
      li.querySelector('.nm').textContent = '#' + numbers.get(m) + '  ' + m.name;
      li.querySelector('.sub').textContent =
        [m.kind, m.size, m.format_only ? '仅供排版参考' : '', m.note, imgCount ? `内嵌图 ${imgCount}` : '']
          .filter(Boolean).join(' · ');
      const select = li.querySelector('.mat-role');
      for (const key of materialRoleOrder) {
        const option = document.createElement('option');
        option.value = key; option.textContent = materialRoleLabels[key];
        option.selected = key === materialRole(m);
        select.appendChild(option);
      }
      if (canHint) {
        const input = li.querySelector('.mat-image-hint');
        input.value = m.image_hint || '';
        input.oninput = () => { m.image_hint = input.value.trim(); };
        input.onchange = () => saveMaterialOrder(false);
      }
      select.onchange = () => moveFile(m, select.value);
      const earlier = li.querySelector('.mat-up'), later = li.querySelector('.mat-down');
      earlier.disabled = pos === 0;
      later.disabled = pos === items.length - 1;
      earlier.onclick = () => moveFile(m, role, items[pos - 1]);
      later.onclick = () => moveFile(m, role, items[pos + 2]);
      li.querySelector('.del').onclick = () => editMaterials(() => removeMat(m.path));
      ul.appendChild(li);
    });
  }
}

async function removeMat(path) {
  if (!state.taskId) return;
  try {
    const data = await api(`/api/task/${state.taskId}/materials/remove`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    refreshMaterials(data.task);
  } catch (e) { toast(e.message); }
}

function applyTask(task, restore = false) {
  clearInterval(state.timer);
  state.logSeq = 0;
  state.lastFiles = [];
  state.pasteAtRun = '';
  $('result').hidden = true;
  $('resultTitle').textContent = '';
  $('resultActions').replaceChildren();
  $('reviewResult').replaceChildren();
  $('pauseBox').hidden = $('logbox').hidden = true;
  $('log').textContent = '';
  $('matWarn').hidden = true;
  $('folderPath').value = '';
  resetProgress();
  resetReplayUI();
  state.taskId = task.id;
  setMaterials(task);
  state.template = task.template || null;
  state.coverTemplate = task.cover_template || null;
  tpl.id = null;
  tpl.data = null;
  renderTemplate();
  setUsage((task.run && task.run.usage) || null);
  const o = task.opts || {};
  resetRevisions();
  $('fOutName').value = o.outname || '';
  closeAdvanced('f');
  $('fPdf').checked = o.export_pdf !== false;
  $('fReview').checked = $('fPdf').checked && o.review_pdf !== false;
  $('fContent').checked = o.content_review !== false;
  setQuality('f',o);
  state.tokenBudget = Number(o.token_budget || 0);
  state.simBudget = Number(o.sim_budget || 0);
  $('fCourseKey').value = o.course_key || 'auto';
  $('fPermission').value = o.permission_mode || 'workspace-write';
  $('fPhotos').checked = !!o.image_review;
  $('fApiKey').value = '';
  if (restore) {
    state.hasSettings = !!o.driver;
    $('fDriver').value = o.driver || state.defaultDriver;
    reportModels.loadModels(o.driver ? o : undefined);
  }
  reportModels.updateDriverUI();
  reportModels.updateModelHint();
  updatePermWarn();
  const draft = reportDrafts.get(task.id);
  $('fExtra').value = draft?.extra ?? o.extra ?? '';
  $('pasteText').value = draft?.paste ?? o.paste_text ?? '';
  if (!task.cover) $('coverState').textContent = '';
  if (task.cover) {
    const kind = state.coverTemplate ? '课程模板' : '内置模板';
    $('coverState').textContent = `已生成 · ${kind}${task.info.course ? ' · ' + task.info.course : ''}`;
    $('card2').classList.remove('disabled');
  }
  if (state.coverTemplate) {
    const custom = document.querySelector('input[name="tplMode"][value="custom"]');
    if (custom) custom.checked = true;
    $('btnTplPick').hidden = false;
    $('tplName').textContent = '已保存的课程模板';
    $('tplMap').hidden = true;
    $('previewFoot').textContent = '上方预览是内置版式示意；实际封面按已保存的课程模板生成';
  } else {
    const builtin = document.querySelector('input[name="tplMode"][value="builtin"]');
    if (builtin) builtin.checked = true;
    $('btnTplPick').hidden = true;
    $('tplName').textContent = '';
    $('tplMap').hidden = true;
    $('previewFoot').textContent = '预览按本机字体渲染，最终以生成的 DOCX 为准';
  }
  state.coverKey = task.cover ? coverKey(readInfo()) : null;
  $('rExe').value = $('rArgs').value = $('rWindow').value = '';
  fillDefaultSteps(true);
  if (task.replay) replayRestore(task.replay);
  loadReplayEnv();
  if (!rstate.running) return replayLog(task);
}

/* 载入历史任务时把日志和产物也恢复出来 */
async function replayLog(task) {
  let lines = [];
  let runState = (task.run && task.run.state) || '';
  let pauseReason = (task.run && task.run.pause_reason) || '';
  let {progress, files = []} = task;
  try {
    const d = await api(`/api/task/${task.id}/log?from=0`);
    lines = d.lines || [];
    runState = d.state || runState;
    pauseReason = d.pause_reason || pauseReason;
    if (state.taskId !== task.id || state.running) return;
    state.logSeq = d.total || 0;
    if (d.usage) setUsage(d.usage);
    progress = d.progress ?? progress;
    files = d.files ?? files;
    if (lines.length) {
      $('logbox').hidden = false;
      $('log').textContent = '';
      appendLog(lines.slice(-800));
    }
  } catch (e) { /* 忽略 */ }

  if (!lines.length && task.has_log !== false) {
    try {
      const r = await fetch(`/api/file/${task.id}/${encodeURIComponent('运行记录.log')}`);
      if (r.ok) {
        const txt = await r.text();
        if (state.taskId !== task.id || state.running) return;
        $('logbox').hidden = false;
        $('log').textContent = txt.split('\n').slice(-600).join('\n');
      }
    } catch (e) { /* 忽略 */ }
  }

  if (state.taskId !== task.id || state.running) return;
  if (progress && (progress.revision || runState === 'running' || progress.pct > 0)) setProgress(progress);
  if (runState === 'running') {
    state.running = true;
    $('card2').inert = true;
    $('btnRun').disabled = true;
    $('fDriver').disabled = true;
    reportModels.lockModelControls(true);
    $('btnCancel').hidden = false;
    pollLog();
    return;
  }
  state.running = false;
  if (runState === 'paused') {
    resetRunUI('paused', '已暂停');
    showPaused(pauseReason);
  } else if (files.length && progress?.revision && ['failed', 'canceled'].includes(runState)) {
    if (runState === 'failed') resetRunUI('failed', '修改失败');
    else resetRunUI('idle', '修改已中止');
    showRetainedResult(files, progress.review, runState, true);
  } else if (files.length) {
    showResult(files, progress?.review);
    resetRunUI('done', progress?.complete === false ? '部分完成' : '已完成');
  } else {
    resetRunUI('idle', '未开始');
  }
}

function showWarnings(warnings) {
  const w = $('matWarn');
  if (!warnings || !warnings.length) {
    w.hidden = true;
    w.textContent = '';
    return;
  }
  w.hidden = false;
  w.textContent = '⚠ ' + warnings.join('；');
}

function uploadFiles(fileList) {
  const files = Array.from(fileList || []);
  if (files.length) return editMaterials(() => importFiles(files));
}

async function ensureReportTask() {
  if (state.taskId) return state.taskId;
  try {
    const {task} = await api('/api/report/task', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({info: readInfo()}),
    });
    state.taskId = task.id;
    refreshMaterials(task);
    return task.id;
  } catch (error) {
    toast('创建材料草稿失败：' + error.message, 5000);
    return null;
  }
}

async function importFiles(files) {
  if (!files.length) return;
  if (!await ensureReportTask()) return;
  const fd = new FormData();
  files.forEach((f) => fd.append('files', f, f.name));
  toast(`正在解析 ${files.length} 个文件…`, 8000);
  try {
    const data = await api(`/api/task/${state.taskId}/upload`, { method: 'POST', body: fd });
    refreshMaterials(data.task);
    toast(`已加入 ${data.added.length} 个材料`);
    showWarnings(data.warnings);
  } catch (e) {
    toast(`上传失败：${e.message}`);
  }
}

async function readFolder() {
  const path = $('folderPath').value.trim();
  if (!path) {
    toast('请先填写或粘贴实验内容文件夹路径');
    $('folderPath').focus();
    return;
  }
  if (!await ensureReportTask()) return;
  toast('正在读取文件夹…', 12000);
  try {
    const data = await api(`/api/task/${state.taskId}/materials/paths`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paths: [path] }),
    });
    refreshMaterials(data.task);
    toast(`已从文件夹加入 ${data.added.length} 个材料`);
    showWarnings(data.warnings);
    $('folderPath').value = '';
  } catch (e) {
    toast(`读取文件夹失败：${e.message}`);
  }
}

/* ---------------- 教师模板 ---------------- */
const TEMPLATE_EXTS = ['.docx', '.doc', '.dotx', '.pdf'];

function uploadTemplate(fileList) {
  const file = Array.from(fileList || [])[0];
  if (file) return editMaterials(() => importTemplate(file));
}

async function importTemplate(file) {
  if (!file) return;
  const ext = (file.name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
  if (!TEMPLATE_EXTS.includes(ext)) {
    toast('模板只支持 DOCX / DOC / DOTX / PDF');
    return;
  }
  if (!await ensureReportTask()) return;
  const fd = new FormData();
  fd.append('file', file, file.name);
  toast('正在解析模板…', 8000);
  try {
    const data = await api(`/api/task/${state.taskId}/template`, { method: 'POST', body: fd });
    refreshMaterials(data.task);
    toast('模板已加入，写报告时会优先按它排版');
    showWarnings(data.warnings);
  } catch (e) {
    toast(`上传模板失败：${e.message}`);
  }
}

async function removeTemplate() {
  if (!state.taskId) return;
  if (!confirm('移除当前实验报告模板？')) return;
  try {
    const data = await api(`/api/task/${state.taskId}/template/remove`, { method: 'POST' });
    refreshMaterials(data.task);
    toast('模板已移除');
  } catch (e) { toast(e.message); }
}

/* ---------------- 运行 ---------------- */
async function runTask() {
  if (importing) return toast('材料正在导入，请稍候');
  if (document.activeElement?.matches('.mat-image-hint')) document.activeElement.blur();
  if (!await materialSave) return toast('材料顺序保存失败，请重新调整后再开始');
  if (reportModels.loading) return toast('模型列表正在加载，请稍后重试');
  if (state.running) return;
  if (rstate.running) return toast('自动复现进行中，等复现结束再开始写报告');
  if (noteState.running) return toast('复习笔记正在生成中，等它结束再开始写报告');
  const paste = $('pasteText').value.trim();
  if (!state.materials.length && !paste) {
    toast('还没有实验内容：拖入材料，或把文字粘到文本框里');
    return;
  }
  const info = readInfo();
  if (!validate(info)) return;
  if (!state.taskId || state.coverKey !== coverKey(info)) {
    let ready = false;
    await editMaterials(async () => { ready = !!await makeCover(true); });
    if (!ready) return;
  }
  state.pasteAtRun = paste;
  const permission = $('fPermission').value;
  if (permission === 'danger-full-access' &&
      !confirm('完全访问会关闭所选驱动的命令沙箱和审批，模型可以执行任意本机命令（包括 MATLAB）。\n\n确定要使用完全访问吗？')) {
    return;
  }

  $('logbox').hidden = false;
  $('log').textContent = '';
  $('result').hidden = true;
  $('revisionText').value = '';
  $('pauseBox').hidden = true;
  resetProgress();
  const wantPdf = $('fPdf').checked;
  setProgress({
    pct: 2,
    stage: '启动 ' + reportModels.driverLabel(),
    state: 'running',
    elapsed: 0,
    complete: false,
    steps: [
      { key: 'start', label: '启动 ' + reportModels.driverLabel(), state: 'active' },
      { key: 'write', label: '读取材料 · 撰写正文', state: 'pending' },
      { key: 'docx', label: '生成 DOCX', state: 'pending' },
      { key: 'pdf', label: wantPdf ? '导出 PDF' : 'PDF（未勾选）', state: wantPdf ? 'pending' : 'skipped' },
      { key: 'finish', label: '报告完成', state: 'pending' },
    ],
  });
  state.logSeq = 0;
  setState('running', '写作中…');
  $('logState').textContent = '启动中…';
  $('fDriver').disabled = true;
  reportModels.lockModelControls(true);
  $('btnRun').disabled = true;
  state.running = true;
  $('btnCancel').hidden = false;
  $('btnPause').hidden = $('fDriver').value !== 'dsh';
  $('btnPause').disabled = false;
  $('runHint').textContent = reportModels.driverLabel() + ' 正在读取材料并撰写报告';

  try {
    await api(`/api/task/${state.taskId}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        course_key: $('fCourseKey').value,
        export_pdf: $('fPdf').checked,
        review_pdf: $('fReview').checked,
        content_review: $('fContent').checked,
        image_review: $('fPhotos').checked,
        token_budget: state.tokenBudget || 0,
        ...qualityOptions('f'),
        outname: $('fOutName').value.trim(),
        permission_mode: permission,
        driver: $('fDriver').value,
        ...reportModels.modelSelection(),
        api_key: $('fDriver').value === 'dsh' ? $('fApiKey').value.trim() : '',
        paste_text: paste,
        extra: $('fExtra').value.trim(),
      }),
    });
    state.hasSettings = true;
    pollLog();
  } catch (e) {
    state.running = false;
    toast(e.message);
    resetRunUI('failed', '启动失败');
  }
}

async function pauseRun() {
  if (!state.taskId || !state.running) return;
  if (!confirm('暂停后可以补充材料或完成需要手动操作的步骤，再继续。\n\n当前正在执行的步骤可能会被中断，确定暂停吗？')) return;
  try {
    await api(`/api/task/${state.taskId}/pause`, { method: 'POST' });
    toast('正在暂停，等待当前步骤收尾…', 5000);
    $('btnPause').disabled = true;
  } catch (e) {
    toast(`暂停失败：${e.message}`);
    $('btnPause').disabled = false;
  }
}

async function resumeTask() {
  if (importing) return toast('材料正在导入，请稍候');
  if (document.activeElement?.matches('.mat-image-hint')) document.activeElement.blur();
  if (!await materialSave) return toast('材料顺序保存失败，请重新调整后再开始');
  if (reportModels.loading) return toast('模型列表正在加载，请稍后重试');
  if (!state.taskId) return;
  const permission = $('fPermission').value;
  if (permission === 'danger-full-access' &&
      !confirm('完全访问会关闭所选驱动的命令沙箱和审批，模型可以执行任意本机命令。\n\n继续使用完全访问吗？')) {
    return;
  }
  $('pauseBox').hidden = true;
  $('result').hidden = true;
  $('fDriver').disabled = true;
  reportModels.lockModelControls(true);
  $('btnRun').disabled = true;
  $('btnCancel').hidden = false;
  $('btnPause').hidden = $('fDriver').value !== 'dsh';
  $('btnPause').disabled = false;
  $('logState').textContent = '继续中…';
  setState('running', '继续中…');
  state.running = true;
  state.logSeq = 0;
  appendLog([[0, 'app', '===== 继续上一次 DSH 会话 =====']]);
  setProgress({
    pct: 2,
    stage: '继续 DSH 会话',
    state: 'running',
    elapsed: 0,
    complete: false,
    steps: [
      { key: 'start', label: '继续 DSH 会话', state: 'active' },
      { key: 'write', label: '继续撰写正文', state: 'pending' },
      { key: 'docx', label: '生成 DOCX', state: 'pending' },
      { key: 'pdf', label: '导出 PDF', state: 'pending' },
      { key: 'finish', label: '报告完成', state: 'pending' },
    ],
  });
  const currentPaste = $('pasteText').value.trim();
  const newPaste = currentPaste === state.pasteAtRun ? '' : currentPaste;
  try {
    await api(`/api/task/${state.taskId}/resume`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        course_key: $('fCourseKey').value,
        export_pdf: $('fPdf').checked,
        review_pdf: $('fReview').checked,
        content_review: $('fContent').checked,
        image_review: $('fPhotos').checked,
        token_budget: state.tokenBudget || 0,
        ...qualityOptions('f'),
        outname: $('fOutName').value.trim(),
        permission_mode: permission,
        driver: $('fDriver').value,
        ...reportModels.modelSelection(),
        api_key: $('fDriver').value === 'dsh' ? $('fApiKey').value.trim() : '',
        paste_text: newPaste,
        extra: $('fExtra').value.trim(),
      }),
    });
    state.pasteAtRun = currentPaste;
    pollLog();
  } catch (e) {
    state.running = false;
    toast(`继续失败：${e.message}`);
    resetRunUI('paused', '已暂停');
    showPaused($('pauseReason').textContent);
  }
}

async function endPaused() {
  if (!state.taskId) return;
  if (!confirm('结束本次任务？已经生成的文件会保留，但之后不能再从当前会话继续。')) return;
  try {
    await api(`/api/task/${state.taskId}/cancel`, { method: 'POST' });
    $('pauseBox').hidden = true;
    $('result').hidden = true;
    resetRunUI('idle', '已结束');
    toast('已结束本次任务');
  } catch (e) {
    toast(`结束失败：${e.message}`);
  }
}

function appendLog(lines) {
  const box = $('log');
  const frag = document.createDocumentFragment();
  for (const [, stream, text] of lines) {
    const span = document.createElement('span');
    span.className = `s-${stream}`;
    span.textContent = text + '\n';
    frag.appendChild(span);
  }
  box.appendChild(frag);
  box.scrollTop = box.scrollHeight;
}

function monitor(owner, label, route, consume) {
  clearTimeout(owner.timer);
  const task = owner === rstate ? state : owner;
  const id = task.taskId;
  const ticket = owner.pollTicket = Symbol();
  const active = () => owner.pollTicket === ticket && task.taskId === id && owner.running;
  let failures = 0;
  async function tick() {
    if (!active()) return;
    try {
      const reply = await api('/api/task/' + id + '/' + route + '?from=' + owner.logSeq,
        {signal: AbortSignal.timeout(20000)});
      if (!active()) return;
      if (failures) $(label).textContent = '已恢复连接';
      failures = 0;
      await consume(reply);
    } catch (err) {
      if (!active()) return;
      failures++;
      $(label).textContent = '正在重连（第 ' + failures + ' 次）';
      if (failures >= 6) {
        owner.running = false;
        if (owner === rstate) { setReplayRunning(false); setState('idle','状态未知'); }
        else (owner === noteState ? resetNoteRunUI : resetRunUI)('failed', '状态未知');
        toast('暂时无法确认后台状态，请从历史任务恢复。后台任务可能仍在运行。', 9000);
        return;
      }
    }
    if (active()) owner.timer = setTimeout(tick, Math.min(8000, 1100 * (2 ** failures)));
  }
  owner.timer = setTimeout(tick, 700);
}

function pollLog() {
  monitor(state, 'logState', 'log', async data => {
    if (data.lines.length) {
      appendLog(data.lines);
      state.logSeq = data.total;
    }
    state.lastFiles = data.files || [];
    state.revising = data.progress?.revision ?? state.revising;
    if (data.progress) setProgress(data.progress);
    setUsage(data.usage);
    const draft = data.progress?.review?.draft_id;
    if (data.state === 'running' && (data.progress?.pct >= 96 || draft) &&
        ($('reportDraft').hidden || (draft && draft !== state.previewVersion && !state.revising))) {
      refreshVersions(true, draft);
    }
    if (data.state !== 'running') {
      state.running = false;
      if (data.state === 'done') {
        if (state.revising) $('revisionText').value = '';
        resetRunUI('done', data.progress?.complete === false ? '部分完成' : '已完成');
        showResult(data.files || [], data.progress?.review);
      } else if (data.state === 'paused') {
        resetRunUI('paused', '已暂停');
        showPaused(data.pause_reason || '');
      } else if (data.state === 'canceled') {
        resetRunUI('idle', '已中止');
      } else {
        resetRunUI('failed', state.revising ? '修改失败' : '失败');
        $('logState').textContent = '失败，看日志最后几行';
      }
      if (['failed', 'canceled'].includes(data.state)) {
        if (data.files?.length) {
          showRetainedResult(data.files, data.progress?.review, data.state, state.revising);
        } else if (state.revising) {
          $('result').hidden = false;
          refreshVersions();
        }
      }
      state.revising = false;
    }
  });
}

function formatDuration(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  if (sec < 60) return `${sec} 秒`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return s ? `${m} 分 ${s} 秒` : `${m} 分钟`;
}

function renderSteps(steps) {
  const ol = $('psteps');
  ol.innerHTML = '';
  if (!Array.isArray(steps) || !steps.length) return;
  for (const s of steps) {
    const li = document.createElement('li');
    const state = s.state || 'pending';
    li.className = `pstep ${state}`;
    li.title = s.label || '';
    const dot = document.createElement('i');
    const label = document.createElement('span');
    label.textContent = s.label || '';
    li.append(dot, label);
    ol.appendChild(li);
  }
}

function updateTopProgress(pct, complete, bad, paused) {
  const top = $('topProgress');
  top.hidden = false;
  top.classList.toggle('full', !!complete);
  top.classList.toggle('bad', !!bad);
  top.classList.toggle('paused', !!paused);
  $('topFill').style.width = pct + '%';
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

function showUsage(el, usage) {
  const expanded = el.querySelector('details')?.open;
  el.replaceChildren();
  el.hidden = !usage?.steps;
  if (el.hidden) return;
  const details = document.createElement('details');
  details.open = expanded ?? false;
  const summary = document.createElement('summary');
  const total = usage.missing === usage.steps ? '未知' : fmtNum(usage.totalTokens);
  const budget = usage.budget ? ' / ' + fmtNum(usage.budget) : '';
  summary.textContent = 'Token 累计 ' + total + budget + ' · ' + usage.steps + ' 条用量记录';
  if (usage.missing) summary.textContent += ' · ' + usage.missing + ' 条用量未知';
  if (usage.budget && usage.totalTokens >= usage.budget * 0.8) {
    summary.textContent += usage.totalTokens >= usage.budget ? ' · 已达预算' : ' · 已用至少 80%';
    summary.className = 'budget-warning';
  }
  details.append(summary);
  const phases = Object.keys(usage.phases || {}).length ? usage.phases : {历史用量: usage};
  for (const [name, row] of Object.entries(phases)) {
    const entry = document.createElement('div');
    const count = key => row[key] == null ? '未知' : fmtNum(row[key]);
    entry.textContent = [name + ' ' + count('totalTokens'), '输入 ' + count('inputTokens'),
      '输出 ' + count('outputTokens'), '缓存读 ' + count('cacheReadTokens'),
      '非缓存输入 ' + count('uncached'), '缓存写 ' + count('cacheWriteTokens'), '推理 ' + count('reasoningTokens')].join(' · ');
    details.append(entry);
  }
  const hint = document.createElement('div');
  hint.textContent = '按驱动上报统计，缓存和推理可能已计入总量。未知项未估算。';
  if(usage.simulationRequests)hint.textContent+=' · 实验请求 '+usage.simulationRequests+' 次';
  hint.textContent+=' 命令调用 '+(usage.tools??'未知')+' · 重复命令 '+(usage.repeatCommands??'未知')+' · 复核请求 '+(usage.requests??'未知')+' · 复核耗时 '+(usage.reviewSeconds??'未知')+' 秒';
  details.append(hint);
  el.append(details);
}

function setUsage(usage) {
  showUsage($('tokenLine'), usage);
}

function setProgress(p) {
  if (!p) return;
  const box = $('progress');
  const pct = Math.max(0, Math.min(100, Math.round(p.pct || 0)));
  // 兼容旧版后端：没有 complete 字段时，只有任务成功结束且到 100% 才算完成
  const complete = !!p.complete || (pct >= 100 && p.state === 'done');
  const hidePercent = p.revision && !complete;
  const bad = p.state === 'failed' || p.state === 'canceled';
  const paused = p.state === 'paused';
  box.hidden = false;
  box.classList.toggle('full', complete);
  box.classList.toggle('bad', bad);
  box.classList.toggle('paused', paused);
  if (hidePercent) box.removeAttribute('aria-valuenow');
  else box.setAttribute('aria-valuenow', String(pct));
  $('ppct').hidden = $('pfill').parentElement.hidden = !!hidePercent;
  $('psteps').hidden = !!p.revision;
  $('pfill').style.width = pct + '%';
  $('ppct').textContent = pct + '%';
  if (p.state === 'running' && p.review?.file) $('btnPause').hidden = true;
  $('pstage').textContent = complete ? '✅ ' + (p.stage || '报告已完成') : (p.stage || '');

  const meta = [];
  if (p.elapsed) meta.push(`已用时 ${formatDuration(p.elapsed)}`);
  if (!p.revision && p.state === 'running' && !complete && pct < 90) {
    // 写作阶段没有真实百分比，按预计总时长 9 分钟给出剩余时间
    const left = Math.max(0, 540 - (p.elapsed || 0));
    meta.push(left > 60 ? `预计还要约 ${Math.ceil(left / 60)} 分钟` : '快好了');
  }
  if (complete) meta.push(p.revision ? '原稿可在历史版本中查看' : '报告文件已生成');
  $('pmeta').textContent = meta.join(' · ');

  if (hidePercent) $('topProgress').hidden = true;
  else updateTopProgress(pct, complete, bad, paused);
  renderSteps(p.steps || []);
}

function resetProgress() {
  const box = $('progress');
  box.hidden = true;
  box.classList.remove('full', 'bad', 'paused');
  box.setAttribute('aria-valuenow', '0');
  $('pfill').style.width = '0%';
  $('ppct').textContent = '0%';
  $('pstage').textContent = '准备中…';
  $('pmeta').textContent = '';
  $('psteps').innerHTML = '';
  const top = $('topProgress');
  top.hidden = true;
  top.classList.remove('full', 'bad', 'paused');
  $('topFill').style.width = '0%';
  setUsage(null);
}

function resetRunUI(pill, text) {
  setState(pill, text);
  $('btnRun').disabled = pill === 'paused';
  $('fDriver').disabled = pill === 'paused';
  reportModels.lockModelControls(reportModels.loading);
  $('btnCancel').hidden = true;
  $('btnPause').hidden = true;
  $('btnPause').disabled = false;
  $('pauseBox').hidden = pill !== 'paused';
  $('logState').textContent = text;
  if (pill === 'done') {
    $('runHint').textContent = '报告已生成，见下方结果';
  } else if (pill === 'paused') {
    $('runHint').textContent = '已暂停；补充材料或完成操作后，点「继续写报告」';
  } else {
    $('runHint').textContent = '使用 ' + reportModels.driverLabel() + ' · Ctrl + Enter 开始';
  }
}

function showPaused(reason) {
  $('pauseReason').textContent = reason || '等待你完成操作或补充材料。';
  $('pauseBox').hidden = false;
}

function qualityOptions(p) {
  const opts = {
    strategy: $(p+'Strategy').value,
    detail: $(p+'Detail').value,
    content_rounds: Number($(p+'ContentRounds').value),
    layout_rounds: Number($(p+'LayoutRounds').value),
  };
  if (p === 'f') Object.assign(opts, {
    lab_mode: $('fLabMode').value,
    circuit_mode: $('fCircuitMode').value,
    sim_cross: $('fCross').checked,
    sim_cycles: Number($('fSimCycles').value),
    sim_budget: state.simBudget || 0,
    cover_mode: $('fCoverMode').value,
  });
  return opts;
}

function setQuality(p, opts = {}) {
  if (p === 'f') {
    $('fCircuitMode').value = opts.circuit_mode || '跟随题意';
    $('fCross').checked = !!opts.sim_cross;
    $('fSimCycles').value = opts.sim_cycles || 512;
    $('fLabMode').value = opts.lab_mode || '自动';
    $('fCoverMode').value = opts.cover_mode || '自动';
  }
  $(p+'Strategy').value = opts.strategy || '均衡';
  $(p+'Detail').value = opts.detail || (p === 'f' ? '自动' : '标准');
  $(p+'ContentRounds').value = opts.content_rounds || 1;
  $(p+'LayoutRounds').value = opts.layout_rounds || 1;
  qualityPreview(p);
}

function closeAdvanced(p) {
  const panel = $(p+'Advanced');
  panel.open = false;
  for (const section of panel.querySelectorAll('details')) section.open = false;
}

function qualityPreview(p) {
  const options = qualityOptions(p);
  const parts = [options.strategy, options.detail + '篇幅'];
  if (p === 'f') {
    const mode = options.lab_mode;
    const digital = ['自动', '智能仿真', 'ModelSim', '本地求解', '仅设计图'].includes(mode);
    const analog = ['自动', '智能仿真', 'ngspice', 'Multisim', '仅设计图'].includes(mode);
    $('fSimCycles').closest('label').hidden = !digital;
    $('fCircuitMode').closest('label').hidden = !analog;
    $('fCross').closest('label').hidden = !analog || ['Multisim', '仅设计图'].includes(mode);
    $('labHint').textContent = mode === '关闭' ? '本次仅使用材料和通用分析工具。'
      : '自动模式按任务要求和已有证据选用工具。指定软件需要在本机可用。';
    parts.push('实验工具 ' + mode);
    if (state.qualitySummary) parts.push(state.qualitySummary);
  }
  $(p+'Preflight').textContent = parts.join(' · ');
}

for (const id of ['fLabMode', 'fCoverMode', 'fCircuitMode', 'fCross']) {
  $(id).onchange = () => qualityPreview('f');
}
for (const p of ['f', 'n']) {
  $(p+'Strategy').onchange = () => {
    const strategy = $(p+'Strategy').value;
    if (strategy !== '自定义') {
      $(p+'ContentRounds').value = $(p+'LayoutRounds').value = strategy === '质量优先' ? 2 : 1;
    }
    qualityPreview(p);
  };
  $(p+'Detail').onchange = () => qualityPreview(p);
  qualityPreview(p);
}

function describeChange(change) {
  const {key, before, after, reason} = change;
  const title = [key, Array.isArray(reason) ? reason.join('、') : reason].filter(Boolean).join(' · ');
  if (change.original_formula && change.word_math?.objects) return title + ' · 已核对 Word 公式对象';
  if (!Array.isArray(before) || !Array.isArray(after)) {
    return before === after ? title : title + ' · ' + before + ' → ' + after;
  }
  const changes = [];
  for (const [index, row] of before.entries()) {
    if (!Array.isArray(row)) continue;
    for (const [column, value] of row.entries()) {
      const updated = after[index]?.[column];
      if (value !== updated) {
        const label = before[0]?.[column] || '第 ' + (column + 1) + ' 列';
        changes.push('第 ' + (index + 1) + ' 行 ' + label + ' ' + value + ' → ' + updated);
      }
    }
  }
  return [title, ...changes].join(' · ');
}

function showReview(result, review = {}) {
  result.hidden = !review.message;
  const warning = review.partial || review.content?.partial || [review.status, review.content?.status, review.photos?.status]
    .some(x => ['manual','unverified','canceled'].includes(x));
  result.textContent = (warning ? '⚠ ' : '') + (review.message || '');
  const extra=(title,rows)=>{
    if (!rows?.length) return;
    const d=document.createElement('details'), h=document.createElement('summary');
    h.textContent=title+' · '+rows.length; d.append(h);
    for(const text of rows){const line=document.createElement('div');line.textContent=text;d.append(line);}
    result.append(d);
  };
  const entries=Object.entries(review.preflight||{});
  const benchKeys=['实验工具','设计依据','验证记录','最大绝对偏差','采样依据'];
  const isBench=key=>benchKeys.includes(key)||key.startsWith('分模块核验')||key.startsWith('非线性目标');
  extra('生成前检查',entries.filter(([key])=>!isBench(key)).map(pair=>pair.join(' · ')));
  extra('自主实验',entries.filter(([key])=>isBench(key)).map(pair=>pair.join(' · ')));
  extra('仍需核对的页面',Object.entries(review.pending_pages||{}).map(pair=>pair.join(' · ')));
  extra('实验图表核对',review.content?.requirements?.map(x=>x.item+' · '+x.evidence));
  extra('未引用的内嵌图（未送独立复核）',review.photos?.skipped_embedded);
  extra('未采纳的修订段落',review.content?.rolled_back);
  extra('图表渲染',review.charts?.map(x=>x.caption+' · '+x.engine));
  extra('材料缺失',review.content?.checks?.filter(x=>x.category==='missing').map(x=>x.item+' · '+x.evidence));
  extra('修改记录', review.content?.diff?.map(describeChange));
  extra('排版操作',review.changes?.map?.(x=>JSON.stringify(x)));
  if(review.archive && review.task_id && !review.previous_available){
    for(const action of ['open','restore']){
      const btn=document.createElement('button');btn.type='button';btn.className='btn';
      btn.textContent=action==='open'?'查看初稿':'恢复初稿';
      btn.onclick=async()=>{
        if (action === 'open' && review.draft_id && review.task_id === state.taskId) {
          return openVersion(review.draft_id, 'docx');
        }
        if(action==='restore'&&!confirm('将备份当前版本并恢复 Word 初稿，PDF 需要重新导出。'))return;
        try{const a=await api('/api/task/'+review.task_id+'/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({target:'draft',archive:review.archive})});
          if (a.review) {
            if (result.id === 'reviewResult') {
              const {task} = await api('/api/task/' + review.task_id);
              if (task.id === state.taskId) showResult(task.files || [], task.progress?.review || a.review);
            } else {
              showReview(result, a.review);
            }
          }
        }catch(e){toast(e.message);}
      };result.append(btn);
    }
  }
  if (review.photos) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = review.photos.message;
    details.appendChild(summary);
    details.open = ['manual', 'unverified'].includes(review.photos.status);
    for (const item of review.photos.items || []) {
      const row = document.createElement('div');
      row.textContent = [item.path, item.caption, item.finding, item.excerpt ? '使用正文摘录' : ''].filter(Boolean).join(' · ');
      details.appendChild(row);
    }
    result.appendChild(details);
  }
  const content = review.content;
  if (content) {
    const labels = {pass: '通过', issue: '有问题', unknown: '待核对'};
    const message = document.createElement('div');
    const model = content.model ?? review.model;
    const effort = content.effort ?? review.effort;
    message.textContent = (content.status === 'local' || content.method === 'word_math') ? content.message
      : [content.message, model || '默认模型', effort || '默认强度'].join(' · ');
    if (content.scope) message.textContent += ' · ' + content.scope;
    result.appendChild(message);
    if (review.figures) {
      const figures = document.createElement('div');
      figures.textContent = review.figures;
      result.appendChild(figures);
    }
    const firstTitle = review.revision ? '局部修改复查' : '初稿内容核对';
    for (const [key, title] of [['checks', firstTitle], ['recheck', '修订副本核对']]) {
      if (!content[key]?.length) continue;
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      const pending = content[key].filter(c => c.status !== 'pass').length;
      summary.textContent = title + ' · ' + content[key].length + ' 项，' + pending + ' 项待确认';
      details.appendChild(summary);
      details.open = pending > 0 && content.status !== 'revised';
      for (const item of content[key]) {
        const row = document.createElement('div');
        row.textContent = [(item.category==='missing'?'材料缺失':labels[item.status]) + (item.reused ? '（复用初检）' : ''), item.item, item.evidence].join(' · ');
        if (item.status !== 'pass') row.style.color = 'var(--amber)';
        details.appendChild(row);
      }
      result.appendChild(details);
    }
  }
  for (const [key, title] of [['initial', '初稿'], ['recheck', '修订稿']]) {
    if (!review[key]) continue;
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = title + '逐页记录';
    details.appendChild(summary);
    details.open = warning;
    for (const [page, finding] of Object.entries(review[key]).sort()) {
      const row = document.createElement('div');
      const reused = key === 'recheck' && review.reused_pages?.includes(page);
      row.textContent = page + ' · ' + (finding === 'PASS' ? '通过' : finding) + (reused ? '（复用初检）' : '');
      details.appendChild(row);
    }
    result.appendChild(details);
  }
}

function showRetainedResult(files, review, runState, revising) {
  showResult(files, review);
  $('result').classList.add('incomplete');
  if (revising) {
    $('resultTitle').textContent = '已保留的原稿';
    $('reviewSummary').textContent = runState === 'canceled'
      ? '可以继续调整修改要求后重试。'
      : '请查看运行日志中的失败原因，调整修改要求后重试。';
    $('reviewSummary').hidden = false;
  } else {
    $('resultTitle').textContent = '保留的报告 · ' + (runState === 'failed' ? '本次运行未完成' : '已中止');
  }
}

function showResult(files, review = {}) {
  showReview($('reviewResult'), review);
  $('checkDetails').open = false;
  $('checkDetails').hidden = $('reviewResult').hidden;
  const content = review.content || {};
  const checks = content.second?.recheck || content.recheck || content.checks || [];
  const missing = checks.filter(check => check.status !== 'pass' && check.category === 'missing');
  const summary = [content.message, review.message];
  if (content.diff?.length && content.method !== 'word_math') summary.unshift('已修改 ' + content.diff.length + ' 处');
  if (missing.length) summary.push('待补材料 ' + missing.length + ' 项');
  $('reviewSummary').textContent = summary.filter(Boolean).join(' · ');
  $('reviewSummary').hidden = !$('reviewSummary').textContent;
  $('revisionPanel').hidden = $('versionDetails').hidden = true;
  refreshVersions();
  const box = $('result');
  const actions = $('resultActions');
  actions.innerHTML = '';
  const docx = files.find((f) => f.name.toLowerCase().endsWith('.docx'));
  const pdf = files.find((f) => f.name.toLowerCase().endsWith('.pdf'));
  $('resultTitle').textContent = docx
    ? `✅ ${review.revision ? '已另存修订版' : '报告已完成'}：${docx.name}（${docx.size}）`
    : '⚠ 运行结束，但没在输出目录找到 DOCX';

  const mk = (label, cls, fn) => {
    const b = document.createElement('button');
    b.className = `btn ${cls}`;
    b.textContent = label;
    b.onclick = fn;
    actions.appendChild(b);
  };
  if (docx && review.pdf_requested && !pdf) $('resultTitle').textContent = '⚠ Word 已生成，PDF 未完成';
  box.classList.toggle('incomplete', !docx || (!!review.pdf_requested && !pdf));
  if (docx) mk('打开 Word', 'primary', () => openTarget('docx'));
  if (pdf) mk('打开 PDF', 'ghost', () => openTarget('pdf'));
  if (docx && !pdf) mk('导出 PDF', 'ghost', exportPdf);
  mk('输出目录', 'ghost', () => openTarget('out'));
  box.hidden = false;
}

function resetRevisions() {
  state.revising = false;
  state.versionTicket = null;
  state.readingVersions = false;
  state.previewVersion = '';
  state.externalVersion = false;
  $('revisionText').value = '';
  $('revisionBase').replaceChildren();
  $('reportDraft').hidden = $('revisionPanel').hidden = $('versionDetails').hidden = true;
  $('versionDetails').open = false;
}

async function openVersion(id, format) {
  try {
    await api('/api/task/' + state.taskId + '/version/open', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({id, format}),
    });
  } catch (error) {
    toast('打开版本失败：' + error.message, 5500);
  }
}

function revisionHint() {
  const selected = $('revisionBase').value;
  const hint = $('revisionHint');
  if (selected) hint.textContent = '基于所选历史版本另存，当前版本仍可查看。';
  else if (state.externalVersion) hint.textContent = '当前 Word 包含手动编辑或来自旧任务，将在副本上修改。';
  else hint.textContent = '修改后另存版本。需要补充图片时，先在材料区导入。';
}

async function refreshVersions(running = false, draftId = '') {
  const taskId = state.taskId;
  if (!taskId || (running && state.readingVersions)) return;
  const ticket = state.versionTicket = Symbol();
  state.readingVersions = true;
  let data;
  try {
    data = await api('/api/task/' + taskId + '/versions', {signal: AbortSignal.timeout(10000)});
  } catch (error) {
    if (!running && taskId === state.taskId && ticket === state.versionTicket) {
      toast('读取历史版本失败：' + error.message, 5000);
    }
    return;
  } finally {
    if (ticket === state.versionTicket) state.readingVersions = false;
  }
  if (taskId !== state.taskId || ticket !== state.versionTicket || running !== state.running) return;
  const list = data.versions || [];
  if (running) {
    const draft = list.find(item => item.docx && item.id === draftId) || list.find(item => item.docx);
    if (!draft) return;
    state.previewVersion = draft.id;
    const prior = draft.id !== draftId || state.revising;
    $('draftLabel').textContent = prior ? '后台处理中，可先查看已保存的版本' : '初稿已生成，正在后台检查';
    $('btnOpenDraft').textContent = prior ? '查看已保存版本' : '打开初稿';
    $('btnOpenDraft').onclick = () => openVersion(draft.id, 'docx');
    $('reportDraft').hidden = false;
    return;
  }
  state.externalVersion = !!data.external;
  const select = $('revisionBase');
  const previousBase = $('revisionText').value.trim() && select.value;
  select.replaceChildren(new Option(data.external ? '以当前 Word 为基础' : '以当前版本为基础', ''));
  const container = $('versionList');
  container.replaceChildren();
  for (const item of list) {
    const title = [item.label, item.created?.slice(0, 19).replace('T', ' ')].filter(Boolean).join(' · ');
    if (item.docx) select.add(new Option(title, item.id));
    const row = document.createElement('div');
    row.className = 'version-row';
    const description = document.createElement('div');
    description.textContent = (item.id === data.current_id ? '当前 · ' : '') + title;
    if (item.summary) {
      const caption = document.createElement('div');
      caption.className = 'muted small';
      caption.textContent = item.summary;
      description.appendChild(caption);
    }
    row.appendChild(description);
    for (const format of ['docx', 'pdf']) {
      if (!item[format]) continue;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn ghost small';
      button.textContent = format === 'pdf' ? 'PDF' : 'Word';
      button.onclick = () => openVersion(item.id, format);
      row.appendChild(button);
    }
    container.appendChild(row);
  }
  $('versionDetails').hidden = !list.length;
  if (previousBase && list.some(item => item.id === previousBase && item.docx)) select.value = previousBase;
  select.hidden = select.options.length === 1;
  $('revisionPanel').hidden = !data.can_revise;
  revisionHint();
}

async function reviseReport() {
  const instruction = $('revisionText').value.trim();
  if (!instruction) {
    $('revisionText').focus();
    return toast('请写下希望修改的内容');
  }
  if (!await materialSave) return toast('请先重新保存材料顺序');
  if (reportModels.loading) return toast('请等待模型列表加载完成');
  const driver = $('fDriver').value;
  const payload = {
    instruction, base_id: $('revisionBase').value || undefined,
    driver, ...reportModels.modelSelection(), api_key: driver === 'dsh' ? $('fApiKey').value.trim() : '',
    export_pdf: $('fPdf').checked, review_pdf: $('fReview').checked,
    content_review: $('fContent').checked, image_review: $('fPhotos').checked,
  };
  $('revisionPanel').inert = true;
  try {
    await api('/api/task/' + state.taskId + '/revise', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
    });
  } catch (error) {
    $('revisionPanel').inert = false;
    refreshVersions();
    throw error;
  }
  state.logSeq = 0;
  state.hasSettings = true;
  state.running = state.revising = true;
  $('result').hidden = true;
  $('btnRun').disabled = $('fDriver').disabled = true;
  reportModels.lockModelControls(true);
  $('btnPause').hidden = true;
  $('btnCancel').hidden = false;
  $('logbox').hidden = false;
  $('log').textContent = '';
  $('logState').textContent = '修改中…';
  $('runHint').textContent = '正在修改报告';
  resetProgress();
  setState('running', '修改中…');
  setProgress({revision: true, stage: '正在准备修改副本', state: 'running'});
  pollLog();
}

async function openTarget(target) {
  try {
    await api(`/api/task/${state.taskId}/open`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target }),
    });
  } catch (e) { toast(e.message); }
}

async function exportPdf() {
  const taskId = state.taskId;
  toast('正在用本机 Word 转 PDF…', 6000);
  try {
    await api('/api/task/' + taskId + '/pdf', { method: 'POST' });
    if (taskId !== state.taskId || state.running) return;
    toast('PDF 已导出');
    const data = await api('/api/task/' + taskId);
    if (taskId === state.taskId && !state.running) showResult(data.task.files || [], data.task.progress?.review);
  } catch (e) { toast(`导出失败：${e.message}`); }
}

/* ================= 复习笔记 ================= */
function readNoteInfo() {
  return {
    course: $('nCourse').value.trim(),
    exam_type: $('nExamType').value,
    exam_date: $('nExamDate').value,
    open_book: $('nOpenBook').value,
    question_types: $('nQuestionTypes').value.trim(),
  };
}

function writeNoteInfo(info = {}) {
  if (info.course !== undefined) $('nCourse').value = info.course || '';
  if (info.exam_type && [...$('nExamType').options].some((o) => o.value === info.exam_type)) {
    $('nExamType').value = info.exam_type;
  }
  if (info.exam_date !== undefined) $('nExamDate').value = info.exam_date || '';
  if (info.open_book && [...$('nOpenBook').options].some((o) => o.value === info.open_book)) {
    $('nOpenBook').value = info.open_book;
  }
  if (info.question_types !== undefined) $('nQuestionTypes').value = info.question_types || '';
}

function renderNoteMats() {
  const groups = { courseware: [], paper: [], extra: [] };
  (noteState.materials || []).forEach((m) => {
    const role = noteRoleOf(m);
    (groups[role] || groups.courseware).push(m);
  });
  const render = (ul, items, emptyText) => {
    ul.innerHTML = '';
    if (!items.length) {
      const li = document.createElement('li');
      li.className = 'note-empty';
      li.textContent = emptyText;
      ul.appendChild(li);
      return;
    }
    items.forEach((m) => {
      const li = document.createElement('li');
      li.className = 'mat';
      const imgCount = (m.images || []).length;
      li.innerHTML = `
        <div class="ico">${icoOf(m.kind)}</div>
        <div class="meta">
          <div class="nm"></div>
          <div class="sub"></div>
        </div>
        <button class="del" title="移除">×</button>`;
      li.querySelector('.nm').textContent = m.name;
      li.querySelector('.sub').textContent =
        [m.kind, m.size, m.note, imgCount ? `内嵌图 ${imgCount}` : '']
          .filter(Boolean).join(' · ');
      li.querySelector('.del').onclick = () => noteRemoveMat(m.path);
      ul.appendChild(li);
    });
  };
  render($('nCourseList'), groups.courseware, '还没有课件；至少上传一份 PPTX / PDF / DOCX');
  render($('nPaperList'), groups.paper, '没有往年试卷（可选）：将按课件强调程度估算重点');
  const has = groups.courseware.length > 0;
  const paused = !$('nPauseBox').hidden;
  $('nRun').disabled = !has || !!noteWrites || noteState.running || !noteState.skillOk || paused;
  if (!noteState.skillOk) {
    $('nRunHint').textContent = '没找到 exam-cram-notes skill：先在 config.json 配置 note_skill_root';
  } else {
    $('nRunHint').textContent = has
      ? `已就绪：${groups.courseware.length} 份课件、${groups.paper.length} 套试卷 · 全程自动`
      : '上传课件后点这里，全程自动，不需要再回答 skill 的问题';
  }
}

function noteChapterNorm(s) {
  return String(s || '').replace(/\s+/g, '').toLowerCase();
}

function collectNoteChapters() {
  const out = [];
  const seen = new Set();
  const add = (s) => {
    s = String(s || '').trim();
    if (!s) return;
    const key = noteChapterNorm(s);
    if (seen.has(key)) return;
    seen.add(key);
    out.push(s);
  };
  document.querySelectorAll('#nChapterList input[data-chapter]:checked')
    .forEach((el) => add(el.dataset.chapter));
  $('nChapterCustom').value.split(/\r?\n/).forEach(add);
  return out;
}

function collectNoteChaptersForRun() {
  // 没有显式限定范围时返回空数组，后端按“全部章节”处理
  return noteState.chaptersExplicit ? collectNoteChapters() : [];
}

function setNoteChapterState() {
  if ($('notesSummary').parentElement.open) summarizeInputs(true);
  const selected = collectNoteChapters();
  const total = noteState.chapterCandidates.length;
  const hasCustom = $('nChapterCustom').value.trim().length > 0;
  if (!total && !hasCustom) {
    $('nChapterState').textContent = '未识别到章节，可在下方手动填写范围';
    return;
  }
  if (!noteState.chaptersExplicit || !selected.length) {
    $('nChapterState').textContent = total
      ? `识别到 ${total} 个章节；将生成全部章节`
      : '未识别到章节；将生成全部章节';
    return;
  }
  $('nChapterState').textContent =
    `识别到 ${total} 个章节；已选 ${selected.length} 项${hasCustom ? '（含自定义范围）' : ''}`;
}

function renderNoteChapters(candidates, preferred) {
  noteState.chapterCandidates = Array.isArray(candidates) ? candidates : [];
  const list = $('nChapterList');
  list.innerHTML = '';
  const pref = Array.isArray(preferred) ? preferred : null;
  const prefSet = pref ? new Set(pref.map(noteChapterNorm)) : null;
  const candidateKeys = new Set(noteState.chapterCandidates.map((c) => noteChapterNorm(c.title)));

  if (!noteState.chapterCandidates.length) {
    const empty = document.createElement('div');
    empty.className = 'chapter-empty';
    empty.textContent = '没有从课件里识别到章级标题。可以点「从课件识别章节」重试，或在下方直接填写范围。';
    list.appendChild(empty);
  } else {
    for (const c of noteState.chapterCandidates) {
      const item = document.createElement('label');
      item.className = 'chapter-item';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.dataset.chapter = c.title;
      cb.checked = prefSet === null ? true : prefSet.has(noteChapterNorm(c.title));
      cb.addEventListener('change', () => {
        noteState.chaptersTouched = true;
        noteState.chaptersExplicit = true;
        setNoteChapterState();
      });
      const title = document.createElement('span');
      title.className = 'ch-title';
      title.textContent = c.title;
      item.append(cb, title);
      if (c.source) {
        const src = document.createElement('span');
        src.className = 'ch-src';
        src.textContent = c.source;
        item.appendChild(src);
      }
      list.appendChild(item);
    }
  }

  if (prefSet) {
    const extras = pref.filter((p) => !candidateKeys.has(noteChapterNorm(p)));
    $('nChapterCustom').value = extras.join('\n');
  }
  setNoteChapterState();
}

async function loadNoteChapters() {
  if (!noteState.taskId) {
    renderNoteChapters([], null);
    return;
  }
  const prev = collectNoteChapters();
  let preferred;
  if (prev.length || noteState.chaptersTouched) {
    preferred = prev;
  } else if (noteState.savedChapters !== null) {
    preferred = noteState.savedChapters;
  } else {
    preferred = null;
  }
  const seq = ++noteState.chapterSeq;
  const expectedTask = noteState.taskId;
  try {
    const d = await api(`/api/task/${noteState.taskId}/chapters`);
    if (seq !== noteState.chapterSeq || expectedTask !== noteState.taskId) return;
    if (d.before && d.after && versions.get(expectedTask) === d.before)
      versions.set(expectedTask, d.after);
    noteState.savedChapters = null;
    renderNoteChapters(d.chapters || [], noteState.chaptersTouched ? collectNoteChapters() : preferred);
  } catch (e) {
    if (seq === noteState.chapterSeq) {
      setNoteChapterState();
      const msg = String(e.message || e);
      if (msg.includes('404')) {
        toast('当前运行的后端还是旧版本，请完全退出 ReportWriter 后重新启动。', 7000);
      } else {
        toast(`识别章节失败：${msg}`);
      }
    }
  }
}

function noteChapterSelectAll(checked) {
  document.querySelectorAll('#nChapterList input[data-chapter]')
    .forEach((el) => { el.checked = checked; });
  if (!checked) $('nChapterCustom').value = '';
  noteState.chaptersTouched = true;
  // “全选”= 全部章节（不显式限定，避免漏掉未识别到的章节）；有自定义范围时仍算显式
  noteState.chaptersExplicit = !checked
    ? false
    : $('nChapterCustom').value.trim().length > 0;
  setNoteChapterState();
}

function showNoteWarnings(role, warnings) {
  const el = role === 'paper' ? $('nPaperWarn') : $('nCourseWarn');
  const other = role === 'paper' ? $('nCourseWarn') : $('nPaperWarn');
  if (!warnings || !warnings.length) {
    el.hidden = true;
    el.textContent = '';
    return;
  }
  el.hidden = false;
  el.textContent = '⚠ ' + warnings.join('；');
  if (other) other.hidden = true;
}

async function noteEnsureTask() {
  const info = readNoteInfo();
  if (!info.course) {
    toast('请先填写课程名称');
    $('nCourse').focus();
    return null;
  }
  try {
    const data = await api('/api/note/task', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ taskId: noteState.taskId, info }),
    });
    // Saving course metadata doesn't change the chapter list. Reloading it
    // here competes with the following upload/run and can reset a selection.
    noteState.taskId = data.task.id;
    return noteState.taskId;
  } catch (e) {
    toast(`创建笔记任务失败：${e.message}`);
    return null;
  }
}

function applyNoteTask(task, syncFields = true) {
  noteState.taskId = task.id;
  if (task.material_version) versions.set(task.id, task.material_version);
  noteState.materials = task.materials || [];
  noteState.files = task.files || [];
  if (syncFields) writeNoteInfo(task.info || {});
  const o = task.opts || {};
  if (syncFields) {
    $('nApiKey').value = '';
    $('nPermission').value = 'workspace-write';
    $('nCourseFolder').value = $('nPaperFolder').value = '';
    closeAdvanced('n');
    $('nContent').checked = o.content_review !== false;
    setQuality('n',o);
    noteState.tokenBudget = Number(o.token_budget || 0);
    $('nPdf').checked = o.export_pdf !== false;
    $('nReview').checked = $('nPdf').checked && o.review_pdf !== false;
    noteState.review = task.progress?.review || {};
    noteState.hasSettings = !!o.driver;
    $('nDriver').value = o.driver || state.defaultDriver;
    noteModels.loadModels(o.driver ? o : undefined);
    if (o.permission_mode && [...$('nPermission').options].some((x) => x.value === o.permission_mode)) {
      $('nPermission').value = o.permission_mode;
    }
    $('nExtra').value = o.extra || '';
    noteState.savedChapters = Array.isArray(o.chapters) && o.chapters.length
      ? o.chapters.slice() : null;
    noteState.chaptersTouched = false;
    noteState.chaptersExplicit = !!noteState.savedChapters;
    noteState.chapterCandidates = [];
    $('nChapterCustom').value = '';
    $('nCourseRange').value = '';
    renderNoteChapters([], null);
  }
  noteModels.updateDriverUI();
  noteModels.updateModelHint();
  renderNoteMats();
  const hasCourseware = noteState.materials.some((m) => noteRoleOf(m) === 'courseware');
  if (hasCourseware) {
    loadNoteChapters();
  } else {
    ++noteState.chapterSeq;
    renderNoteChapters([], null);
  }
  setNoteUsage((task.run && task.run.usage) || null);
}

function fileSupportsRange(file) {
  return /\.(pdf|pptx)$/i.test(file.name || '');
}

async function noteUpload(role, fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  if (role !== 'courseware') return noteUploadBatch(role, files);
  const info = readNoteInfo();
  if (!info.course) {
    toast('请先填写课程名称');
    $('nCourse').focus();
    return;
  }
  if (!files.some(fileSupportsRange)) return noteUploadBatch(role, files);
  openRangeDialog(files);
}

function noteUploadBatch(role, files) {
  return queueNote(() => performBatch(role, files));
}
async function performBatch(role, files) {
  const tid = await noteEnsureTask();
  if (!tid) return;
  const fd = new FormData();
  files.forEach((f) => fd.append('files', f, f.name));
  toast(`正在解析 ${files.length} 个文件…`, 8000);
  try {
    const data = await api(`/api/task/${tid}/upload?role=${encodeURIComponent(role)}`,
      { method: 'POST', body: fd });
    applyNoteTask(data.task, false);
    showNoteWarnings(role, data.warnings);
    toast(`已加入 ${data.added.length} 个${role === 'paper' ? '试卷' : '课件'}文件`);
  } catch (e) {
    toast(`上传失败：${e.message}`);
  }
}

async function noteUploadOne(tid, file, range) {
  const fd = new FormData();
  fd.append('files', file, file.name);
  const qs = `?role=courseware` + (range ? `&range=${encodeURIComponent(range)}` : '');
  return api(`/api/task/${tid}/upload${qs}`, { method: 'POST', body: fd });
}

function openRangeDialog(files) {
  rangeState.files = files;
  rangeState.busy = false;
  const list = $('rangeList');
  list.innerHTML = '';
  const preset = $('nCourseRange').value.trim();
  files.forEach((f, i) => {
    const row = document.createElement('div');
    row.className = 'range-item';
    const meta = document.createElement('div');
    const name = document.createElement('div');
    name.className = 'ri-name';
    name.textContent = f.name;
    const sub = document.createElement('div');
    sub.className = 'ri-sub';
    const supported = fileSupportsRange(f);
    sub.textContent = supported
      ? 'PDF / PPTX：填页码范围，留空=全部'
      : '该格式不支持页码范围，按全文抽取';
    meta.append(name, sub);
    const input = document.createElement('input');
    input.type = 'text';
    input.placeholder = supported ? '例 1-20,35-40' : '全文';
    input.value = supported ? preset : '';
    input.disabled = !supported;
    input.dataset.index = String(i);
    row.append(meta, input);
    list.appendChild(row);
  });
  $('rangeWarn').hidden = true;
  $('rangeWarn').textContent = '';
  $('rangeStatus').textContent = `${files.length} 个文件`;
  $('rangeStart').disabled = false;
  $('rangeStart').textContent = `开始上传（${files.length} 个）`;
  $('rangeClearAll').disabled = false;
  $('rangeClose').disabled = false;
  $('rangeModal').hidden = false;
}

function closeRangeDialog() {
  if (rangeState.busy) return;
  $('rangeModal').hidden = true;
  rangeState.files = [];
}

async function startRangeUpload() {
  if (rangeState.busy || !rangeState.files.length) return;
  rangeState.busy = true;
  $('rangeStart').disabled = true;
  $('rangeClearAll').disabled = true;
  $('rangeClose').disabled = true;
  const tid = await noteEnsureTask();
  if (!tid) {
    rangeState.busy = false;
    $('rangeStart').disabled = false;
    $('rangeClearAll').disabled = false;
    $('rangeClose').disabled = false;
    return;
  }
  const items = rangeState.files.map((file, i) => {
    const input = document.querySelector(`#rangeList input[data-index="${i}"]`);
    const range = input && !input.disabled ? input.value.trim() : '';
    return { file, range };
  });
  const warnings = [];
  const failed = [];
  let ok = 0;
  for (let i = 0; i < items.length; i++) {
    const { file, range } = items[i];
    $('rangeStatus').textContent = `正在上传 ${i + 1}/${items.length}：${file.name}`;
    try {
      const data = await noteUploadOne(tid, file, range);
      if (data.warnings && data.warnings.length) warnings.push(...data.warnings);
      ok++;
    } catch (e) {
      failed.push(`${file.name}：${e.message}`);
    }
  }
  rangeState.busy = false;
  $('rangeStart').disabled = false;
  $('rangeClearAll').disabled = false;
  $('rangeClose').disabled = false;
  if (!ok) {
    const warn = $('rangeWarn');
    warn.hidden = false;
    warn.textContent = '⚠ ' + failed.join('；');
    $('rangeStatus').textContent = '上传失败';
    return;
  }
  $('nCourseRange').value = '';
  try {
    const full = await api(`/api/task/${tid}`);
    applyNoteTask(full.task, false);
  } catch (e) { /* 忽略 */ }
  showNoteWarnings('courseware', warnings);
  $('rangeModal').hidden = true;
  rangeState.files = [];
  if (failed.length) {
    toast(`已上传 ${ok} 个，失败 ${failed.length} 个：${failed[0]}`, 6000);
  } else {
    toast(`已上传 ${ok} 个课件`);
  }
}

function noteReadFolder(role, inputId) {
  return queueNote(() => performFolder(role, inputId));
}
async function performFolder(role, inputId) {
  const path = $(inputId).value.trim();
  if (!path) {
    toast('请先填写文件夹路径');
    $(inputId).focus();
    return;
  }
  const tid = await noteEnsureTask();
  if (!tid) return;
  toast('正在读取文件夹…', 12000);
  try {
    const range = role === 'courseware' ? $('nCourseRange').value.trim() : '';
    const data = await api(
      `/api/task/${tid}/materials/paths?role=${encodeURIComponent(role)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paths: [path], range }),
      },
    );
    applyNoteTask(data.task, false);
    showNoteWarnings(role, data.warnings);
    toast(`已从文件夹加入 ${data.added.length} 个文件`);
    $(inputId).value = '';
  } catch (e) {
    toast(`读取文件夹失败：${e.message}`);
  }
}

function noteRemoveMat(path) {
  return queueNote(() => performRemove(path));
}
async function performRemove(path) {
  if (!noteState.taskId) return;
  try {
    const data = await api(`/api/task/${noteState.taskId}/materials/remove`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    applyNoteTask(data.task, false);
  } catch (e) { toast(e.message); }
}

async function noteRun() {
  if (noteState.running) return;
  if (state.running) return toast('实验报告正在生成中，等它结束再开始写笔记');
  if (rstate.running) return toast('自动复现进行中，等复现结束再开始写笔记');
  const courseware = noteState.materials.filter((m) => noteRoleOf(m) === 'courseware');
  if (!courseware.length) {
    toast('请先上传课件（PPTX / PDF / DOCX）');
    return;
  }
  const info = readNoteInfo();
  if (!info.course) {
    toast('请先填写课程名称');
    $('nCourse').focus();
    return;
  }
  if (noteModels.loading) return toast('模型列表正在加载，请稍后重试');
  const permission = $('nPermission').value;
  if (permission === 'danger-full-access' &&
      !confirm('完全访问会关闭所选驱动的命令沙箱和审批，模型可以执行任意本机命令。\n\n确定要使用完全访问吗？')) {
    return;
  }
  const chapters = collectNoteChaptersForRun();
  const tid = await noteEnsureTask();
  if (!tid) return;

  $('nLogbox').hidden = false;
  $('nLog').textContent = '';
  $('nResult').hidden = true;
  $('nPauseBox').hidden = true;
  resetNoteProgress();
  setNoteProgress({
    pct: 2,
    stage: '启动 ' + noteModels.driverLabel(),
    state: 'running',
    elapsed: 0,
    complete: false,
    steps: [
      { key: 'start', label: '启动 ' + noteModels.driverLabel(), state: 'active' },
      { key: 'outline', label: '抽取课件 · 建立大纲', state: 'pending' },
      { key: 'analysis', label: '分析考点 · 统计考频', state: 'pending' },
      { key: 'chapters', label: '逐章撰写笔记', state: 'pending' },
      { key: 'appendix', label: '附录 · 公式口诀', state: 'pending' },
      { key: 'finish', label: '笔记完成', state: 'pending' },
    ],
  });
  noteState.logSeq = 0;
  setState('running', '写笔记中…');
  $('nLogState').textContent = '启动中…';
  $('nDriver').disabled = true;
  noteModels.lockModelControls(true);
  $('nRun').disabled = true;
  $('nCancel').hidden = false;
  $('nPause').hidden = $('nDriver').value !== 'dsh';
  $('nPause').disabled = false;
  $('nRunHint').textContent = noteModels.driverLabel() + ' 正在抽取课件、分析考频、逐章写笔记，可能要十几到几十分钟';

  try {
    await api(`/api/task/${tid}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        info,
        permission_mode: permission,
        export_pdf: $('nPdf').checked,
        review_pdf: $('nReview').checked,
        content_review: $('nContent').checked,
        token_budget: noteState.tokenBudget || 0,
        ...qualityOptions('n'),
        driver: $('nDriver').value,
        ...noteModels.modelSelection(),
        api_key: $('nDriver').value === 'dsh' ? $('nApiKey').value.trim() : '',
        extra: $('nExtra').value.trim(),
        chapters,
      }),
    });
    noteState.running = true;
    noteState.hasSettings = true;
    pollNoteLog();
  } catch (e) {
    toast(e.message);
    resetNoteRunUI('failed', '启动失败');
  }
}

async function notePause() {
  if (!noteState.taskId || !noteState.running) return;
  if (!confirm('暂停后可以补充课件或试卷，再继续。\n\n当前正在执行的步骤可能会被中断，确定暂停吗？')) return;
  try {
    await api(`/api/task/${noteState.taskId}/pause`, { method: 'POST' });
    toast('正在暂停，等待当前步骤收尾…', 5000);
    $('nPause').disabled = true;
  } catch (e) {
    toast(`暂停失败：${e.message}`);
    $('nPause').disabled = false;
  }
}

async function noteResume() {
  if (!noteState.taskId) return;
  if (noteModels.loading) return toast('模型列表正在加载，请稍后重试');
  const permission = $('nPermission').value;
  if (permission === 'danger-full-access' &&
      !confirm('完全访问会关闭 DSH 的命令沙箱和审批，模型可以执行任意本机命令。\n\n继续使用完全访问吗？')) {
    return;
  }
  $('nPauseBox').hidden = true;
  $('nResult').hidden = true;
  $('nDriver').disabled = true;
  noteModels.lockModelControls(true);
  $('nRun').disabled = true;
  $('nCancel').hidden = false;
  $('nPause').hidden = $('nDriver').value !== 'dsh';
  $('nPause').disabled = false;
  $('nLogState').textContent = '继续中…';
  setState('running', '继续中…');
  noteState.running = true;
  noteState.logSeq = 0;
  appendNoteLog([[0, 'app', '===== 继续上一次 DSH 会话 =====']]);
  setNoteProgress({
    pct: 2,
    stage: '继续 DSH 会话',
    state: 'running',
    elapsed: 0,
    complete: false,
    steps: [
      { key: 'start', label: '继续 DSH 会话', state: 'active' },
      { key: 'outline', label: '抽取课件 · 建立大纲', state: 'pending' },
      { key: 'analysis', label: '分析考点 · 统计考频', state: 'pending' },
      { key: 'chapters', label: '逐章撰写笔记', state: 'pending' },
      { key: 'appendix', label: '附录 · 公式口诀', state: 'pending' },
      { key: 'finish', label: '笔记完成', state: 'pending' },
    ],
  });
  try {
    await api(`/api/task/${noteState.taskId}/resume`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        info: readNoteInfo(),
        permission_mode: permission,
        export_pdf: $('nPdf').checked,
        review_pdf: $('nReview').checked,
        content_review: $('nContent').checked,
        token_budget: noteState.tokenBudget || 0,
        ...qualityOptions('n'),
        driver: $('nDriver').value,
        ...noteModels.modelSelection(),
        api_key: $('nDriver').value === 'dsh' ? $('nApiKey').value.trim() : '',
        extra: $('nExtra').value.trim(),
        chapters: collectNoteChaptersForRun(),
      }),
    });
    noteState.hasSettings = true;
    pollNoteLog();
  } catch (e) {
    noteState.running = false;
    toast(`继续失败：${e.message}`);
    resetNoteRunUI('paused', '已暂停');
    showNotePaused($('nPauseReason').textContent);
  }
}

async function noteEndPaused() {
  if (!noteState.taskId) return;
  if (!confirm('结束本次任务？已经生成的笔记会保留，但之后不能再从当前会话继续。')) return;
  try {
    await api(`/api/task/${noteState.taskId}/cancel`, { method: 'POST' });
    $('nPauseBox').hidden = true;
    resetNoteRunUI('idle', '已结束');
    toast('已结束本次任务');
  } catch (e) {
    toast(`结束失败：${e.message}`);
  }
}

function appendNoteLog(lines) {
  const box = $('nLog');
  const frag = document.createDocumentFragment();
  for (const [, stream, text] of lines) {
    const span = document.createElement('span');
    span.className = `s-${stream}`;
    span.textContent = text + '\n';
    frag.appendChild(span);
  }
  box.appendChild(frag);
  box.scrollTop = box.scrollHeight;
}

function pollNoteLog() {
  monitor(noteState, 'nLogState', 'log', async data => {
    if (data.lines.length) {
      appendNoteLog(data.lines);
      noteState.logSeq = data.total;
    }
    noteState.review = data.progress?.review || {};
    noteState.files = data.files || [];
    if (data.progress) setNoteProgress(data.progress);
    setNoteUsage(data.usage);
    if (data.state !== 'running') {
      noteState.running = false;
      if (data.state === 'done') {
        resetNoteRunUI('done', data.progress?.complete === false ? '部分完成' : '已完成');
        showNoteResult(data.files || [], !data.progress || data.progress.complete);
      } else if (data.state === 'paused') {
        resetNoteRunUI('paused', '已暂停');
        showNotePaused(data.pause_reason || '');
      } else if (data.state === 'canceled') {
        resetNoteRunUI('idle', '已中止');
        if ((data.files || []).length) showNoteResult(data.files, false);
      } else {
        resetNoteRunUI('failed', '失败');
        if ((data.files || []).length) showNoteResult(data.files, false);
        $('nLogState').textContent = '失败，看日志最后几行';
      }
    }
  });
}

function fmtNoteEta(p) {
  if (p.state !== 'running' || p.complete || p.reviewing) return '';
  const left = Math.max(0, 1800 - (p.elapsed || 0));
  if (left > 120) return `预计还要约 ${Math.ceil(left / 60)} 分钟`;
  return '快好了';
}

function renderNoteSteps(steps) {
  const ol = $('nSteps');
  ol.innerHTML = '';
  if (!Array.isArray(steps) || !steps.length) return;
  for (const s of steps) {
    const li = document.createElement('li');
    li.className = `pstep ${s.state || 'pending'}`;
    li.title = s.label || '';
    const dot = document.createElement('i');
    const label = document.createElement('span');
    label.textContent = s.label || '';
    li.append(dot, label);
    ol.appendChild(li);
  }
}

function setNoteUsage(usage) {
  showUsage($('nTokenLine'), usage);
}

function setNoteProgress(p) {
  if (!p) return;
  if (p.reviewing) {
    $('nPause').hidden = true;
    $('nRunHint').textContent = p.stage;
  }
  const box = $('nProgress');
  const pct = Math.max(0, Math.min(100, Math.round(p.pct || 0)));
  const complete = !!p.complete || (pct >= 100 && p.state === 'done');
  const bad = p.state === 'failed' || p.state === 'canceled';
  const paused = p.state === 'paused';
  box.hidden = false;
  box.classList.toggle('full', complete);
  box.classList.toggle('bad', bad);
  box.classList.toggle('paused', paused);
  box.setAttribute('aria-valuenow', String(pct));
  $('nFill').style.width = pct + '%';
  $('nPct').textContent = pct + '%';
  $('nStage').textContent = complete ? '✅ 复习笔记已完成' : (p.stage || '');

  const meta = [];
  if (p.elapsed) meta.push(`已用时 ${formatDuration(p.elapsed)}`);
  if (p.chapters) meta.push(`已完成 ${p.chapters} 章`);
  const eta = fmtNoteEta({ ...p, complete });
  if (eta) meta.push(eta);
  if (complete) meta.push('笔记文件已生成');
  $('nMeta').textContent = meta.join(' · ');

  updateTopProgress(pct, complete, bad, paused);
  renderNoteSteps(p.steps || []);
}

function resetNoteProgress() {
  const box = $('nProgress');
  box.hidden = true;
  box.classList.remove('full', 'bad', 'paused');
  box.setAttribute('aria-valuenow', '0');
  $('nFill').style.width = '0%';
  $('nPct').textContent = '0%';
  $('nStage').textContent = '准备中…';
  $('nMeta').textContent = '';
  $('nSteps').innerHTML = '';
  if (state.mode === 'notes') {
    const top = $('topProgress');
    top.hidden = true;
    top.classList.remove('full', 'bad', 'paused');
    $('topFill').style.width = '0%';
  }
  setNoteUsage(null);
}

function resetNoteRunUI(pill, text) {
  $('nDriver').disabled = pill === 'paused';
  noteModels.lockModelControls(noteModels.loading);
  setState(pill, text);
  $('nRun').disabled = pill === 'paused' || !noteState.skillOk ||
    !noteState.materials.some((m) => noteRoleOf(m) === 'courseware');
  $('nCancel').hidden = true;
  $('nPause').hidden = true;
  $('nPause').disabled = false;
  $('nPauseBox').hidden = pill !== 'paused';
  $('nLogState').textContent = text;
  if (pill === 'done') {
    $('nRunHint').textContent = '复习笔记已生成，见下方结果';
  } else if (pill === 'paused') {
    $('nRunHint').textContent = '已暂停；补充课件或试卷后点「继续写笔记」';
  } else {
    renderNoteMats();
  }
}

function showNotePaused(reason) {
  $('nPauseReason').textContent = reason || '等待你完成操作或补充材料。';
  $('nPauseBox').hidden = false;
}

function noteFileRel(f) {
  if (f && f.path) return f.path;
  return `输出/复习笔记/${(f && f.name) || ''}`;
}

function showNoteResult(files, complete = true) {
  showReview($('nReviewResult'), noteState.review);
  const box = $('nResult');
  noteState.resultComplete = complete;
  const actions = $('nResultActions');
  actions.innerHTML = '';
  const all = Array.isArray(files) ? files : [];
  const md = all.filter((f) => /\.md$/i.test(f.name || ''));
  const readme = md.find((f) => (f.name || '').toLowerCase() === 'readme.md');
  const analysis = md.find((f) => (f.name || '').startsWith('00-'));
  const docx = all.find((f) => /\.docx$/i.test(f.name || ''));
  const pdf = all.find((f) => /\.pdf$/i.test(f.name || ''));
  if (noteState.review?.pdf_requested && !noteState.review.pdf) {
    $('nResultTitle').textContent = '⚠ 整合 PDF 未完成，已保留可用笔记';
    $('nResultTitle').style.color = 'var(--amber)';
  } else if (!complete) {
    $('nResultTitle').textContent = noteState.review?.status === 'canceled'
      ? '已中止复核，保留已生成的笔记'
      : `⚠ 运行结束，但笔记不完整：找到 ${md.length} 个 Markdown 文件`;
    $('nResultTitle').style.color = 'var(--amber)';
  } else {
    $('nResultTitle').textContent = md.length
      ? `✅ 复习笔记已完成：${md.length} 个 Markdown 文件`
      : '⚠ 运行结束，但没在输出目录找到笔记文件';
    $('nResultTitle').style.color = md.length ? '' : 'var(--amber)';
  }

  const mk = (label, cls, fn) => {
    const b = document.createElement('button');
    b.className = `btn ${cls}`;
    b.textContent = label;
    b.onclick = fn;
    actions.appendChild(b);
  };
  if (readme) mk('📖 打开 README', 'primary', () => openNoteFile(readme));
  if (analysis) mk('📊 考试分析', 'ghost', () => openNoteFile(analysis));
  if (md.length) {
    if (docx) mk('📘 打开整合 Word', 'ghost', () => openNoteFile(docx));
    else mk('📘 导出整合 Word', 'ghost', () => exportNote('docx'));
    if (pdf) mk('📕 打开整合 PDF', 'ghost', () => openNoteFile(pdf));
    else mk('📕 导出整合 PDF', 'ghost', () => exportNote('pdf'));
    if (docx && $('nContent').checked) mk('重新核对笔记内容', 'ghost', () => exportNote($('nPdf').checked ? 'pdf' : 'docx'));
    if (pdf) mk('重新导出并逐页复核', 'ghost', () => exportNote('pdf', true));
  }
  mk('📂 笔记目录', 'ghost', () => openNoteTarget('notes'));
  mk('🗂 输出目录', 'ghost', () => openNoteTarget('out'));

  if (md.length) {
    const list = document.createElement('div');
    list.className = 'note-result-files';
    md.slice(0, 14).forEach((f) => {
      const row = document.createElement('div');
      row.className = 'note-file';
      const nm = document.createElement('span');
      nm.className = 'nf-name';
      nm.textContent = f.rel || f.name;
      const sz = document.createElement('span');
      sz.className = 'nf-size';
      sz.textContent = f.size || '';
      row.append(nm, sz);
      row.onclick = () => openNoteFile(f);
      list.appendChild(row);
    });
    if (md.length > 14) {
      const more = document.createElement('div');
      more.className = 'muted small';
      more.textContent = `……还有 ${md.length - 14} 个文件，见「笔记目录」`;
      list.appendChild(more);
    }
    actions.appendChild(list);
  }
  box.hidden = false;
}

async function openNoteFile(f) {
  if (!noteState.taskId) return;
  try {
    await api(`/api/task/${noteState.taskId}/open`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target: 'file', path: noteFileRel(f) }),
    });
  } catch (e) { toast(e.message); }
}

async function openNoteTarget(target) {
  if (!noteState.taskId) return toast('还没有笔记任务');
  try {
    await api(`/api/task/${noteState.taskId}/open`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target }),
    });
  } catch (e) { toast(e.message); }
}

async function exportNote(format, recheck = false) {
  if (!noteState.taskId || busyUI()) return;
  if (noteModels.loading) return toast('模型列表正在加载，请稍后重试');
  const driver = $('nDriver').value;
  const content = $('nContent').checked;
  const review = format === 'pdf' && (recheck || ($('nPdf').checked && $('nReview').checked));
  noteState.running = true;
  $('nRun').disabled = true;
  $('nDriver').disabled = true;
  noteModels.lockModelControls(true);
  try {
    await api('/api/task/' + noteState.taskId + '/note/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        token_budget: noteState.tokenBudget || 0,
        ...qualityOptions('n'),
        format, driver, background: true, review_pdf: review, content_review: content,
        ...noteModels.modelSelection(),
        api_key: (content || review) && driver === 'dsh' ? $('nApiKey').value.trim() : '',
      }),
    });
    $('nResult').hidden = true;
    $('nCancel').hidden = false;
    $('nPause').hidden = true;
    $('nLogbox').hidden = false;
    $('nLogState').textContent = '正在导出';
    $('nRunHint').textContent = '正在整合笔记…';
    setState('running', '正在导出');
    resetNoteProgress();
    pollNoteLog();
  } catch (error) {
    noteState.running = false;
    resetNoteRunUI('failed', '导出失败');
    toast(error.message, 6000);
  }
}

async function restoreNoteRun(task) {
  $('nLog').textContent = '';
  $('nLogbox').hidden = true;
  $('nResult').hidden = true;
  $('nPauseBox').hidden = true;
  $('nLogState').textContent = '';
  let data = null;
  try {
    data = await api(`/api/task/${task.id}/log?from=0`);
  } catch (e) { return; }
  if (noteState.taskId !== task.id) return;
  noteState.review = data.progress?.review || {};
  noteState.logSeq = data.total || 0;
  if (data.usage) setNoteUsage(data.usage);
  if (data.progress && (data.state === 'running' || data.progress.pct > 0)) {
    setNoteProgress(data.progress);
  }
  const lines = data.lines || [];
  if (lines.length) {
    $('nLogbox').hidden = false;
    $('nLog').textContent = '';
    appendNoteLog(lines.slice(-800));
  }
  if (data.state === 'running' && !noteState.running) {
    noteState.running = true;
    $('nDriver').disabled = true;
    noteModels.lockModelControls(true);
    $('nCancel').hidden = false;
    $('nPause').hidden = data.progress?.reviewing || $('nDriver').value !== 'dsh';
    $('nRun').disabled = true;
    $('nLogbox').hidden = false;
    pollNoteLog();
  } else if (data.state === 'paused') {
    resetNoteRunUI('paused', '已暂停');
    showNotePaused(data.pause_reason || '');
  } else if (data.state === 'done' ||
             (data.state === 'idle' && (data.progress?.complete || data.files?.length || task.files?.length))) {
    resetNoteRunUI('done', data.progress?.complete === false ? '部分完成' : '已完成');
    showNoteResult(data.files || task.files || [],
                   !data.progress || !!data.progress.complete);
  } else if (data.state === 'failed' || data.state === 'canceled') {
    resetNoteRunUI(data.state === 'failed' ? 'failed' : 'idle',
                   data.state === 'failed' ? '失败' : '已中止');
    if ((data.files || []).length) showNoteResult(data.files, false);
  } else {
    resetNoteRunUI('idle', '未开始');
  }
}

function blankNoteTask() {
  $('nApiKey').value = $('nCourseFolder').value = $('nPaperFolder').value = '';
  $('nPermission').value = 'workspace-write';
  $('nPauseBox').hidden = $('nCourseWarn').hidden = $('nPaperWarn').hidden = true;
  noteState.review = {};
  noteState.hasSettings = false;
  noteState.tokenBudget = 0;
  applyDefaults('n');
  $('nDriver').value = state.defaultDriver;
  noteModels.updateDriverUI();
  noteModels.loadModels();
  noteState.taskId = null;
  noteState.materials = [];
  noteState.files = [];
  noteState.running = false;
  noteState.chapterCandidates = [];
  noteState.savedChapters = null;
  noteState.chaptersTouched = false;
  noteState.chaptersExplicit = false;
  noteState.chapterSeq++;
  clearInterval(noteState.timer);
  noteState.logSeq = 0;
  $('nChapterCustom').value = '';
  $('nCourseRange').value = '';
  $('nCourse').value = '';
  $('nExamType').value = '期末';
  $('nExamDate').value = '';
  $('nOpenBook').value = '闭卷';
  $('nQuestionTypes').value = '';
  $('nExtra').value = '';
  renderNoteMats();
  renderNoteChapters([], null);
  $('nLogbox').hidden = true;
  $('nLog').textContent = '';
  $('nResult').hidden = true;
  $('nPauseBox').hidden = true;
  resetNoteProgress();
  resetNoteRunUI('idle', '未开始');
}

/* ---------------- 自动复现 ---------------- */
const rstate = {
  running: false, timer: null, logSeq: 0,
  stepsDirty: false, env: null, testUrl: null,
};

const EXT_RUNNER = {
  '.m': 'matlab', '.mlx': 'matlab', '.mlapp': 'matlab',
  '.vi': 'labview', '.lvproj': 'labview', '.lvlb': 'labview', '.ctl': 'labview',
  '.dwg': 'cad', '.dxf': 'cad', '.step': 'cad', '.stp': 'cad', '.iges': 'cad',
  '.igs': 'cad', '.stl': 'cad', '.sldprt': 'cad', '.sldasm': 'cad', '.slddrw': 'cad',
};

const REPLAY_DEFAULTS = {
  matlab: '# MATLAB 批处理：运行目标 .m，自动把所有图窗导出为截图\nmatlab_batch',
  labview: 'launch\nwait 15\nactivate\nshot 打开VI\nkey ^r\nwait 6\nshot 运行前面板\nwait 5\nshot 运行结果\nkill',
  cad: 'launch\nwait 25\nshot 打开图纸\nwait 10\nshot 图纸视图\nkill',
  serial: 'serial_open\nwait 2\nserial_read 10',
  generic: 'launch\nwait 8\nshot 启动界面\nwait 5\nshot 运行结果\nkill',
};

function runnerSel() { return $('rRunner').value; }

function guessRunner() {
  if (runnerSel() !== 'auto') return runnerSel();
  const rel = $('rFile').value;
  const mat = state.materials.find((m) => m.path === rel);
  const name = ((mat && mat.name) || '').toLowerCase();
  const dot = name.lastIndexOf('.');
  const ext = dot >= 0 ? name.slice(dot) : '';
  return EXT_RUNNER[ext] || 'generic';
}

function fillDefaultSteps(force = false) {
  if (!force && rstate.stepsDirty) return;
  const r = runnerSel() === 'auto' ? guessRunner() : runnerSel();
  $('rSteps').value = REPLAY_DEFAULTS[r] || '';
  rstate.stepsDirty = false;
}

function renderReplayFiles() {
  const sel = $('rFile');
  const prev = sel.value;
  sel.innerHTML = '<option value="">（无）</option>';
  for (const c of state.materials) sel.add(new Option(c.name + '（' + c.kind + '）', c.path));
  if ([...sel.options].some(o => o.value === prev)) sel.value = prev;
}

async function loadReplayEnv(force = false) {
  if (!state.taskId || !$('card2b').open) return;
  renderReplayFiles();
  if (!force && rstate.env) return;
  try {
    const d = await api('/api/task/' + state.taskId + '/replay/env');
    rstate.env = d;
    const ps = $('rPort');
    const prevPort = ps.value;
    ps.innerHTML = '<option value="">（不使用）</option>';
    for (const p of (d.env && d.env.serial_ports) || []) {
      const o = document.createElement('option');
      o.value = p;
      o.textContent = p;
      ps.appendChild(o);
    }
    if ([...ps.options].some((o) => o.value === prevPort)) ps.value = prevPort;
    const tools = (d.env && d.env.tools) || {};
    if (!$('rExe').value.trim()) {
      const r = runnerSel() === 'auto' ? guessRunner() : runnerSel();
      const hit = { matlab: tools.matlab, labview: tools.labview, cad: tools.cad }[r];
      if (hit) $('rExe').placeholder = `自动探测到：${hit}`;
    }
  } catch (e) { /* 环境探测失败不阻塞其它功能 */ }
}

function setReplayProgress(p) {
  const box = $('rProgress');
  if (!p) { box.hidden = true; return; }
  const pct = Math.max(0, Math.min(100, Math.round(p.pct || 0)));
  const bad = p.state === 'failed' || p.state === 'canceled';
  const done = p.state === 'done';
  box.hidden = false;
  box.classList.toggle('full', done);
  box.classList.toggle('bad', bad);
  box.setAttribute('aria-valuenow', String(pct));
  $('rFill').style.width = pct + '%';
  $('rPct').textContent = pct + '%';
  $('rStage').textContent = done ? '✅ 复现完成' : (p.stage || '');
  $('rMeta').textContent = p.summary || '';
}

function appendReplayLog(lines) {
  const box = $('rLog');
  const frag = document.createDocumentFragment();
  for (const [, stream, text] of lines) {
    const span = document.createElement('span');
    span.className = `s-${stream}`;
    span.textContent = text + '\n';
    frag.appendChild(span);
  }
  box.appendChild(frag);
  box.scrollTop = box.scrollHeight;
}

function artUrl(a) {
  return `/api/file/${state.taskId}/${a.path.split('/').map(encodeURIComponent).join('/')}`;
}

function renderReplayArtifacts(arts) {
  const wrap = $('rArt');
  wrap.innerHTML = '';
  if (!arts || !arts.length) { wrap.hidden = true; return; }
  wrap.hidden = false;
  for (const a of arts) {
    const isImg = /\.(png|jpe?g|gif|webp)$/i.test(a.name);
    const item = document.createElement('div');
    item.className = isImg ? 'shot' : 'filechip';
    if (isImg) {
      const img = document.createElement('img');
      img.src = artUrl(a);
      img.title = a.name;
      img.onclick = () => window.open(img.src, '_blank');
      const cap = document.createElement('div');
      cap.className = 'cap';
      cap.textContent = a.name;
      item.append(img, cap);
    } else {
      item.textContent = `${a.kind === '复现截图' ? '🖼' : '📃'} ${a.name}`;
      item.title = '点击查看';
      item.onclick = () => window.open(artUrl(a), '_blank');
    }
    wrap.appendChild(item);
  }
}

function setReplayRunning(on) {
  rstate.running = on;
  $('btnReplay').disabled = on;
  $('btnReplayStop').hidden = !on;
  $('rLogState').textContent = on ? '运行中…' : $('rLogState').textContent;
  if (on) setState('running', '复现中…');
}

function resetReplayUI() {
  clearInterval(rstate.timer);
  rstate.running = false;
  rstate.logSeq = 0;
  $('btnReplay').disabled = false;
  $('btnReplayStop').hidden = true;
  $('rLogbox').hidden = true;
  $('rLog').textContent = '';
  $('rLogState').textContent = '';
  $('rProgress').hidden = true;
  $('rArt').hidden = true;
  $('rArt').innerHTML = '';
  $('rTestWrap').hidden = true;
  if (rstate.testUrl) { URL.revokeObjectURL(rstate.testUrl); rstate.testUrl = null; }
  setState('idle', '未开始');
}

function replayRestore(replay) {
  if (!replay) return;
  renderReplayArtifacts(replay.artifacts || []);
  if (replay.state && replay.state !== 'idle') setReplayProgress(replay);
  if (replay.state === 'running' && !rstate.running) {
    $('fAdvanced').open = $('card2b').open = true;
    $('rLogbox').hidden = false;
    setReplayRunning(true);
    pollReplay();
  } else if (replay.state && replay.state !== 'idle') {
    $('rLogState').textContent = {
      done: '已完成', failed: '失败', canceled: '已停止',
    }[replay.state] || '';
    if (replay.summary) {
      $('rLogbox').hidden = false;
      $('rLogState').textContent += ` · ${replay.summary}`;
    }
  }
}

async function startReplay() {
  if (importing) return toast('材料正在导入，请稍候');
  if (document.activeElement?.matches('.mat-image-hint')) document.activeElement.blur();
  if (!await materialSave) return toast('材料顺序保存失败，请重新调整后再开始');
  if (rstate.running) return toast('复现已经在进行中了');
  if (state.running) return toast('报告正在生成中，不能同时复现');
  if (noteState.running) return toast('复习笔记正在生成中，不能同时复现');
  if (!await ensureReportTask()) return;
  const plan = {
    runner: runnerSel(),
    file: $('rFile').value,
    exe: $('rExe').value.trim(),
    args: $('rArgs').value.trim(),
    window: $('rWindow').value.trim(),
    shots: parseInt($('rShots').value, 10) || 2,
    interval: parseFloat($('rInterval').value) || 5,
    steps: $('rSteps').value,
    keep_open: false,
    serial: { port: $('rPort').value, baud: parseInt($('rBaud').value, 10) || 9600 },
  };
  if (plan.runner === 'serial' && !plan.serial.port) return toast('串口复现需要先选择 COM 口');
  if (plan.runner === 'matlab' && !plan.file && !plan.exe) return toast('MATLAB 批处理需要先选择一个 .m/.mlx 文件');
  try {
    const d = await api(`/api/task/${state.taskId}/replay/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(plan),
    });
    $('rLogbox').hidden = false;
    $('rLog').textContent = '';
    rstate.logSeq = 0;
    setReplayRunning(true);
    toast(`开始复现（${d.steps} 步）· 期间别动鼠标键盘`);
    pollReplay();
  } catch (e) { toast(e.message); }
}

function pollReplay() {
  monitor(rstate, 'rLogState', 'replay/state', async d => {
    if (d.lines && d.lines.length) {
      appendReplayLog(d.lines);
      rstate.logSeq = d.total;
    }
    setReplayProgress(d);
    renderReplayArtifacts(d.artifacts || []);
    if (d.state !== 'running') {
      rstate.running = false;
      $('btnReplay').disabled = false;
      $('btnReplayStop').hidden = true;
      $('rLogState').textContent =
        d.state === 'done' ? '已完成' : d.state === 'canceled' ? '已停止' : '失败';
      setState('idle', d.state === 'done' ? '已完成' : '未开始');
      if (d.state === 'done') toast(`✅ 复现完成：${d.summary || ''}`, 4200);
      else if (d.state === 'canceled') toast('复现已停止');
      else toast(`复现未完成：${d.summary || '看日志最后几行'}`, 5200);
      const full = await api(`/api/task/${state.taskId}`);
      refreshMaterials(full.task);
    }
  });
}

async function stopReplay() {
  if (!confirm('确定要停止复现吗？已抓到的截图会保留。')) return;
  try {
    await api(`/api/task/${state.taskId}/replay/stop`, { method: 'POST' });
    toast('已请求停止…');
  } catch (e) { toast(e.message); }
}

async function testShot() {
  toast('正在抓取屏幕…');
  try {
    const r = await fetch('/api/replay/testshot');
    if (!r.ok) {
      let msg = `HTTP ${r.status}`;
      try { msg = (await r.json()).error || msg; } catch (_) { /* keep */ }
      throw new Error(msg);
    }
    const blob = await r.blob();
    if (rstate.testUrl) URL.revokeObjectURL(rstate.testUrl);
    rstate.testUrl = URL.createObjectURL(blob);
    $('rTestImg').src = rstate.testUrl;
    $('rTestWrap').hidden = false;
    toast('已抓屏：在图上量好坐标，填进步骤里的 click X Y');
  } catch (e) { toast(`抓屏失败：${e.message}`); }
}

/* ---------------- 设置面板 ---------------- */
function applyDefaults(prefix) {
  const driver = state.defaultDriver;
  const saved = storedPreference('reportwriter.defaults.' + driver) || {};
  const settings = saved[prefix] || {};
  closeAdvanced(prefix);
  setQuality(prefix, settings);
  $(prefix+'Pdf').checked = settings.export_pdf !== false;
  $(prefix+'Review').checked = settings.review_pdf !== false && $(prefix+'Pdf').checked;
  $(prefix+'Content').checked = settings.content_review !== false;
  if (prefix === 'f') $('fPhotos').checked = !!settings.image_review;
}

function defaultOptionFields(prefix, settings) {
  const box = document.createElement('div');
  const title = document.createElement('h4');
  title.textContent = prefix === 'f' ? '实验报告' : '复习笔记';
  box.appendChild(title);
  for (const [key, caption] of [['Strategy', '生成策略'], ['Detail', '篇幅']]) {
    const field = document.createElement('label');
    field.className = 'field';
    const label = document.createElement('span');
    label.textContent = caption;
    const select = $(prefix+key).cloneNode(true);
    select.id = 'default'+prefix+key;
    select.value = settings[key.toLowerCase()] || select.options[0].value;
    field.append(label, select);
    box.appendChild(field);
  }
  const checks = [
    ['Pdf', prefix === 'f' ? '导出 PDF' : '导出整合 Word 和 PDF', settings.export_pdf !== false],
    ['Content', '独立内容复核', settings.content_review !== false],
    ['Review', '逐页检查 PDF', settings.review_pdf !== false],
  ];
  if (prefix === 'f') checks.push(['Photos', '独立核对实验原图', !!settings.image_review]);
  for (const [key, caption, enabled] of checks) {
    const label = document.createElement('label');
    label.className = 'chk';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.id = 'default'+prefix+key;
    input.checked = enabled;
    label.append(input, document.createTextNode(caption));
    box.appendChild(label);
  }
  const pdf = box.querySelector('#default'+prefix+'Pdf');
  const review = box.querySelector('#default'+prefix+'Review');
  pdf.onchange = () => { review.disabled = !pdf.checked; };
  pdf.onchange();
  return box;
}

function defaultModelFields(prefix, models, selected) {
  const box = document.createElement('div');
  box.className = 'preference-model';
  const title = document.createElement('h4');
  title.textContent = prefix === 'f' ? '报告' : '笔记';
  const grid = document.createElement('div');
  grid.className = 'config-grid';
  box.append(title, grid);
  for (const [key, caption] of [['model', '写作模型'], ['review_model', '复核模型']]) {
    const effortKey = key === 'model' ? 'effort' : 'review_effort';
    const modelSelect = document.createElement('select');
    const effort = document.createElement('select');
    const field = (name, label, control) => {
      const wrap = document.createElement('label');
      wrap.className = 'field';
      const span = document.createElement('span');
      span.textContent = label;
      control.id = 'default'+prefix+name;
      wrap.append(span, control);
      grid.appendChild(wrap);
    };
    const fallback = key === 'model' ? '沿用执行器默认设置' : '沿用写作模型与思考强度';
    fillModels(models, modelSelect, selected[key], '', fallback);
    // A temporarily unavailable driver must not erase saved choices on an unrelated save.
    if (selected[key] && !modelSelect.value) {
      modelSelect.add(new Option(selected[key] + '（未检测到）', selected[key], true, true));
    }
    modelSelect.onchange = () => {
      fillEfforts(models, modelSelect, effort);
      effort.disabled = !modelSelect.value;
    };
    modelSelect.onchange();
    if (selected[effortKey] && modelSelect.value) {
      if (![...effort.options].some(o => o.value === selected[effortKey])) {
        effort.add(new Option(selected[effortKey] + '（未检测到）', selected[effortKey]));
      }
      effort.value = selected[effortKey];
    }
    field(key, caption, modelSelect);
    field(effortKey, key === 'model' ? '思考强度' : '复核思考强度', effort);
  }
  return box;
}

function toggleModelDefaults() {
  const shared = $('sameDefaults').checked;
  const [reports, notes] = $('defaultModels').children;
  if (!reports || !notes) return;
  reports.querySelector('h4').hidden = shared;
  notes.hidden = shared;
}

async function loadModelDefaults() {
  const driver = $('defaultDriver').value;
  const ticket = configState.catalog = Symbol();
  const saved = storedPreference('reportwriter.defaults.' + driver) || {};
  const report = modelDefaults(driver, false);
  const notes = modelDefaults(driver, true);
  $('sameDefaults').checked = saved.shared ?? (JSON.stringify(report) === JSON.stringify(notes));
  $('defaultOptions').replaceChildren(defaultOptionFields('f', saved.f || {}), defaultOptionFields('n', saved.n || {}));
  $('configSave').disabled = true;
  $('defaultModels').textContent = '读取模型中…';
  let models = [];
  try {
    const data = await api('/api/models?driver=' + encodeURIComponent(driver), {signal: AbortSignal.timeout(12000)});
    models = data.models || [];
  } catch (error) {
    if (ticket === configState.catalog) toast('模型列表暂时不可用，已保留原设置。');
  }
  if (ticket !== configState.catalog) return;
  $('defaultModels').replaceChildren(defaultModelFields('f', models, report), defaultModelFields('n', models, notes));
  toggleModelDefaults();
  $('configSave').disabled = false;
}

function saveDefaults(driver) {
  const shared = $('sameDefaults').checked;
  const saved = {shared};
  for (const prefix of ['f', 'n']) {
    const modelPrefix = shared ? 'f' : prefix;
    const selection = {};
    for (const name of ['model', 'effort', 'review_model', 'review_effort']) {
      selection[name] = $('default'+modelPrefix+name).value;
    }
    const key = prefix === 'f' ? 'reportwriter.' : 'reportwriter.notes.';
    localStorage.setItem(key + driver, JSON.stringify(selection));
    const read = name => $('default'+prefix+name);
    const rounds = read('Strategy').value === '质量优先' ? 2 : 1;
    saved[prefix] = {
      detail: read('Detail').value, strategy: read('Strategy').value,
      export_pdf: read('Pdf').checked, review_pdf: read('Review').checked,
      content_review: read('Content').checked, image_review: prefix === 'f' && read('Photos').checked,
      content_rounds: rounds, layout_rounds: rounds,
    };
  }
  localStorage.setItem('reportwriter.defaults.' + driver, JSON.stringify(saved));
}

function initDefaultsPanel() {
  const driver = $('defaultDriver');
  const choices = configState.fields.find(f => f.key === 'default_driver').options;
  driver.replaceChildren(...choices.map(option => new Option(option.label, option.value)));
  driver.value = configState.values.default_driver || state.defaultDriver;
  driver.onchange = loadModelDefaults;
  $('sameDefaults').onchange = toggleModelDefaults;
  loadModelDefaults();
}

async function openConfigPanel() {
  try {
    const d = await api('/api/config');
    configState.fields = d.fields || [];
    configState.values = d.values || {};
    configState.effective = d.effective || {};
    configState.path = d.path || '';
    renderConfigFields();
    initDefaultsPanel();
    $('configWarn').hidden = true;
    $('configWarn').textContent = '';
    $('configPath').textContent = configState.path;
    $('configModal').hidden = false;
  } catch (e) {
    const msg = String(e.message || e);
    if (msg.includes('404')) {
      toast('当前运行的后端还是旧版本，没有设置接口。请完全退出 ReportWriter 后重新启动。', 7000);
    } else {
      toast(`读取设置失败：${msg}`);
    }
  }
}

function renderConfigFields() {
  const box = $('configFields');
  box.innerHTML = '';
  const groups = new Map();
  for (const f of configState.fields) {
    if (f.key === 'default_driver') continue;
    if (!groups.has(f.group)) groups.set(f.group, []);
    groups.get(f.group).push(f);
  }
  for (const [group, fields] of groups) {
    const sec = document.createElement('div');
    sec.className = 'config-group';
    const h = document.createElement('h3');
    h.textContent = group;
    sec.appendChild(h);
    const grid = document.createElement('div');
    grid.className = 'config-grid';
    for (const f of fields) {
      const wrap = document.createElement('label');
      wrap.className = 'field' + (f.wide ? ' wide' : '') + (f.type === 'bool' ? ' chk-field' : '');
      const lab = document.createElement('span');
      lab.textContent = f.label;
      wrap.appendChild(lab);
      let v = configState.values[f.key];
      let input;
      if (f.type === 'bool') {
        const chk = document.createElement('span');
        chk.className = 'chk';
        input = document.createElement('input');
        input.type = 'checkbox';
        input.checked = v === true || v === 1 || String(v).toLowerCase() === 'true';
        chk.append(input, document.createTextNode(' 启用'));
        wrap.appendChild(chk);
      } else if (f.type === 'select') {
        input = document.createElement('select');
        const opts = f.options || [];
        for (const o of opts) {
          const op = document.createElement('option');
          op.value = o.value;
          op.textContent = o.label;
          input.appendChild(op);
        }
        if (!opts.some((o) => o.value === v) && opts.length) v = opts[0].value;
        input.value = v;
      } else if (f.type === 'number') {
        input = document.createElement('input');
        input.type = 'number';
        if (f.min !== undefined) input.min = f.min;
        if (f.max !== undefined) input.max = f.max;
        if (f.step !== undefined) input.step = f.step;
        input.value = v;
      } else if (f.type === 'color') {
        input = document.createElement('input');
        input.type = 'color';
        input.value = /^#[0-9a-fA-F]{6}$/.test(v || '') ? v : '#C41E23';
      } else {
        input = document.createElement('input');
        input.type = 'text';
        input.value = v == null ? '' : v;
        input.spellcheck = false;
      }
      input.dataset.key = f.key;
      if (f.type !== 'bool') wrap.appendChild(input);
      if (f.hint) {
        const hint = document.createElement('div');
        hint.className = 'hint';
        hint.textContent = f.hint;
        wrap.appendChild(hint);
      }
      grid.appendChild(wrap);
    }
    sec.appendChild(grid);
    box.appendChild(sec);
  }
}

function collectConfigValues() {
  const values = {default_driver: $('defaultDriver').value};
  document.querySelectorAll('#configFields [data-key]').forEach((el) => {
    const key = el.dataset.key;
    if (el.type === 'checkbox') values[key] = el.checked;
    else if (el.type === 'number') values[key] = el.value === '' ? '' : Number(el.value);
    else values[key] = el.value;
  });
  return values;
}

function applyConfigResponse(d) {
  const changed = new Set(d.changed || []);
  const eff = d.effective || {};
  const vals = d.values || {};
  if (changed.has('note_skill_root')) {
    noteState.skillRoot = eff.note_skill_root || '';
    noteState.skillOk = !!eff.note_skill_ok;
    $('nSkillPath').textContent = noteState.skillOk
      ? noteState.skillRoot
      : `未找到 exam-cram-notes 的 SKILL.md（当前：${noteState.skillRoot || '未配置'}）`;
    $('nSkillPath').style.color = noteState.skillOk ? '' : 'var(--red)';
    $('nSkillTip').textContent = noteState.skillOk
      ? 'exam-cram-notes skill · 全自动五阶段'
      : '⚠ 未找到 exam-cram-notes skill';
    renderNoteMats();
  }
  if (changed.has('python') && eff.python) {
    const py = String(eff.python).split(/[\\/]/).pop();
    $('footInfo').textContent = `${reportModels.driverLabel()} · nuist-stem-lab-report · ${py}`;
    $('nFootInfo').textContent = `${noteModels.driverLabel()} · exam-cram-notes · ${py}`;
  }
  if (changed.has('dsh_permission_mode')) {
    const perm = vals.dsh_permission_mode;
    if (perm && [...$('fPermission').options].some((o) => o.value === perm)) {
      $('fPermission').value = perm;
    }
    if (perm && [...$('nPermission').options].some((o) => o.value === perm)) {
      $('nPermission').value = perm;
    }
    reportModels.updateDriverUI();
    noteModels.updateDriverUI();
  }
  if (changed.has('school_font') && vals.school_font &&
      [...$('fSchoolFont').options].some((o) => o.value === vals.school_font)) {
    $('fSchoolFont').value = vals.school_font;
  }
  if (changed.has('school_color') && /^#[0-9a-fA-F]{6}$/.test(vals.school_color || '')) {
    $('fSchoolColor').value = vals.school_color;
  }
  if (changed.has('school_text')) {
    $('fSchool').placeholder = `例：${vals.school_text || '南京信息工程大学'}`;
  }
  refreshPreview();
}

async function saveConfigPanel() {
  const values = collectConfigValues();
  $('configSave').disabled = true;
  $('preferenceGroup').inert = true;
  $('configReload').disabled = true;
  try {
    const d = await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values }),
    });
    configState.values = d.values || values;
    configState.effective = d.effective || {};
    renderConfigFields();
    applyConfigResponse(d);
    state.defaultDriver = values.default_driver;
    try {
      saveDefaults(state.defaultDriver);
    } catch {
      throw new Error('运行环境已保存，浏览器未能保存模型偏好。请检查本地存储权限。');
    }
    for (const [prefix, owner, controls] of [['f', state, reportModels], ['n', noteState, noteModels]]) {
      if (owner.running || owner.hasSettings) continue;
      $(prefix+'Driver').value = state.defaultDriver;
      applyDefaults(prefix);
      controls.updateDriverUI();
      controls.loadModels();
    }
    const warn = $('configWarn');
    if (d.warnings && d.warnings.length) {
      warn.hidden = false;
      warn.textContent = '⚠ ' + d.warnings.join('；');
    } else {
      warn.hidden = true;
      warn.textContent = '';
    }
    toast(d.restart ? '设置已保存；部分设置需重启软件生效' : '设置已保存', 3600);
  } catch (e) {
    toast(`保存失败：${e.message}`, 4200);
  } finally {
    $('configSave').disabled = false;
    $('preferenceGroup').inert = false;
    $('configReload').disabled = false;
  }
}

/* ---------------- 历史任务 ---------------- */
let historyPage = 0, historySeq = 0, historyTimer;
async function openHistory(page = 0) {
  const seq = ++historySeq;
  try {
    const query = new URLSearchParams({search: $('historyQuery').value, kind: $('historyKind').value,
      offset: String(page * 20), limit: '20'});
    const data = await api('/api/tasks?' + query);
    if (seq !== historySeq) return;
    historyPage = page;
    $('historyCount').textContent = '第 ' + (page+1) + ' / ' + Math.max(1, Math.ceil(data.total / 20)) + ' 页 · 共 ' + data.total + ' 条';
    $('historyPrev').disabled = page === 0;
    $('historyNext').disabled = (page+1) * 20 >= data.total;
    const body = $('modalBody');
    body.innerHTML = '';
    if (!data.tasks.length) body.textContent = '还没有历史任务';
    for (const t of data.tasks) {
      const row = document.createElement('div');
      row.className = 'task-item';
      row.innerHTML = `<div><div class="ti-main"></div><div class="ti-sub"></div></div>
        <div class="ti-side"><div class="muted"></div><button class="ti-del" title="删除这个任务及其文件夹">删除</button></div>`;
      const isNote = t.kind === 'notes' || t.kind === 'note';
      row.querySelector('.ti-main').textContent = isNote
        ? `📚 ${t.info.course || '未命名'} · 复习笔记`
        : `${t.info.course || '未命名'} · ${t.info.title || ''}`;
      row.querySelector('.ti-sub').textContent = isNote
        ? [t.info.exam_type, t.info.exam_date, t.info.open_book].filter(Boolean).join(' · ')
        : `${t.info.name || ''} ${t.info.cls || ''} ${t.info.sid || ''}`;
      row.querySelector('.ti-side .muted').textContent = (t.created || '').replace('T', ' ');
      row.querySelector('.ti-del').onclick = async (ev) => {
        ev.stopPropagation();
        await removeTask(t, row);
      };
      row.onclick = async () => {
        if (busyUI()) {
          toast('有任务正在运行，结束后再载入历史任务');
          return;
        }
        switching = true;
        try {
        if (!await materialSave && !confirm('材料顺序保存失败，仍要载入历史任务吗？')) return;
        rememberDraft();
        const full = await api(`/api/task/${t.id}`);
        if (full.task.kind === 'notes' || full.task.kind === 'note') {
          switchMode('notes');
          applyNoteTask(full.task, true);
          resetNoteProgress();
          await restoreNoteRun(full.task);
          $('modal').hidden = true;
          toast('已载入历史笔记任务');
          return;
        }
        switchMode('report');
        writeInfo(full.task.info);
        state.taskId = null;
        await applyTask(full.task, true);
        refreshPreview();
        $('modal').hidden = true;
        toast('已载入历史任务');
        } catch (err) { toast('载入失败：' + err.message); }
        finally { switching = false; }
      };
      body.appendChild(row);
    }
    $('modal').hidden = false;
  } catch (e) { toast(e.message); }
}

/* ---------------- 删除任务 ---------------- */
async function removeTask(t, row) {
  if (busyUI()) return toast('任务执行期间不能删除，请先结束当前操作');
  const label = (t.kind === 'notes' || t.kind === 'note')
    ? `${t.info.course || '未命名'} · 复习笔记`
    : `${t.info.course || '未命名'} · ${t.info.title || ''}`;
  if (!confirm(`删除任务「${label}」？\n连同它的整个文件夹（材料、课件、输出）一起删掉，不能恢复。`)) return;
  try {
    await api(`/api/task/${t.id}/delete`, { method: 'POST' });
    reportDrafts.delete(t.id);
    row.remove();
    if (!document.querySelector('#modalBody .task-item')) {
      $('modalBody').innerHTML = '<div class="task-empty">还没有历史任务</div>';
    }
    if (state.taskId === t.id) blankTask();
    if (noteState.taskId === t.id) blankNoteTask();
    toast('任务和它的文件夹已删除');
  } catch (e) {
    toast(`删除失败：${e.message}`);
  }
}

/* 当前任务被删掉后，把界面恢复成刚打开的样子 */
function rememberDraft() {
  if (state.taskId) reportDrafts.set(state.taskId, {paste: $('pasteText').value, extra: $('fExtra').value});
}
let newMode;
function chooseNew(mode) {
  if (busyUI()) return toast('请等待当前操作完成');
  newMode = mode;
  $('newTitle').textContent = mode === 'notes' ? '新建复习笔记' : '新建实验报告';
  $('newIdentity').hidden = mode === 'notes';
  $('newModal').hidden = false;
}
async function createBlank(reuse) {
  if (busyUI() || !await materialSave) return toast('操作还未完成，或材料顺序尚未保存');
  rememberDraft();
  const note = newMode === 'notes', models = note ? noteModels : reportModels;
  const driver = $(note ? 'nDriver' : 'fDriver').value;
  const selected = models.modelSelection();
  const key = $('fCourseKey').value;
  const course = $(note ? 'nCourse' : 'fCourse').value;
  const person = readInfo();
  switchMode(newMode);
  if (note) blankNoteTask(); else blankTask();
  if (reuse === 'identity' && !note) {
    const fields = ['name', 'cls', 'sid', 'teacher', 'school', 'school_font', 'school_color'];
    writeInfo(Object.fromEntries(fields.map(k => [k,person[k]])));
  }
  if (reuse === 'course') {
    $(note ? 'nCourse' : 'fCourse').value = course;
    if (!note) $('fCourseKey').value = key;
    $(note ? 'nDriver' : 'fDriver').value = driver;
    models.updateDriverUI();
    models.loadModels(selected);
  }
  $('newModal').hidden = true;
  if (!note) refreshPreview();
  window.scrollTo(0,0);
}
function blankTask() {
  clearInterval(state.timer);
  for (const [, id] of FIELDS) {
    const el = $(id);
    if (el.tagName === 'SELECT') el.selectedIndex = 0;
    else el.value = el.type === 'color' ? '#C41E23' : '';
  }
  for (const id of ['fApiKey','fOutName','pasteText','fExtra','folderPath','rExe','rArgs','rWindow']) $(id).value = '';
  $('fCoverHistory').value = '';
  resetRevisions();
  $('fCourseKey').value = 'auto';
  $('fPermission').value = 'workspace-write';
  state.hasSettings = false;
  state.tokenBudget = state.simBudget = 0;
  applyDefaults('f');
  $('pauseBox').hidden = $('matWarn').hidden = true;
  state.lastFiles = [];
  state.pasteAtRun = '';
  state.coverKey = null;
  fillDefaultSteps(true);
  $('fDriver').value = state.defaultDriver;
  reportModels.updateDriverUI();
  reportModels.loadModels();
  state.taskId = null;
  setMaterials({});
  state.template = null;
  state.coverTemplate = null;
  renderMats();
  renderTemplate();
  $('coverState').textContent = '';
  setReportDate();
  $('card2').classList.remove('disabled');
  resetReplayUI();
  tpl.id = null;
  tpl.name = '';
  tpl.data = null;
  $('tplName').textContent = '';
  $('tplMap').hidden = true;
  $('tplMapList').innerHTML = '';
  $('btnTplPick').hidden = true;
  const builtin = document.querySelector('input[name="tplMode"][value="builtin"]');
  if (builtin) builtin.checked = true;
  $('previewFoot').textContent = '预览按本机字体渲染，最终以生成的 DOCX 为准';
  $('logbox').hidden = true;
  $('log').textContent = '';
  $('result').hidden = true;
  resetProgress();
  state.logSeq = 0;
  setState('idle', '未开始');
  resetRunUI('idle', '未开始');
}

/* ---------------- skill 更新检查 ---------------- */
async function checkSkillUpdate(attempt = 0) {
  try {
    const data = await api('/api/skill/update');
    if (data.checking && attempt < 20) {
      setTimeout(() => checkSkillUpdate(attempt + 1), 1200);
      return;
    }
    $('skillUpdate').hidden = !data.available;
  } catch (e) { /* 网络检查失败不打扰用户 */ }
}

async function applySkillUpdate() {
  if (state.running || noteState.running) {
    toast('有任务正在运行，结束后再更新 skill');
    return;
  }
  if (!confirm('下载并更新内置 skill？\n\n更新前会自动备份当前版本；替换失败会保留旧版。')) {
    return;
  }
  const btn = $('btnSkillUpdateApply');
  btn.disabled = true;
  btn.textContent = '更新中…';
  toast('正在下载并更新 skill，可能需要几十秒…', 30000);
  try {
    const d = await api('/api/skill/update/apply', { method: 'POST' });
    $('skillUpdate').hidden = true;
    toast(d.message || 'skill 已更新，下一次写报告时生效', 8000);
  } catch (e) {
    toast(`skill 更新失败：${e.message}`, 8000);
  } finally {
    btn.disabled = false;
    btn.textContent = '立即更新';
  }
}

/* ---------------- 启动 ---------------- */
function todayStr() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

async function boot() {
  try {
    const data = await api('/api/bootstrap');
    materialPresets = data.material_presets || {};
    state.auth = data.auth || null;
    state.drivers = data.drivers || [];
    const available = state.drivers.filter(d => d.available);
    state.defaultDriver = available.find(d => d.id === data.default_driver)?.id || available[0]?.id || 'dsh';
    for (const id of ['fDriver', 'nDriver']) {
      $(id).value = state.defaultDriver;
      for (const option of $(id).options) {
        if (!available.some(d => d.id === option.value)) option.textContent += '（未检测到）';
      }
    }
    applyDefaults('n');
    applyDefaults('f');
    noteModels.loadModels();
    reportModels.loadModels();
    reportModels.refreshAuthLine();
    const perm = data.dsh_permission_mode;
    if (perm && [...$('fPermission').options].some((o) => o.value === perm)) {
      $('fPermission').value = perm;
    }
    if (perm && [...$('nPermission').options].some((o) => o.value === perm)) {
      $('nPermission').value = perm;
    }
    updatePermWarn();
    updateNotePermWarn();
    if (!state.taskId && autoDate) setReportDate();
    renderCoverHistory(data.cover_history || []);
    checkSkillUpdate();
    fillDefaultSteps(true);
    // 校名的默认值来自 config.json，可在界面上临时改
    if (data.school_text) $('fSchool').placeholder = `例：${data.school_text}`;
    if (data.school_font) {
      const ok = [...$('fSchoolFont').options].some((o) => o.value === data.school_font);
      if (ok) $('fSchoolFont').value = data.school_font;
    }
    if (data.school_color) $('fSchoolColor').value = data.school_color;
    const sel = $('fCourseKey');
    for (const c of data.courses) {
      const o = document.createElement('option');
      o.value = c.key;
      o.textContent = c.name;
      sel.appendChild(o);
    }
    reportModels.updateDriverUI();

    noteState.skillRoot = data.note_skill_root || '';
    noteState.skillOk = !!data.note_skill_ok;
    $('nSkillPath').textContent = noteState.skillOk
      ? noteState.skillRoot
      : `未找到 exam-cram-notes 的 SKILL.md。请在 config.json 把 note_skill_root 指向 skill 目录（当前：${noteState.skillRoot || '未配置'}）`;
    $('nSkillPath').style.color = noteState.skillOk ? '' : 'var(--red)';
    noteModels.updateDriverUI();
    $('nSkillTip').textContent = noteState.skillOk
      ? 'exam-cram-notes skill · 全自动五阶段'
      : '⚠ 未找到 exam-cram-notes skill';
  } catch (e) {
    toast(`后端未就绪：${e.message}`);
  }
  refreshPreview();
  renderNoteMats();
}

/* ---------------- 事件绑定 ---------------- */
setReportDate();
window.addEventListener('focus', refreshToday);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshToday(); });
$('fDate').oninput = () => { autoDate = false; };
$('fDate').onchange = () => setReportDate($('fDate').value.trim());
$('datePicker').onpointerdown = () => { $('datePicker').value = isoDay($('fDate').value) || todayStr(); };
$('datePicker').onchange = () => {
  setReportDate($('datePicker').value);
  schedulePreview();
};
renderMats();
FIELDS.forEach(([, id]) => {
  $(id).addEventListener('input', schedulePreview);
  $(id).addEventListener('change', schedulePreview);
});


$('fPermission').addEventListener('change', updatePermWarn);

$('btnCover').onclick = () => editMaterials(() => makeCover(false));
$('fCoverHistory').addEventListener('change', (e) => {
  if (e.target.value !== '') fillCoverFromHistory(e.target.value);
});
$('btnClearCoverHistory').onclick = clearCoverHistory;
$('btnSkillUpdateApply').onclick = applySkillUpdate;
$('btnSkillUpdateDismiss').onclick = () => {
  $('skillUpdate').hidden = true;
  toast('本次启动不再提示；下次启动会重新检查');
};

$('dropzone').onclick = () => $('fileInput').click();
$('fileInput').onchange = (e) => {
  uploadFiles(e.target.files);
  e.target.value = '';
};

$('btnFolder').onclick = () => editMaterials(readFolder);
document.querySelectorAll('[data-material-preset]').forEach(button => {
  button.onclick = () => applyMaterialPreset(button.dataset.materialPreset);
});
$('folderPath').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    editMaterials(readFolder);
  }
});

$('btnTemplate').onclick = () => $('templateInput').click();
$('btnTemplateReplace').onclick = () => $('templateInput').click();
$('btnTemplateRemove').onclick = () => editMaterials(removeTemplate);
$('templateInput').onchange = (e) => {
  uploadTemplate(e.target.files);
  e.target.value = '';
};

['dragenter', 'dragover'].forEach((ev) =>
  $('templateBox').addEventListener(ev, (e) => {
    e.preventDefault();
    $('templateBox').classList.add('over');
  }));
['dragleave', 'drop'].forEach((ev) =>
  $('templateBox').addEventListener(ev, (e) => {
    e.preventDefault();
    $('templateBox').classList.remove('over');
  }));
$('templateBox').addEventListener('drop', (e) => uploadTemplate(e.dataTransfer.files));

['dragenter', 'dragover'].forEach((ev) =>
  $('dropzone').addEventListener(ev, (e) => {
    e.preventDefault();
    $('dropzone').classList.add('over');
  }));
['dragleave', 'drop'].forEach((ev) =>
  $('dropzone').addEventListener(ev, (e) => {
    e.preventDefault();
    $('dropzone').classList.remove('over');
  }));
$('dropzone').addEventListener('drop', (e) => uploadFiles(e.dataTransfer.files));

function clipboardFiles(e) {
  const dt = e.clipboardData;
  if (!dt) return [];
  const files = [];
  const seen = new Set();
  const add = (f) => {
    if (!f) return;
    const key = `${f.name}|${f.size}|${f.type}`;
    if (seen.has(key)) return;
    seen.add(key);
    files.push(f);
  };
  if (dt.files) for (const f of dt.files) add(f);
  if (dt.items) {
    for (const item of dt.items) {
      if (item.kind === 'file') add(item.getAsFile());
    }
  }
  return files;
}

document.addEventListener('paste', (e) => {
  if (state.mode === 'notes') return;
  const files = clipboardFiles(e);
  if (!files.length) return;
  const text = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
  if (!text) e.preventDefault();
  uploadFiles(files);
});

document.addEventListener('dragover', (e) => e.preventDefault());
document.addEventListener('drop', (e) => {
  e.preventDefault();
  if (state.mode === 'notes') return;
  if (e.target.closest('#dropzone') || e.target.closest('#templateBox')) return;
  if (e.dataTransfer && e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files);
});

/* ---------------- 课程封面模板事件 ---------------- */
document.querySelectorAll('input[name="tplMode"]').forEach((el) => {
  el.addEventListener('change', () => {
    const custom = tplMode() === 'custom';
    $('btnTplPick').hidden = !custom;
    $('tplMap').hidden = !custom || !tpl.data;
    $('previewFoot').textContent = custom
      ? '上方预览是内置版式示意；实际封面按你导入的课程模板生成'
      : '预览按本机字体渲染，最终以生成的 DOCX 为准';
  });
});
$('btnTplPick').onclick = () => $('tplInput').click();
$('tplInput').onchange = async () => {
  const f = $('tplInput').files[0];
  if (!f) return;
  try {
    await uploadCoverTemplate(f);
    const custom = document.querySelector('input[name="tplMode"][value="custom"]');
    if (custom) custom.checked = true;
    $('btnTplPick').hidden = false;
  } catch (e) {
    toast(`模板导入失败：${e.message}`, 4200);
  }
  $('tplInput').value = '';
};

/* ---------------- 自动复现事件 ---------------- */
$('card2b').ontoggle = () => loadReplayEnv();
$('rRunner').addEventListener('change', () => { fillDefaultSteps(); loadReplayEnv(); });
$('rFile').addEventListener('change', () => { rstate.stepsDirty = false; fillDefaultSteps(); });
$('rSteps').addEventListener('input', () => { rstate.stepsDirty = true; });
$('btnReplay').onclick = () => launchOnce(startReplay);
$('btnReplayStop').onclick = stopReplay;
$('btnTestShot').onclick = testShot;
$('btnReplayEnv').onclick = () => { loadReplayEnv(true); toast('已刷新串口与软件探测结果'); };

/* ---------------- 复习笔记事件 ---------------- */
document.querySelectorAll('#topTabs .tab').forEach((btn) => {
  btn.onclick = () => switchMode(btn.dataset.mode);
});


$('nPermission').addEventListener('change', updateNotePermWarn);

function bindNoteDrop(zoneId, inputId, role) {
  $(zoneId).onclick = () => $(inputId).click();
  $(inputId).onchange = (e) => {
    noteUpload(role, e.target.files);
    e.target.value = '';
  };
  ['dragenter', 'dragover'].forEach((ev) =>
    $(zoneId).addEventListener(ev, (e) => {
      e.preventDefault();
      $(zoneId).classList.add('over');
    }));
  ['dragleave', 'drop'].forEach((ev) =>
    $(zoneId).addEventListener(ev, (e) => {
      e.preventDefault();
      $(zoneId).classList.remove('over');
    }));
  $(zoneId).addEventListener('drop', (e) => noteUpload(role, e.dataTransfer.files));
}

bindNoteDrop('nCourseDrop', 'nCourseInput', 'courseware');
bindNoteDrop('nPaperDrop', 'nPaperInput', 'paper');

$('nCourseFolderBtn').onclick = () => noteReadFolder('courseware', 'nCourseFolder');
$('nCourseFolder').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    noteReadFolder('courseware', 'nCourseFolder');
  }
});
$('nPaperFolderBtn').onclick = () => noteReadFolder('paper', 'nPaperFolder');
$('nPaperFolder').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    noteReadFolder('paper', 'nPaperFolder');
  }
});

$('nCourseRangeClear').onclick = () => {
  $('nCourseRange').value = '';
  toast('已清空抽取范围');
};
$('nChapterDetect').onclick = () => loadNoteChapters();
$('nChapterAll').onclick = () => noteChapterSelectAll(true);
$('nChapterNone').onclick = () => noteChapterSelectAll(false);
$('nChapterCustom').addEventListener('input', () => {
  noteState.chaptersTouched = true;
  noteState.chaptersExplicit = !!$('nChapterCustom').value.trim() ||
    !!document.querySelector('#nChapterList input[data-chapter]:not(:checked)');
  setNoteChapterState();
});

$('nContent').onchange = () => {
  if (!$('nResult').hidden) showNoteResult(noteState.files, noteState.resultComplete);
};
$('nPdf').onchange = () => {
  if (!$('nPdf').checked) $('nReview').checked = false;
  noteModels.updateModelHint();
};
$('nReview').onchange = () => {
  if ($('nReview').checked) $('nPdf').checked = true;
  noteModels.updateModelHint();
};
$('nRun').onclick = () => launchOnce(noteRun);
$('nPause').onclick = notePause;
$('nResume').onclick = noteResume;
$('nEndPaused').onclick = noteEndPaused;
$('nCancel').onclick = async () => {
  if (!confirm('确定要中止本次写笔记吗？')) return;
  try {
    await api(`/api/task/${noteState.taskId}/cancel`, { method: 'POST' });
    toast('已发送中止信号');
  } catch (e) { toast(e.message); }
};
$('nOpenWork').onclick = () => openNoteTarget('dir');

$('fPhotos').onchange = () => reportModels.updateModelHint();
$('fReview').onchange = () => {
  if ($('fReview').checked) $('fPdf').checked = true;
  reportModels.updateModelHint();
};
$('btnRun').onclick = () => launchOnce(runTask);
$('btnRevise').onclick = () => launchOnce(reviseReport);
$('revisionBase').onchange = revisionHint;
$('fPdf').onchange = () => {
  if (!$('fPdf').checked) $('fReview').checked = false;
  reportModels.updateModelHint();
};
$('btnPause').onclick = pauseRun;
$('btnResume').onclick = resumeTask;
$('btnEndPaused').onclick = endPaused;

$('btnCancel').onclick = async () => {
  if (!confirm('确定要中止本次写作吗？')) return;
  try {
    await api(`/api/task/${state.taskId}/cancel`, { method: 'POST' });
    toast('已发送中止信号');
  } catch (e) { toast(e.message); }
};

for (const note of [false, true]) {
  const el = $(note ? 'notesSummary' : 'reportSummary').parentElement;
  el.ontoggle = () => { if (el.open) summarizeInputs(note); };
}
let summaryDelay;
for (const el of ['fCourse', 'fTitle', 'fCourseKey', 'matList', 'pasteText', 'nCourse']) {
  $(el).addEventListener('input', () => {
    clearTimeout(summaryDelay);
    const note = el === 'nCourse';
    if ($(note ? 'notesSummary' : 'reportSummary').parentElement.open)
      summaryDelay = setTimeout(() => summarizeInputs(note), 200);
  });
}
$('btnNewReport').onclick = () => chooseNew('report');
$('btnNewNotes').onclick = () => chooseNew('notes');
$('newBlank').onclick = () => createBlank('blank');
$('newIdentity').onclick = () => createBlank('identity');
$('newCourse').onclick = () => createBlank('course');
$('newCancel').onclick = () => $('newModal').hidden = true;
$('btnHistory').onclick = () => {
  $('historyKind').value = $('historyQuery').value = '';
  openHistory();
};
$('historyQuery').oninput = () => {
  clearTimeout(historyTimer);
  historyTimer = setTimeout(() => openHistory(), 180);
};
$('historyKind').onchange = () => openHistory();
$('historyPrev').onclick = () => openHistory(historyPage - 1);
$('historyNext').onclick = () => openHistory(historyPage + 1);
$('modalClose').onclick = () => ($('modal').hidden = true);
$('modal').onclick = (e) => { if (e.target.id === 'modal') $('modal').hidden = true; };

$('btnConfig').onclick = openConfigPanel;
$('configClose').onclick = () => ($('configModal').hidden = true);
$('configReload').onclick = openConfigPanel;
$('configSave').onclick = saveConfigPanel;
$('configModal').onclick = (e) => {
  if (e.target.id === 'configModal') $('configModal').hidden = true;
};

$('rangeClose').onclick = closeRangeDialog;
$('rangeStart').onclick = () => { if (!rangeState.busy) queueNote(startRangeUpload); };
$('rangeClearAll').onclick = () => {
  document.querySelectorAll('#rangeList input:not(:disabled)')
    .forEach((el) => { el.value = ''; });
};
$('rangeModal').onclick = (e) => {
  if (e.target.id === 'rangeModal') closeRangeDialog();
};

$('btnOpenWork').onclick = () => {
  if (!state.taskId) return toast('还没有任务');
  openTarget('dir');
};

$('btnQuit').onclick = async () => {
  if (starting || switching || noteWrites) return toast('请等待任务提交或上传完成');
  const busy = state.running || rstate.running || noteState.running;
  if (busy && !confirm('还有任务在运行，确定退出吗？')) return;
  if (importing) return toast('材料正在导入，请稍候');
  if (!await materialSave && !confirm('材料顺序保存失败，确定退出吗？')) return;
  const shutdown = confirmed => api('/api/shutdown', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({confirmed}),
  });
  try {
    const result = await shutdown(!!busy);
    if (result.confirm_running) {
      if (!confirm('后台仍有任务在运行，退出会中断任务。确定退出吗？')) return;
      await shutdown(true);
    }
  }
  catch (e) { return toast('无法连接后台，请检查程序是否已退出'); }
  document.body.innerHTML =
    '<div style="display:grid;place-items:center;height:100vh;color:#8493ad;font-family:sans-serif">' +
    '软件已退出，可以关闭这个窗口了</div>';
};

document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    if (e.repeat || e.isComposing || busyUI() || document.querySelector('.modal:not([hidden])')) return;
    const revise = state.mode === 'report' && e.target === $('revisionText');
    const button = revise ? $('btnRevise') : $(state.mode === 'notes' ? 'nRun' : 'btnRun');
    if (button.disabled || !button.getClientRects().length || button.closest('.disabled')) return;
    e.preventDefault();
    button.click();
  }
  if (e.key === 'Escape') $('newModal').hidden = $('modal').hidden = true;
});

window.addEventListener('beforeunload', (e) => {
  if (busyUI()) { e.preventDefault(); e.returnValue = ''; }
});

boot();
