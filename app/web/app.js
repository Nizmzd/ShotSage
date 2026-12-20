/* ShotSage 前端：搜索 / 图库 / 导入队列 / 设置 / 详情编辑 / 原图缩放灯箱 / 导出 / 删除 / 文件夹浏览器(图片缩略图+快捷方式+收藏) / 模型与性能 */
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const RAW_EXTS = ['.arw', '.srf', '.sr2', '.cr2', '.cr3', '.crw', '.nef', '.nrw', '.raf', '.dng', '.orf', '.rw2', '.pef', '.srw', '.3fr', '.erf', '.kdc', '.mef', '.mos', '.mrw', '.iiq', '.rwl'];

const state = {
  view: 'library',
  status: null,
  settings: {},
  assets: [],
  library: {
    items: [], total: 0, offset: 0, limit: 36, hasMore: false,
    sort: 'taken_desc', quality: 'all', month: '', q: '',
    loading: false, loadingMore: false, pendingReload: false,
    timeline: [], reqSeq: 0, firstLoad: true,
  },
  qualityFilter: 'all',
  selection: new Set(),
  currentList: [],
  presets: [],
  presetSessions: [],
  presetCurrent: null,
  presetDetail: null,
  presetDetailBusy: false,
  presetDetailPending: null,
  presetPollTimer: null,
  presetModal: { ids: [], presetId: 'portrait', custom: false, busy: false },
  setup: {
    open: false, status: null, timer: null, busy: false, formRendered: false,
    source: 'modelscope', localDir: '', baseUrl: '', autoShown: false, autoClosed: false,
  },
  exportIds: [],
  deleteIds: [],
  jobs: [],
  jobsTimer: null,
  jobsActive: false,
  jobStatusMap: {},
  _loadingJobs: false,
  statusTimer: null,
  statusBusy: false,
  connFail: 0,
  searching: false,
  loadingAssets: false,
  drawerOpenedAt: 0,
  drawerAsset: null,
  folder: { target: null, title: '', path: '', parent: null, isRoot: true, selectedFile: null, data: null },
  lb: { ids: [], index: 0, scale: 1, fitScale: 1, tx: 0, ty: 0, dragging: false, startX: 0, startY: 0, origTx: 0, origTy: 0 },
};

function toast(msg, type = '', ms = 3600) {
  const wrap = $('#toastWrap');
  // 相同文案的 toast 不堆叠
  Array.from(wrap.children).forEach(c => { if (c.textContent === msg) c.remove(); });
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = msg;
  el.addEventListener('click', () => el.remove());
  wrap.appendChild(el);
  setTimeout(() => el.remove(), ms);
  return el;
}

function imgFallback(el) {
  el.onerror = null;
  el.src = '/static/placeholder.svg';
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function isRawName(name) {
  const n = String(name || '').toLowerCase();
  return RAW_EXTS.some(ext => n.endsWith(ext));
}

async function api(path, opts = {}) {
  const ctrl = new AbortController();
  const timeout = opts.timeout || 20000;
  const timer = setTimeout(() => ctrl.abort(), timeout);
  let res;
  let text;
  try {
    res = await fetch(path, { ...opts, signal: ctrl.signal });
    text = await res.text();
  } catch (e) {
    throw new Error(e.name === 'AbortError' ? '请求超时，模型可能仍在加载' : '无法连接本地服务');
  } finally {
    clearTimeout(timer);
  }
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (!res.ok) {
    const d = data && data.detail ? data.detail : `请求失败 (${res.status})`;
    const msg = typeof d === 'string' ? d : (Array.isArray(d) ? d.map(x => x.msg || JSON.stringify(x)).join('；') : JSON.stringify(d));
    throw new Error(msg);
  }
  return data;
}

/* ---------------- 视图切换 ---------------- */
function switchView(name, opts = {}) {
  state.view = name;
  $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.view === name));
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
  try { localStorage.setItem('ms_view', name); } catch (e) { /* ignore */ }
  if (name === 'library') loadAssets();
  if (name === 'settings') { refreshStatus(true); loadSystem(); }
  if (name === 'import') loadJobs();
  if (name === 'preset' && !(opts && opts.skipPresetLoad)) loadPresetSessions();
  if (name === 'search') setTimeout(() => $('#searchInput').focus(), 30);
}

/* ---------------- 状态 ---------------- */
function applyStatus(s) {
  state.status = s;
  state.connFail = 0;
  $('#connBanner').classList.remove('show');
  $('#navCount').textContent = s.assets;
  $('#verText').textContent = 'v' + s.version + ' · ' + s.prompt_version;
  const ready = s.vl_ready && s.emb_ready;
  $('#modelDot').className = 'dot ' + (ready ? 'ok' : 'wait');
  $('#modelStatusText').textContent = ready ? '模型就绪'
    : (s.vl_ready ? '嵌入模型加载中…' : '视觉模型加载中…');
  $('#stVl').textContent = s.vl_ready ? '就绪' : '加载中…';
  $('#stEmb').textContent = s.emb_ready ? '就绪' : '加载中…';
  const installed = s.models_installed !== false;
  if (!ready && !installed) {
    $('#modelStatusText').textContent = '模型未准备 · 点击配置';
  }
  if (!installed && !state.setup.autoShown) {
    state.setup.autoShown = true;
    setTimeout(() => openSetupOverlay(true), 80);
  }
  if (state.setup.open) updateSetupFromStatus(s);
  $('#stAssets').textContent = s.assets + ' 张';
  $('#stPrompt').textContent = s.prompt_version;
  $('#stVer').textContent = s.version;
  $('#stRoot').textContent = s.paths.root;
  $('#stData').textContent = s.paths.data;
  $('#stLance').textContent = s.paths.lancedb;
  $('#stExport').textContent = s.paths.exports;
  const qp = $('#stQualityPrompt');
  if (qp) qp.textContent = s.quality_prompt_version || '-';
  const qcnt = $('#stQualityCount');
  if (qcnt) {
    const qs = s.quality_summary || {};
    qcnt.textContent = `${qs.total || 0} / ${s.assets} 张`;
    const dv = qs.verdicts || {};
    const dg = qs.grades || {};
    const distTxt = `好片 ${dv['好片'] || 0} · 一般 ${dv['一般'] || 0} · 废片 ${dv['废片'] || 0}` +
      (Object.keys(dg).length ? `（${Object.entries(dg).sort().map(([k, v]) => k + v).join(' ')}）` : '');
    $('#stQualityDist').textContent = distTxt;
    const sel = $('#qualityStrictness');
    if (sel && s.quality_strictness && document.activeElement !== sel) sel.value = s.quality_strictness;
  }
  const active = s.active_jobs || 0;
  const badge = $('#navTasks');
  if (active > 0) { badge.style.display = ''; badge.textContent = active + ' 队列'; }
  else badge.style.display = 'none';
}

async function refreshStatus(force = false) {
  if (state.statusBusy) return;
  state.statusBusy = true;
  try {
    const s = await api('/api/status', { timeout: 6000 });
    const wasReady = state.status && state.status.vl_ready && state.status.emb_ready;
    const assetsChanged = state.status && state.status.assets !== s.assets;
    applyStatus(s);
    const qTotal = (s.quality_summary || {}).total || 0;
    const qualityChanged = state.lastQualityTotal !== undefined && qTotal !== state.lastQualityTotal;
    state.lastQualityTotal = qTotal;
    if (!wasReady && s.vl_ready && s.emb_ready) toast('模型已就绪，可以开始搜索与导入', 'ok');
    if (force) loadAssets();
    else if ((assetsChanged || qualityChanged) && state.view === 'library') loadAssets();
    if (state.view === 'settings') loadSystem();
    scheduleStatus(s.vl_ready && s.emb_ready ? 6000 : 1200);
  } catch (e) {
    state.connFail += 1;
    if (state.connFail >= 2) {
      $('#connBanner').classList.add('show');
      $('#modelDot').className = 'dot err';
      $('#modelStatusText').textContent = '服务未响应';
    }
    scheduleStatus(3000);
  } finally {
    state.statusBusy = false;
  }
}

function scheduleStatus(ms) {
  if (state.statusTimer) clearTimeout(state.statusTimer);
  state.statusTimer = setTimeout(() => refreshStatus(), ms);
}

/* ---------------- 模型与性能（设置页） ---------------- */
function fmtBytes(n) {
  n = Number(n) || 0;
  if (n >= 1024 ** 3) return (n / 1024 ** 3).toFixed(2) + ' GB';
  if (n >= 1024 ** 2) return (n / 1024 ** 2).toFixed(0) + ' MB';
  return Math.max(1, Math.round(n / 1024)) + ' KB';
}

function applySystem(d) {
  state.system = d;
  const hw = d.hardware || {};
  const gpuEl = $('#sysGpu');
  if (gpuEl) {
    const gpus = hw.gpus || [];
    if (gpus.length) {
      gpuEl.textContent = gpus.map(g => `${g.name}（${(g.vram_total_mb / 1024).toFixed(1)} GB 显存${g.driver ? '，驱动 ' + g.driver : ''}）`).join('；');
    } else if ((hw.gpu_names_other || []).length) {
      gpuEl.textContent = `${hw.gpu_names_other.join(' / ')}（无 CUDA 独立显卡）`;
    } else {
      gpuEl.textContent = '未检测到独立显卡（使用 CPU）';
    }
  }
  const cpuEl = $('#sysCpu');
  if (cpuEl) {
    const ram = hw.ram_total_mb ? ` · ${(hw.ram_total_mb / 1024).toFixed(1)} GB 内存` : '';
    cpuEl.textContent = `${hw.cpu_name || 'CPU'} · ${hw.cpu_logical || '?'} 线程${ram}`;
  }
  const rt = d.runtime || null;
  const prof = (rt && rt.profile) || (d.profiles && d.profiles[d.compute_mode]) || {};
  if ($('#sysProfile')) $('#sysProfile').textContent = rt ? (prof.label || '-') + (rt.started_at ? `（${rt.started_at} 启动）` : '') : '尚未启动';
  if ($('#sysProfilePill')) $('#sysProfilePill').textContent = prof.label || '检测中…';
  if ($('#sysProfileReason')) {
    let reason = prof.reason || '-';
    if (rt && rt.note) reason += `；${rt.note}`;
    $('#sysProfileReason').textContent = reason;
  }
  const vr = d.vram;
  if ($('#sysVram')) {
    $('#sysVram').textContent = vr ? `${vr.used_mb} / ${vr.total_mb} MB（空闲 ${vr.free_mb} MB）` : '—（未检测到 NVIDIA 显卡）';
  }
  const sel = $('#computeMode');
  if (sel && document.activeElement !== sel) sel.value = d.compute_mode || 'auto';
  const hint = $('#computeModeHint');
  if (hint) {
    const base = '自动模式：有 NVIDIA 显卡且显存够用就放进显存跑；显存不足会自动少放几层到显存，没有独显/只有核显时自动改用 CPU。运行模式保存后，下次启动应用生效。';
    hint.textContent = d.restart_needed ? '已保存新的运行模式，重启应用后生效。' + base : base;
    hint.classList.toggle('warn', !!d.restart_needed);
  }
  const list = $('#modelList');
  if (list && Array.isArray(d.models)) {
    list.innerHTML = d.models.map(m => {
      const badge = m.enabled ? '<span class="model-badge">使用中</span>' : '<span class="model-badge reserved">已预留 · 未启用</span>';
      return `<div class="model-card${m.enabled ? '' : ' dim'}">
        <div class="model-head"><span class="model-name">${esc(m.name)}</span>${badge}</div>
        <div class="model-role">${esc(m.role)}</div>
        <div class="model-meta">
          <span>量化：<b>${esc(m.quant)}</b></span>
          <span>占用磁盘：<b>${fmtBytes(m.files_size)}</b></span>
          <span>显存需求：<b>${esc(m.vram_need)}</b></span>
          <span>内存需求：<b>${esc(m.ram_need)}</b></span>
        </div>
        <div class="model-note">${esc(m.note)}</div>
      </div>`;
    }).join('');
  }
}

async function loadSystem() {
  try {
    const d = await api('/api/system', { timeout: 8000 });
    applySystem(d);
  } catch (e) { /* 静默：状态栏会显示断连 */ }
}

/* ---------------- 首次使用 · 模型准备向导 ---------------- */
function setupErr(msg) {
  const el = $('#setupError');
  if (!el) return;
  if (msg) { el.textContent = msg; el.style.display = ''; }
  else { el.style.display = 'none'; el.textContent = ''; }
}

function openSetupOverlay() {
  state.setup.open = true;
  state.setup.formRendered = false;
  const ov = $('#setupOverlay');
  if (!ov) return;
  ov.classList.add('show');
  renderSetupForm(true);
  loadSetupStatus();
  startSetupPolling();
}

function closeSetupOverlay() {
  state.setup.open = false;
  const ov = $('#setupOverlay');
  if (ov) ov.classList.remove('show');
  if (state.setup.timer) { clearTimeout(state.setup.timer); state.setup.timer = null; }
}

function startSetupPolling() {
  if (state.setup.timer) clearTimeout(state.setup.timer);
  state.setup.timer = setTimeout(async () => {
    if (!state.setup.open) return;
    await loadSetupStatus();
    if (state.setup.open) startSetupPolling();
  }, 1200);
}

async function loadSetupStatus() {
  try {
    const d = await api('/api/setup/status', { timeout: 10000 });
    state.setup.status = d;
    renderSetup();
  } catch (e) { setupErr('读取模型状态失败：' + e.message); }
}

function renderSetupSources() {
  const d = state.setup.status;
  if (!d) return;
  const box = $('#setupSources');
  if (!box) return;
  box.innerHTML = (d.sources || []).map(s => `<div class="setup-source${state.setup.source === s.id ? ' sel' : ''}" data-src="${esc(s.id)}">
      <div class="setup-source-name">${esc(s.name)}</div><div class="setup-source-desc">${esc(s.desc || '')}</div></div>`).join('');
  box.querySelectorAll('.setup-source').forEach(el => el.addEventListener('click', () => {
    if (state.setup.status && state.setup.status.task && state.setup.status.task.running) return;
    state.setup.source = el.dataset.src;
    renderSetupSources();
    renderSetupButtons();
  }));
  renderSetupSourceExtra();
}

function renderSetupSourceExtra() {
  const box = $('#setupSourceExtra');
  if (!box) return;
  const src = state.setup.source;
  if (src === 'local') {
    box.innerHTML = `<div class="row"><input id="setupLocalDir" type="text" placeholder="例如 D:\\\\models（内含 qwen2.5-vl-7b\\\\ 与 embeddinggemma\\\\ 子目录）" value="${esc(state.setup.localDir || '')}"><button class="btn ghost sm" id="setupBrowseBtn">浏览…</button></div>`;
    box.querySelector('#setupLocalDir').addEventListener('input', e => { state.setup.localDir = e.target.value; });
    box.querySelector('#setupBrowseBtn').addEventListener('click', () => openFolderPicker('#setupLocalDir', '选择已有模型文件夹'));
  } else if (src === 'custom') {
    box.innerHTML = `<div class="row"><input id="setupBaseUrl" type="text" placeholder="https://your-mirror.example/models（按 <基址>/<模型目录>/<文件名> 拼接）" value="${esc(state.setup.baseUrl || '')}"></div>`;
    box.querySelector('#setupBaseUrl').addEventListener('input', e => { state.setup.baseUrl = e.target.value; });
  } else {
    const desc = {
      modelscope: 'Qwen2.5-VL 从 ModelScope 下载；EmbeddingGemma 自动使用 hf-mirror 国内镜像。',
      'hf-mirror': '两个模型都从 hf-mirror.com 下载（国内可访问的 HuggingFace 镜像）。',
      huggingface: '两个模型从 huggingface.co 官方下载，适合海外网络。',
    }[src] || '';
    box.innerHTML = `<div class="hint muted small" style="line-height:1.7">${esc(desc)}</div>`;
  }
}

function renderSetupForm(force = false) {
  const d = state.setup.status;
  if (!d) return;
  if (state.setup.formRendered && !force) return;
  renderSetupSources();
  state.setup.formRendered = true;
}

function renderSetupButtons() {
  const st = state.setup.status;
  if (!st) return;
  const task = st.task;
  const running = !!(task && task.running);
  const ready = !!st.ready;
  const serversReady = !!(state.status && state.status.vl_ready && state.status.emb_ready);
  const btn = $('#setupStartBtn'), cancel = $('#setupCancelBtn'), form = $('#setupForm');
  if (!btn) return;
  cancel.style.display = running ? '' : 'none';
  if (running) {
    btn.disabled = true; btn.textContent = '正在准备模型…'; form.style.display = 'none';
  } else if (ready || serversReady) {
    btn.disabled = false; btn.textContent = '进入应用'; form.style.display = 'none'; cancel.style.display = 'none';
  } else {
    btn.disabled = false; form.style.display = '';
    btn.textContent = state.setup.source === 'local' ? '导入并校验本地模型' : '开始下载并校验';
    if (task && task.status === 'error') btn.textContent = '重试';
  }
}

function renderSetup() {
  const d = state.setup.status;
  if (!d) return;
  const task = d.task;
  const serversReady = !!(state.status && state.status.vl_ready && state.status.emb_ready);
  $('#setupStatePill').textContent = d.ready
    ? (serversReady ? '模型就绪' : '文件就绪 · 启动中')
    : (task && task.running ? '准备中' : '缺少模型');
  const list = $('#setupModelList');
  list.innerHTML = (d.models || []).map(m => `<div class="setup-model${m.ready ? ' ready' : ''}">
      <div class="setup-model-head"><span class="setup-model-name">${esc(m.name)}</span>
        <span class="setup-model-role">${esc(m.role || '')}</span>
        <span class="setup-badge ${m.ready ? 'ok' : 'miss'}">${m.ready ? '已就绪' : '缺失'}</span>
        <span class="setup-badge lic">${esc(m.license || '')}</span></div>
      <div class="setup-files">${(m.files || []).map(f => `<div class="setup-file-row"><code>${esc(m.target_dir)}/${esc(f.name)}</code><span>${fmtBytes(f.size)} · <span class="${f.ok ? 'ok' : 'miss'}">${f.ok ? '✓ 已就绪' : (f.exists ? '大小不符，需重新下载' : '缺失')}</span></span></div>`).join('')}</div>
    </div>`).join('');
  const rt = d.runtime || {};
  const rtel = $('#setupRuntime');
  rtel.className = 'setup-runtime ' + (rt.exists ? 'ok' : 'warn');
  rtel.innerHTML = rt.exists
    ? '✓ llama.cpp 运行时就绪：<code>' + esc(rt.display_path || rt.path) + '</code>'
    : '⚠ 未找到 llama-server.exe：请从 llama.cpp 官方 Windows 构建取 llama-server.exe 及同目录 DLL 放到 <code>runtime\\\\llama\\\\</code>（或用 SHOTSAGE_LLAMA_DIR / LLAMA_SERVER 指定）；模型准备好后仍需它加载模型。';
  renderSetupForm(false);
  const prog = $('#setupProgress');
  if (task && (task.running || task.status === 'done' || task.status === 'error' || task.status === 'cancelled')) {
    prog.style.display = '';
    const pct = Math.max(0, Math.min(100, Number(task.percent || 0)));
    $('#setupProgressPct').textContent = (task.status === 'done' ? 100 : Math.round(pct)) + '%';
    $('#setupProgressBar').style.width = (task.status === 'done' ? 100 : pct) + '%';
    $('#setupProgressText').textContent = task.running
      ? (task.message || '准备中…')
      : (task.status === 'done' ? '模型文件已就绪，正在启动识别服务…'
        : (task.status === 'error' ? '任务失败' : '已取消'));
    $('#setupProgressMeta').textContent = `已处理 ${fmtBytes(task.done_bytes || 0)} / ${fmtBytes(task.total_bytes || 0)}`
      + (task.file_total ? ` · 文件 ${task.file_index || 0}/${task.file_total}` : '');
    $('#setupLogPre').textContent = (task.logs || []).slice(-12).join('\n');
    if (task.status === 'error' && task.error) setupErr(task.error);
    else if (task.status !== 'error') setupErr('');
  } else if (d.ready) {
    prog.style.display = '';
    $('#setupProgressPct').textContent = '100%';
    $('#setupProgressBar').style.width = '100%';
    $('#setupProgressText').textContent = serversReady ? '模型已就绪，可以开始使用' : '模型文件已就绪，正在加载模型服务（约 10–20 秒）…';
    $('#setupProgressMeta').textContent = '本地已校验完成';
    $('#setupLogPre').textContent = '';
    setupErr('');
  } else {
    prog.style.display = 'none';
  }
  renderSetupButtons();
  if (d.ready && serversReady && state.setup.open && !state.setup.autoClosed) {
    state.setup.autoClosed = true;
    toast('模型已就绪，可以开始使用', 'ok');
    setTimeout(() => { if (state.setup.open) closeSetupOverlay(); }, 650);
  }
}

function updateSetupFromStatus(s) {
  if (!state.setup.open) return;
  if (s.models_installed && state.setup.status && state.setup.status.ready) renderSetup();
  else if (state.setup.status) {
    if (s.models_installed && !(state.setup.status.ready)) loadSetupStatus();
    else renderSetupButtons();
  }
}

async function startSetupTask() {
  if (state.setup.busy) return;
  const d = state.setup.status;
  if (!d) return;
  if (d.ready) { closeSetupOverlay(); return; }
  if (!$('#setupLicense').checked) {
    setupErr('请先阅读并勾选同意模型许可条款（包括 EmbeddingGemma 的 Gemma Terms of Use）。');
    return;
  }
  const src = state.setup.source;
  const body = {
    source: src, base_url: state.setup.baseUrl || '',
    source_dir: state.setup.localDir || '', accept_license: true,
  };
  if (src === 'local' && !body.source_dir.trim()) { setupErr('请填写或浏览选择本地已有模型文件夹。'); return; }
  if (src === 'custom' && !/^https?:\/\//.test(body.base_url.trim())) { setupErr('自定义镜像地址需以 http:// 或 https:// 开头。'); return; }
  state.setup.busy = true;
  setupErr('');
  try {
    await api('/api/setup/start', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body), timeout: 15000,
    });
    toast('已开始准备模型，可关闭向导后台继续，完成后自动启动服务', 'ok', 4200);
    await loadSetupStatus();
    startSetupPolling();
  } catch (e) { setupErr(e.message); }
  finally { state.setup.busy = false; }
}

/* ---------------- 卡片 ---------------- */
function skeletonHtml(n = 8) {
  return Array.from({ length: n }, () =>
    `<div class="sk"><div class="sk-img"></div><div class="sk-line"></div><div class="sk-line short"></div></div>`).join('');
}

function cardHtml(a, opts = {}) {
  let tags = (a.tags || []).slice();
  if (opts.query) {
    const q = String(opts.query);
    tags.sort((x, y) => {
      const sx = String(x).split('').some(ch => q.includes(ch)) ? 0 : 1;
      const sy = String(y).split('').some(ch => q.includes(ch)) ? 0 : 1;
      return sx - sy;
    });
  }
  const tagsHtml = tags.slice(0, 8).map(t => `<span class="tag">${esc(t)}</span>`).join('');
  const checked = state.selection.has(a.asset_id) ? 'checked' : '';
  const sel = opts.selectable ? `<input type="checkbox" class="sel" data-id="${a.asset_id}" ${checked} title="选择">` : '';
  const score = opts.showScore && a.score !== undefined ? `<div class="score">相似度 ${Number(a.score).toFixed(2)}</div>` : '';
  const selectedCls = state.selection.has(a.asset_id) ? ' selected' : '';
  const tsize = opts.thumbSize || 480;
  const thumb = `/api/asset/${a.asset_id}/thumb?size=${tsize}`;
  const rawBadge = a.is_raw ? `<span class="tag brand" style="position:absolute;left:8px;bottom:8px;z-index:1">RAW</span>` : '';
  const q = a.quality;
  const qBadge = q ? `<div class="q-badge q-${esc(q.grade)}">${esc(q.grade)} · ${esc(q.overall_score)}分</div>` : '';
  return `<div class="card${selectedCls}" data-open="${a.asset_id}">
    ${sel}${score}
    <div class="thumb-wrap"><img class="thumb" loading="lazy" src="${thumb}" alt="" onerror="imgFallback(this)">${rawBadge}${qBadge}</div>
    <div class="body">
      <div class="c-title" title="${esc(a.filename)}">${esc(a.scene || a.filename || '未命名')}</div>
      <div class="c-file">${esc(a.filename || '')}</div>
      <div class="c-desc">${esc(a.description || '')}</div>
      <div class="c-tags">${tagsHtml}</div>
    </div>
  </div>`;
}

function bindCards(container, ids) {
  if (ids) state.currentList = ids.slice();
  container.querySelectorAll('.card').forEach(card => {
    card.addEventListener('click', (e) => {
      if (e.target.classList.contains('sel')) return;
      openDetail(card.dataset.open);
    });
  });
  container.querySelectorAll('.sel').forEach(cb => {
    cb.addEventListener('click', e => e.stopPropagation());
    cb.addEventListener('change', () => {
      if (cb.checked) state.selection.add(cb.dataset.id); else state.selection.delete(cb.dataset.id);
      const card = cb.closest('.card');
      card.classList.toggle('selected', cb.checked);
      updateToolbarButtons();
    });
  });
}

/* ---------------- 搜索 ---------------- */
async function doSearch() {
  if (state.searching) return;
  const q = $('#searchInput').value.trim();
  if (!q) { $('#searchInput').focus(); return; }
  state.searching = true;
  const btn = $('#searchBtn');
  const grid = $('#searchGrid');
  const empty = $('#searchEmpty');
  btn.disabled = true; btn.textContent = '搜索中…';
  $('#searchMeta').textContent = `正在搜索 “${q}” …`;
  empty.classList.remove('show');
  grid.style.display = '';
  grid.innerHTML = skeletonHtml(8);
  try {
    const d = await api('/api/search?q=' + encodeURIComponent(q) + '&k=24', { timeout: 30000 });
    const rows = d.results || [];
    $('#searchMeta').textContent = rows.length ? `“${q}” 找到 ${rows.length} 张` : `“${q}” 没有找到相关照片，换个说法试试`;
    grid.innerHTML = rows.map(r => cardHtml(r, { showScore: true, query: q })).join('');
    grid.style.display = rows.length ? '' : 'none';
    empty.classList.toggle('show', rows.length === 0);
    bindCards(grid, rows.map(r => r.asset_id));
  } catch (e) {
    grid.innerHTML = '';
    grid.style.display = 'none';
    $('#searchMeta').textContent = '';
    empty.classList.add('show');
    toast(e.message, 'err');
  } finally {
    state.searching = false;
    btn.disabled = false; btn.textContent = '搜索';
  }
}

/* ---------------- 图库（分页 + 时间轴 + 排序，面向万级图库） ---------------- */
const LIB_TIME_SORTS = ['taken_desc', 'taken_asc'];

function libQueryParams(extra = {}) {
  const lib = state.library;
  const p = new URLSearchParams();
  p.set('sort', lib.sort);
  p.set('quality', lib.quality);
  if (lib.month) p.set('year_month', lib.month);
  if (lib.q) p.set('q', lib.q);
  Object.entries(extra).forEach(([k, v]) => p.set(k, v));
  return p.toString();
}

function ymLabel(ym) {
  const m = /^(\d{4})-(\d{2})$/.exec(ym || '');
  return m ? `${Number(m[1])}年${Number(m[2])}月` : (ym || '未知时间');
}

function groupByMonth(rows) {
  const groups = [];
  const map = new Map();
  rows.forEach(a => {
    const ts = Number(a.taken_at || a.mtime || 0);
    const d = new Date(ts * 1000);
    const ym = isNaN(d.getTime()) ? '0000-00' : `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
    let g = map.get(ym);
    if (!g) { g = { ym, label: ymLabel(ym), rows: [] }; map.set(ym, g); groups.push(g); }
    g.rows.push(a);
  });
  return groups;
}

function monthBlockHtml(g) {
  return `<div class="month-block" data-ym="${esc(g.ym)}">
    <div class="month-head"><span class="month-title">${esc(g.label)}</span><span class="month-count">${g.rows.length} 张</span></div>
    <div class="grid">${g.rows.map(a => cardHtml(a, { selectable: true, thumbSize: 320 })).join('')}</div>
  </div>`;
}

function renderTimelineChips() {
  const el = $('#libTimeline');
  if (!el) return;
  const lib = state.library;
  const buckets = lib.timeline || [];
  const totalAll = buckets.reduce((s, b) => s + (b.count || 0), 0);
  const chips = [`<button class="tl-chip${!lib.month ? ' active' : ''}" data-ym="">全部时间 <b>${totalAll}</b></button>`]
    .concat(buckets.map(b => `<button class="tl-chip${lib.month === b.ym ? ' active' : ''}" data-ym="${esc(b.ym)}">${esc(b.label)} <b>${b.count}</b></button>`));
  el.innerHTML = chips.join('');
  el.style.display = buckets.length || lib.total ? '' : 'none';
  el.querySelectorAll('.tl-chip').forEach(b => b.addEventListener('click', () => {
    const ym = b.dataset.ym || '';
    if (lib.month === ym) return;
    lib.month = ym;
    loadAssets();
  }));
}

function renderLibrary() {
  const lib = state.library;
  const wrap = $('#libGrid');
  const items = lib.items || [];
  $('#libCount').textContent = (items.length < lib.total ? `已加载 ${items.length} / ${lib.total} 张` : `${lib.total} 张`);
  updateToolbarButtons();
  renderTimelineChips();
  const empty = $('#libEmpty');
  const loading = lib.loading && !items.length;
  if (loading) {
    wrap.style.display = '';
    wrap.innerHTML = `<div class="grid">${skeletonHtml(8)}</div>`;
    empty.classList.remove('show');
    $('#libSentinel').style.display = 'none';
    return;
  }
  const isTime = LIB_TIME_SORTS.includes(lib.sort);
  if (isTime) {
    wrap.innerHTML = groupByMonth(items).map(monthBlockHtml).join('');
  } else {
    wrap.innerHTML = items.length ? `<div class="grid">${items.map(a => cardHtml(a, { selectable: true, thumbSize: 320 })).join('')}</div>` : '';
  }
  wrap.style.display = items.length ? '' : 'none';
  state.assets = items;
  state.currentList = items.map(a => a.asset_id);
  if (!lib.total) {
    empty.classList.add('show');
    const filtered = !!(lib.month || lib.quality !== 'all' || lib.q);
    empty.querySelector('.empty-title').textContent = filtered ? '当前筛选条件下没有照片' : '图库还是空的';
    empty.querySelector('.empty-sub').textContent = filtered
      ? '换一个时间或质量筛选条件试试。'
      : '去「导入」选择本机照片或文件夹（支持 JPG/PNG 和 Sony/Nikon/Canon/Fujifilm 等相机 RAW），模型会逐张生成描述与标签并自动做摄影师视角质量评估。';
    const gb = empty.querySelector('#goImportBtn');
    if (gb) gb.style.display = filtered ? 'none' : '';
  } else {
    empty.classList.remove('show');
  }
  const sentinel = $('#libSentinel');
  if (lib.hasMore) { sentinel.style.display = ''; $('#libSentinelText').textContent = '继续向下滚动加载更多…'; }
  else sentinel.style.display = 'none';
  maybeLoadMoreIfShort();
}

function appendLibraryRows(newRows) {
  if (!newRows.length) return;
  const lib = state.library;
  const wrap = $('#libGrid');
  const html = (rows) => rows.map(a => cardHtml(a, { selectable: true, thumbSize: 320 })).join('');
  if (!LIB_TIME_SORTS.includes(lib.sort)) {
    let grid = wrap.querySelector('.grid');
    if (!grid) { wrap.innerHTML = '<div class="grid"></div>'; grid = wrap.querySelector('.grid'); }
    grid.insertAdjacentHTML('beforeend', html(newRows));
    return;
  }
  groupByMonth(newRows).forEach(g => {
    const blocks = wrap.querySelectorAll('.month-block');
    const last = blocks[blocks.length - 1];
    if (last && last.dataset.ym === g.ym) {
      const grid = last.querySelector('.grid');
      grid.insertAdjacentHTML('beforeend', html(g.rows));
      const cnt = grid.querySelectorAll('.card').length;
      last.querySelector('.month-count').textContent = `${cnt} 张`;
    } else {
      wrap.insertAdjacentHTML('beforeend', monthBlockHtml(g));
    }
  });
}

function isSentinelVisible() {
  const content = $('#libContent');
  const s = $('#libSentinel');
  if (!content || !s || !state.library.hasMore) return false;
  const cr = content.getBoundingClientRect();
  const sr = s.getBoundingClientRect();
  return sr.top <= cr.bottom + 300;
}

function maybeLoadMoreIfShort() {
  if (!state.library.hasMore || state.library.loading || state.library.loadingMore) return;
  setTimeout(() => { if (isSentinelVisible()) loadMoreAssets(); }, 60);
}

async function loadMoreAssets() {
  const lib = state.library;
  if (lib.loading || lib.loadingMore || !lib.hasMore) return;
  lib.loadingMore = true;
  const seq = lib.reqSeq;
  $('#libSentinelText').textContent = '正在加载更多…';
  try {
    const offset = lib.items.length;
    const page = await api('/api/gallery/assets?' + libQueryParams({ limit: lib.limit, offset }), { timeout: 15000 });
    if (seq !== lib.reqSeq) return;
    const rows = page.items || [];
    lib.items = lib.items.concat(rows);
    lib.total = page.total || lib.items.length;
    lib.hasMore = !!page.has_more;
    lib.offset = lib.items.length;
    appendLibraryRows(rows);
    state.assets = lib.items;
    state.currentList = lib.items.map(a => a.asset_id);
    $('#libCount').textContent = (lib.items.length < lib.total ? `已加载 ${lib.items.length} / ${lib.total} 张` : `${lib.total} 张`);
    const sentinel = $('#libSentinel');
    if (lib.hasMore) { sentinel.style.display = ''; $('#libSentinelText').textContent = '继续向下滚动加载更多…'; }
    else sentinel.style.display = 'none';
    if (lib.hasMore) maybeLoadMoreIfShort();
  } catch (e) {
    $('#libSentinelText').textContent = '加载失败，点击重试';
    const s = $('#libSentinel');
    s.style.display = ''; s.style.cursor = 'pointer';
    s.onclick = () => { s.onclick = null; s.style.cursor = ''; loadMoreAssets(); };
    toast(e.message, 'err');
  } finally {
    lib.loadingMore = false;
  }
}

async function loadAssets() {
  const lib = state.library;
  if (lib.loading) { lib.pendingReload = true; return; }
  lib.loading = true;
  const seq = ++lib.reqSeq;
  const wrap = $('#libGrid');
  try {
    if (!lib.items.length) {
      wrap.style.display = '';
      wrap.innerHTML = `<div class="grid">${skeletonHtml(8)}</div>`;
      $('#libEmpty').classList.remove('show');
      $('#libSentinel').style.display = 'none';
    }
    const [tlRes, page] = await Promise.all([
      api('/api/gallery/timeline?quality=' + encodeURIComponent(lib.quality), { timeout: 12000 }).catch(() => null),
      api('/api/gallery/assets?' + libQueryParams({ limit: lib.limit, offset: 0 }), { timeout: 15000 }),
    ]);
    if (seq !== lib.reqSeq) return;
    if (tlRes) lib.timeline = tlRes.buckets || [];
    lib.items = page.items || [];
    lib.total = page.total || 0;
    lib.hasMore = !!page.has_more;
    lib.offset = lib.items.length;
    lib.loading = false;
    renderLibrary();
  } catch (e) {
    if (seq === lib.reqSeq) { wrap.innerHTML = ''; wrap.style.display = 'none'; toast(e.message, 'err'); }
  } finally {
    lib.loading = false;
    if (lib.pendingReload) { lib.pendingReload = false; loadAssets(); }
  }
}

function updateToolbarButtons() {
  const n = state.selection.size;
  const ex = $('#exportSelBtn');
  ex.textContent = `导出所选 (${n})`;
  ex.disabled = n === 0;
  const del = $('#deleteSelBtn');
  del.textContent = `删除所选 (${n})`;
  del.disabled = n === 0;
  const pb = $('#presetEvalBtn');
  if (pb) { pb.textContent = `🎯 专题评审 (${n})`; pb.disabled = n === 0; }
}

function syncSelectionDom() {
  document.querySelectorAll('#libGrid .card').forEach(card => {
    const cb = card.querySelector('.sel');
    const on = cb && state.selection.has(cb.dataset.id);
    if (cb) cb.checked = !!on;
    card.classList.toggle('selected', !!on);
  });
}

function initLibraryEvents() {
  const grid = $('#libGrid');
  grid.addEventListener('click', e => {
    if (e.target.closest('.sel')) return;
    const card = e.target.closest('.card');
    if (card && card.dataset.open) openDetail(card.dataset.open);
  });
  grid.addEventListener('change', e => {
    const cb = e.target.closest('.sel');
    if (!cb) return;
    if (cb.checked) state.selection.add(cb.dataset.id); else state.selection.delete(cb.dataset.id);
    const card = cb.closest('.card');
    if (card) card.classList.toggle('selected', cb.checked);
    updateToolbarButtons();
  });
  const root = $('#libContent');
  const sentinel = $('#libSentinel');
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(entries => {
      entries.forEach(en => { if (en.isIntersecting) loadMoreAssets(); });
    }, { root, rootMargin: '420px 0px' });
    io.observe(sentinel);
  }
  root.addEventListener('scroll', () => { if (isSentinelVisible()) loadMoreAssets(); }, { passive: true });
}

/* ---------------- AI 专题评审（手动集合评估：门类预设 + 自定义标准） ---------------- */
async function ensurePresetsLoaded() {
  if (state.presets && state.presets.length) return state.presets;
  const d = await api('/api/presets', { timeout: 10000 });
  state.presets = d.presets || [];
  return state.presets;
}

function openPresetModal(ids) {
  const list = Array.from(new Set(ids || [])).filter(Boolean);
  if (!list.length) { toast('请先在图库勾选要评审的照片', 'err'); return; }
  state.presetModal = { ids: list, presetId: 'portrait', custom: false, busy: false };
  $('#presetSelCount').textContent = list.length;
  $('#presetCustomName').value = '';
  $('#presetCustomPrompt').value = '';
  $('#presetOverlay').classList.add('show');
  (async () => {
    try { await ensurePresetsLoaded(); } catch (e) { toast(e.message, 'err'); }
    renderPresetModalChoices();
  })();
}
function closePresetModal() { $('#presetOverlay').classList.remove('show'); }

function renderPresetModalChoices() {
  const box = $('#presetCards');
  const pm = state.presetModal;
  const cards = (state.presets || []).map(p => `
    <div class="preset-card-choice${!pm.custom && pm.presetId === p.id ? ' sel' : ''}" data-pid="${esc(p.id)}">
      <div class="pcc-head"><span class="pcc-icon">${esc(p.icon)}</span><span class="pcc-name">${esc(p.name)}</span></div>
      <div class="pcc-tag">${esc(p.tag || '')}</div>
    </div>`).join('');
  const customCard = `
    <div class="preset-card-choice custom${pm.custom ? ' sel' : ''}" data-pid="custom">
      <div class="pcc-head"><span class="pcc-icon">✨</span><span class="pcc-name">自定义标准</span></div>
      <div class="pcc-tag">用一句话描述你要什么样的照片（可写权重）</div>
    </div>`;
  box.innerHTML = cards + customCard;
  box.querySelectorAll('.preset-card-choice').forEach(el => el.addEventListener('click', () => {
    const pid = el.dataset.pid;
    pm.custom = pid === 'custom';
    if (!pm.custom) pm.presetId = pid;
    renderPresetModalChoices();
  }));
  $('#presetCustomBox').style.display = pm.custom ? '' : 'none';
  renderPresetPreview();
}

function renderPresetPreview() {
  const el = $('#presetPreview');
  if (!el) return;
  const pm = state.presetModal;
  if (pm.custom) {
    el.innerHTML = `<div class="preset-preview-title">✨ 自定义标准评审</div>
      <div class="hint muted small" style="line-height:1.75">你的自然语言标准拥有最高优先级：模型会拆维度、按你写的权重（没写则自动分配）加权打分，≥80 推荐 / 60–79 可选 / &lt;60 淘汰。结果会记入该照片的详情页，并在「专题评审」页汇总展示。</div>`;
    return;
  }
  const p = (state.presets || []).find(x => x.id === pm.presetId) || (state.presets || [])[0];
  if (!p) { el.innerHTML = ''; return; }
  el.innerHTML = `<div class="preset-preview-title">${esc(p.icon)} ${esc(p.name)} <span class="pill">${esc(p.tag || '')}</span></div>
    <div class="hint muted small" style="margin:4px 0 8px;line-height:1.7">${esc(p.desc || '')}</div>
    <div class="preset-dim-list">${(p.dimensions || []).map(d => `
      <div class="preset-dim-row"><span class="pd-name">${esc(d.name)}</span><span class="pd-weight">${esc(d.weight)}%</span><span class="pd-hint">${esc(d.hint || '')}</span></div>`).join('')}</div>`;
}

async function startPresetSession() {
  const pm = state.presetModal;
  if (pm.busy) return;
  if (!pm.ids.length) { toast('没有选中的照片', 'err'); return; }
  const prompt = ($('#presetCustomPrompt').value || '').trim();
  const name = ($('#presetCustomName').value || '').trim();
  if (pm.custom && prompt.length < 4) { toast('请填写自定义评审标准', 'err'); $('#presetCustomPrompt').focus(); return; }
  const btn = $('#presetStart'); btn.disabled = true; btn.textContent = '正在创建…';
  pm.busy = true;
  try {
    const body = {
      preset_id: pm.custom ? 'custom' : pm.presetId, name,
      prompt: pm.custom ? prompt : '', asset_ids: pm.ids.slice(),
    };
    const d = await api('/api/preset/sessions', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body), timeout: 20000,
    });
    closePresetModal();
    state.selection.clear();
    syncSelectionDom();
    updateToolbarButtons();
    toast(`已开始专题评审（${pm.ids.length} 张），可在「专题评审」查看进度与结果`, 'ok', 4800);
    // 先锁定到新会话再切页，避免 switchView 触发的旧会话详情加载与新会话加载赛跑
    state.presetCurrent = d.session.id;
    state.presetDetail = null;
    state.presetDetailBusy = false;
    state.presetDetailPending = null;
    clearPresetPoll();
    switchView('preset', { skipPresetLoad: true });
    await loadPresetSessions(d.session.id);
    loadJobs(); refreshStatus();
  } catch (e) { toast(e.message, 'err'); }
  finally { pm.busy = false; btn.disabled = false; btn.textContent = '开始专题评审'; }
}

async function loadPresetSessions(selectId) {
  try {
    const d = await api('/api/preset/sessions?limit=80', { timeout: 10000 });
    state.presetSessions = d.sessions || [];
  } catch (e) { state.presetSessions = state.presetSessions || []; }
  if (selectId) state.presetCurrent = selectId;
  if (!state.presetCurrent || !state.presetSessions.some(s => s.id === state.presetCurrent)) {
    state.presetCurrent = state.presetSessions.length ? state.presetSessions[0].id : null;
  }
  if (!state.presetCurrent) { state.presetDetail = null; clearPresetPoll(); }
  renderPresetSessionsList();
  renderPresetDetail();
  if (state.presetCurrent) loadPresetSessionDetail(state.presetCurrent);
  else clearPresetPoll();
}

function presetStatusText(s) {
  const st = s.status || 'queued';
  if (st === 'queued') return '排队中';
  if (st === 'running') return `评审中 ${s.done || 0}/${s.total || 0}`;
  if (st === 'done') return `已完成 ${s.done || 0}/${s.total || 0}` + (s.failed ? ` · 失败 ${s.failed}` : '');
  if (st === 'cancelled') return '已取消';
  return '出错';
}

function renderPresetSessionsList() {
  const box = $('#presetSessions');
  if (!box) return;
  const list = state.presetSessions || [];
  $('#presetCount').textContent = `${list.length} 次`;
  if (!list.length) {
    box.innerHTML = `<div class="preset-side-empty">还没有专题评审记录。<br>去「图库」勾选照片后点「🎯 专题评审」开始第一次。</div>`;
    return;
  }
  box.innerHTML = list.map(s => {
    const active = s.status === 'queued' || s.status === 'running';
    const sel = s.id === state.presetCurrent ? ' sel' : '';
    const time = s.created_at ? new Date(s.created_at * 1000).toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
    return `<div class="preset-session-item${sel}" data-sid="${esc(s.id)}">
      <div class="psi-head"><span class="psi-icon">${esc(s.preset_icon || '🎯')}</span><span class="psi-name">${esc(s.name || s.preset_name || '专题评审')}</span></div>
      <div class="psi-sub">${esc(s.preset_name || '')} · ${esc(s.asset_count || s.total || 0)} 张</div>
      <div class="psi-foot"><span class="psi-status st-${esc(s.status || 'queued')}">${esc(presetStatusText(s))}${active ? '…' : ''}</span><span class="psi-time">${esc(time)}</span></div>
      ${active ? '' : `<button class="icon-btn psi-del" data-del-session="${esc(s.id)}" title="删除这次评审">✕</button>`}
    </div>`;
  }).join('');
  box.querySelectorAll('.preset-session-item').forEach(el => el.addEventListener('click', e => {
    if (e.target.closest('[data-del-session]')) return;
    const sid = el.dataset.sid;
    if (state.presetCurrent === sid) return;
    state.presetCurrent = sid;
    state.presetDetail = null;
    renderPresetSessionsList();
    renderPresetDetail();
    loadPresetSessionDetail(sid);
  }));
  box.querySelectorAll('[data-del-session]').forEach(b => b.addEventListener('click', async e => {
    e.stopPropagation();
    const sid = b.dataset.delSession;
    if (!confirm('确定删除这次专题评审记录吗？（只删评审结果，不影响照片与原始质量评估）')) return;
    try {
      await api('/api/preset/sessions/' + sid, { method: 'DELETE' });
      if (state.presetCurrent === sid) { state.presetCurrent = null; state.presetDetail = null; }
      toast('已删除该次专题评审记录', 'ok');
      loadPresetSessions();
    } catch (err) { toast(err.message, 'err'); }
  }));
}

function clearPresetPoll() {
  if (state.presetPollTimer) { clearTimeout(state.presetPollTimer); state.presetPollTimer = null; }
}

function schedulePresetPoll(sid) {
  clearPresetPoll();
  state.presetPollTimer = setTimeout(async () => {
    if (state.view !== 'preset' || state.presetCurrent !== sid) return;
    await loadPresetSessionDetail(sid, true);
  }, 1000);
}

async function loadPresetSessionDetail(sid, silent = false) {
  if (state.presetDetailBusy) {
    // 正在加载别的会话：记下最新请求，等当前请求结束后补载，避免新会话详情被丢弃卡在空状态
    state.presetDetailPending = sid;
    if (silent) schedulePresetPoll(sid);
    return;
  }
  state.presetDetailBusy = true;
  state.presetDetailPending = null;
  try {
    const d = await api('/api/preset/sessions/' + sid, { timeout: 15000 });
    if (state.presetCurrent !== sid) return;
    state.presetDetail = d;
    const i = (state.presetSessions || []).findIndex(s => s.id === sid);
    if (i >= 0) {
      state.presetSessions[i] = Object.assign({}, state.presetSessions[i], d.session, { asset_count: (d.session.asset_ids || []).length });
      renderPresetSessionsList();
    }
    renderPresetDetail();
    const st = d.session && d.session.status;
    if (st === 'queued' || st === 'running') schedulePresetPoll(sid);
    else clearPresetPoll();
  } catch (e) {
    if (!silent) toast(e.message, 'err');
  } finally {
    state.presetDetailBusy = false;
    const pend = state.presetDetailPending;
    state.presetDetailPending = null;
    if (pend && pend === state.presetCurrent && state.view === 'preset') {
      const cur = state.presetDetail && state.presetDetail.session && state.presetDetail.session.id;
      if (cur !== pend) loadPresetSessionDetail(pend, true);
      else {
        const st = state.presetDetail.session && state.presetDetail.session.status;
        if (st === 'queued' || st === 'running') schedulePresetPoll(pend);
      }
    }
  }
}

function presetDimensionBars(res) {
  const dims = res.dimensions || [];
  if (!dims.length) return '';
  return `<div class="q-dims">${dims.map(d => {
    const sc = Math.max(0, Math.min(100, Math.round(Number(d.score) || 0)));
    return `<div class="q-dim"><span class="qd-name" title="${esc(d.name)}">${esc(d.name)}</span>
      <span class="qd-bar"><span class="qd-fill" style="width:${sc}%"></span></span>
      <span class="qd-score">${sc}</span></div>
      <div class="preset-dim-reason">${d.weight ? `权重 ${esc(d.weight)}% · ` : ''}${esc(d.reason || '')}</div>`;
  }).join('')}</div>`;
}

function renderPresetDetail() {
  const box = $('#presetDetail');
  if (!box) return;
  const d = state.presetDetail;
  if (!d || !d.session || d.session.id !== state.presetCurrent) {
    box.innerHTML = `<div class="preset-empty">
      <div class="preset-empty-ico">🎯</div>
      <div class="preset-empty-title">选一组照片，按门类或你自己的标准细挑一次</div>
      <div class="preset-empty-sub">专题评审是在通用「摄影师视角」质量评估之上的二次评审：不同摄影门类关注点不同，你也可以用自己的话写筛选标准（支持权重）。<br>它只在你手动圈选并点击开始后运行。</div>
      <button class="btn primary" id="presetEmptyGoBtn" style="margin-top:14px">去图库勾选照片</button>
    </div>`;
    const b = $('#presetEmptyGoBtn'); if (b) b.onclick = () => switchView('library');
    return;
  }
  const s = d.session;
  const active = s.status === 'queued' || s.status === 'running';
  const pct = s.total ? Math.round((s.done || 0) / s.total * 100) : 0;
  const results = d.results || [];
  const created = s.created_at ? new Date(s.created_at * 1000).toLocaleString('zh-CN', { hour12: false }) : '';
  const stTxt = presetStatusText(s);
  box.innerHTML = `
    <div class="preset-detail-head">
      <div class="pdh-title"><span class="pdh-icon">${esc(s.preset_icon || '🎯')}</span>
        <div><div class="pdh-name">${esc(s.name || s.preset_name || '专题评审')}</div>
        <div class="pdh-sub">标准：${esc(s.preset_name || '')} · 共 ${esc(s.total || (s.asset_ids || []).length || 0)} 张 · ${esc(created)}</div></div>
      </div>
      <div class="pdh-actions">
        ${active ? `<button class="btn ghost sm danger" id="presetCancelJobBtn">取消评审</button>` : ''}
        <button class="btn ghost sm" id="presetRepeatBtn" title="用同样的标准创建一次新的评审">重新运行</button>
      </div>
    </div>
    ${s.prompt_text ? `<div class="preset-prompt-box"><div class="d-label">你的自定义标准</div><div class="d-text">${esc(s.prompt_text)}</div></div>` : ''}
    ${active ? `<div class="preset-progress"><div class="task-progress"><div class="task-progress-bar" style="width:${pct}%"></div></div>
      <div class="preset-progress-text">${esc(stTxt)}${s.error ? ' · ' + esc(s.error) : ''}</div></div>` : ''}
    ${(!active && s.error) ? `<div class="preset-error">注意：${esc(s.error)}</div>` : ''}
    ${!active ? `<div class="preset-summary-line">${esc(stTxt)} · 按专题分从高到低排序；点击卡片查看完整评审报告</div>` : ''}
    ${results.length ? `<div class="grid preset-result-grid" id="presetResultGrid">${results.map(r => presetResultCardHtml(r)).join('')}</div>`
      : (active ? `<div class="grid">${skeletonHtml(4)}</div><div class="hint muted small" style="margin-top:8px">模型正在逐张评审（约 5–12 秒/张），结果会实时出现…</div>`
        : `<div class="preset-empty-sub" style="padding:30px 0">这次评审没有可用结果（可能全部失败或被取消）。</div>`)}`;
  const grid = $('#presetResultGrid');
  if (grid) bindCards(grid, results.map(r => r.asset_id));
  const cb = $('#presetCancelJobBtn');
  if (cb) cb.onclick = async () => {
    cb.disabled = true; cb.textContent = '取消中…';
    try {
      await api('/api/preset/sessions/' + s.id + '/cancel', { method: 'POST' });
      toast('已请求取消，当前这张处理完后停止');
      loadPresetSessionDetail(s.id); loadJobs();
    } catch (e) { toast(e.message, 'err'); cb.disabled = false; cb.textContent = '取消评审'; }
  };
  const rb = $('#presetRepeatBtn');
  if (rb) rb.onclick = async () => {
    const ids = (s.asset_ids || []).slice();
    if (!ids.length) { toast('这个评审集合里没有照片', 'err'); return; }
    try {
      const body = {
        preset_id: s.preset_id, name: s.preset_id === 'custom' ? (s.name || '自定义标准') : '',
        prompt: s.prompt_text || '', asset_ids: ids,
      };
      const r = await api('/api/preset/sessions', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body), timeout: 20000,
      });
      toast('已按同样标准重新创建一次专题评审', 'ok');
      await loadPresetSessions(r.session.id);
      loadJobs(); refreshStatus();
    } catch (e) { toast(e.message, 'err'); }
  };
}

function presetResultCardHtml(r) {
  const res = r.preset_result || {};
  const verdict = r.preset_verdict || res.verdict || '';
  const sc = r.preset_score != null ? r.preset_score : (res.overall_score || 0);
  return `<div class="card preset-result-card" data-open="${esc(r.asset_id)}">
    <div class="thumb-wrap"><img class="thumb" loading="lazy" src="/api/asset/${esc(r.asset_id)}/thumb?size=320" alt="" onerror="imgFallback(this)">
      <div class="preset-score-badge pv-${esc(verdict)}">${esc(sc)}分 · ${esc(verdict)}</div>
    </div>
    <div class="body">
      <div class="c-title" title="${esc(r.filename)}">${esc(r.scene || r.filename || '')}</div>
      <div class="c-file">${esc(r.filename || '')}</div>
      <div class="c-desc">${esc(res.summary || '')}</div>
    </div>
  </div>`;
}

function presetResultsDrawerHtml(list) {
  if (!list || !list.length) return '';
  const blocks = list.map(r => {
    const res = r.result || {};
    const time = r.evaluated_at ? new Date(r.evaluated_at * 1000).toLocaleString('zh-CN', { hour12: false }) : '';
    const strengths = (res.strengths || []).map(s => `<span class="q-good">＋ ${esc(s)}</span>`).join('');
    const weaknesses = (res.weaknesses || []).map(s => `<span class="q-bad">－ ${esc(s)}</span>`).join('');
    return `<div class="preset-report drawer-preset-report">
      <div class="preset-report-head">
        <b>${esc(r.preset_name || '专题评审')}</b>
        <span class="preset-verdict pv-${esc(r.verdict || res.verdict || '')}">${esc(r.verdict || res.verdict || '')}</span>
        <span class="preset-score-big">${esc(r.score != null ? r.score : res.overall_score)} 分</span>
        <span class="muted small">${esc(time)}</span>
      </div>
      ${r.session_name ? `<div class="muted small" style="margin-top:2px">集合：${esc(r.session_name)}</div>` : ''}
      ${r.prompt_text ? `<div class="preset-prompt-quote">标准：${esc(r.prompt_text)}</div>` : ''}
      ${res.summary ? `<div class="q-summary">${esc(res.summary)}</div>` : ''}
      ${presetDimensionBars(res)}
      ${(strengths || weaknesses) ? `<div class="q-tags">${strengths}${weaknesses}</div>` : ''}
      ${res.best_for ? `<div class="q-detail"><b>适合用途：</b>${esc(res.best_for)}</div>` : ''}
      ${res.suggestion ? `<div class="q-detail"><b>建议：</b>${esc(res.suggestion)}</div>` : ''}
    </div>`;
  }).join('');
  return `<div class="q-section" id="presetSection">
    <div class="d-label">AI 专题评审记录（${list.length}）</div>
    ${blocks}
  </div>`;
}

/* ---------------- 详情 ---------------- */
async function openDetail(id) {
  try {
    const a = await api('/api/asset/' + id);
    state.drawerAsset = a;
    $('#dTitle').textContent = a.filename;
    const objs = (a.objects || []).map(o => `<span class="tag brand">${esc(o)}</span>`).join('');
    const tags = (a.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join('');
    const rawNote = a.is_raw ? ' · 相机 RAW' : '';
    const takenTxt = a.taken_at ? new Date(Number(a.taken_at) * 1000).toLocaleString('zh-CN', { hour12: false }) : '-';
    const takenSrc = a.taken_src === 'exif' ? 'EXIF' : '文件时间';
    $('#drawerBody').innerHTML = `
      <img class="drawer-img" id="drawerImg" src="/api/asset/${a.asset_id}/thumb?size=1600" alt="" onerror="imgFallback(this)">
      <div class="d-hint-click">点击图片放大查看原图（可缩放 / 平移）</div>
      <div class="d-section">
        <div class="d-label">场景概括</div>
        <div class="d-text"><b>${esc(a.scene)}</b></div>
      </div>
      <div class="d-section">
        <div class="d-label">完整描述</div>
        <div class="d-text">${esc(a.description)}</div>
      </div>
      ${a.text_content ? `<div class="d-section"><div class="d-label">画面文字</div><div class="d-text">${esc(a.text_content)}</div></div>` : ''}
      <div class="d-section">
        <div class="d-label">物体 / 主体</div>
        <div class="d-chips">${objs || '<span class="muted small">无</span>'}</div>
      </div>
      <div class="d-section">
        <div class="d-label">检索标签</div>
        <div class="d-chips">${tags || '<span class="muted small">无</span>'}</div>
      </div>
      <div class="d-section">
        <div class="d-label">文件信息</div>
        <div class="d-file">
          ${esc(a.width)} × ${esc(a.height)} px${rawNote} · ${(a.size / 1024 / 1024).toFixed(1)} MB<br>
          拍摄时间 ${esc(takenTxt)}（${esc(takenSrc)}）<br>
          ${esc(a.path)}<br>
          模型 ${esc(a.model)} · 提示词 ${esc(a.prompt_version)} · 入库 ${esc((a.indexed_at || '').replace('T', ' '))}
        </div>
      </div>
      ${qualitySectionHtml(a)}
      ${presetResultsDrawerHtml(a.preset_results || [])}
      <div class="d-actions">
        <button class="btn primary" id="detailViewBtn">查看原图 / 放大</button>
        <button class="btn ghost" id="detailPresetBtn">🎯 专题评审此项</button>
        <button class="btn ghost" id="detailExportBtn">导出此项</button>
        <button class="btn ghost" id="detailEditBtn">编辑描述</button>
        <button class="btn ghost" id="detailReindexBtn">重新识别</button>
        <button class="btn ghost" id="detailRevealBtn">在文件夹中显示</button>
        <button class="btn ghost danger" id="detailDeleteBtn">从库中移除</button>
      </div>`;
    $('#drawerImg').onclick = () => openLightbox(a.asset_id);
    $('#detailViewBtn').onclick = () => openLightbox(a.asset_id);
    $('#detailPresetBtn').onclick = () => openPresetModal([a.asset_id]);
    $('#detailExportBtn').onclick = () => openExport([a.asset_id]);
    $('#detailEditBtn').onclick = () => renderEditForm(a);
    $('#detailReindexBtn').onclick = async () => {
      const b = $('#detailReindexBtn');
      b.disabled = true; b.textContent = '重新识别中…';
      try {
        await api('/api/asset/' + a.asset_id + '/reindex', { method: 'POST', timeout: 120000 });
        toast('重新识别完成，描述和标签已更新', 'ok');
        await openDetail(a.asset_id);
        loadAssets();
      } catch (e) {
        toast(e.message, 'err');
        b.disabled = false; b.textContent = '重新识别';
      }
    };
    $('#detailRevealBtn').onclick = async () => {
      try { await api('/api/reveal?asset_id=' + a.asset_id, { method: 'POST' }); } catch (e) { toast(e.message, 'err'); }
    };
    $('#detailDeleteBtn').onclick = () => openDelete([a.asset_id]);
    bindQualityButtons(a.asset_id);
    $('#drawer').classList.add('show');
    $('#drawerOverlay').classList.add('show');
    state.drawerOpenedAt = Date.now();
  } catch (e) { toast(e.message, 'err'); }
}

function renderEditForm(a) {
  const objs = (a.objects || []).join('、');
  const tags = (a.tags || []).join('、');
  $('#drawerBody').innerHTML = `
    <div class="d-edit">
      <label>场景概括</label>
      <input type="text" id="editScene" value="${esc(a.scene)}">
      <label>完整描述</label>
      <textarea id="editDesc">${esc(a.description)}</textarea>
      <label>画面文字（没有留空）</label>
      <input type="text" id="editText" value="${esc(a.text_content)}">
      <label>物体 / 主体（用顿号、逗号或换行分隔）</label>
      <input type="text" id="editObjects" value="${esc(objs)}">
      <label>检索标签（用顿号、逗号或换行分隔）</label>
      <input type="text" id="editTags" value="${esc(tags)}">
      <div class="d-actions">
        <button class="btn primary" id="editSaveBtn">保存修改</button>
        <button class="btn ghost" id="editCancelBtn">取消</button>
      </div>
      <div class="d-hint-click">保存后会重新计算检索向量，搜索立刻生效</div>
    </div>`;
  const splitList = (s) => s.split(/[、,，;；\n]+/).map(x => x.trim()).filter(Boolean);
  $('#editCancelBtn').onclick = () => openDetail(a.asset_id);
  $('#editSaveBtn').onclick = async () => {
    const btn = $('#editSaveBtn'); btn.disabled = true; btn.textContent = '保存中…';
    try {
      await api('/api/asset/' + a.asset_id, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          scene: $('#editScene').value,
          description: $('#editDesc').value,
          text_content: $('#editText').value,
          objects: splitList($('#editObjects').value),
          tags: splitList($('#editTags').value),
        }),
      });
      toast('已保存修改', 'ok');
      await openDetail(a.asset_id);
      loadAssets();
    } catch (e) {
      toast(e.message, 'err');
      btn.disabled = false; btn.textContent = '保存修改';
    }
  };
}

function closeDrawer() {
  $('#drawer').classList.remove('show');
  $('#drawerOverlay').classList.remove('show');
}

/* ---------------- 摄影师视角 · 质量评估展示 ---------------- */
const Q_DIM_NAMES = [
  ['focus', '对焦'], ['composition', '构图'], ['shot_scale', '景别'],
  ['subject', '主体'], ['exposure', '曝光'], ['color_light', '光影色彩'], ['aesthetic', '审美'],
];

function qualitySectionHtml(a) {
  const q = a.quality;
  if (!q) {
    return `<div class="q-section" id="qualitySection">
      <div class="q-head">
        <div class="q-grade q-none">?</div>
        <div class="q-title-wrap">
          <div class="q-title">摄影师视角 · 质量评估</div>
          <div class="q-sub">尚未评估</div>
        </div>
      </div>
      <div class="q-empty">还没有对这张图做质量评估。点击下方按钮立即评估（约 3–6 秒）：对焦/构图/景别/主体/曝光/审美 + RAW 隐藏信息判断是否可修。</div>
      <div class="d-actions"><button class="btn primary" id="qualityRunBtn">运行质量评估</button></div>
    </div>`;
  }
  const dims = Q_DIM_NAMES.map(([k, name]) => {
    const sc = Math.round(q.scores && q.scores[k] != null ? q.scores[k] : ((q.dimensions || {})[k] || {}).score || 0);
    return `<div class="q-dim"><span class="qd-name">${name}</span>
      <span class="qd-bar"><span class="qd-fill" style="width:${sc}%"></span></span>
      <span class="qd-score">${sc}</span></div>`;
  }).join('');
  const d = q.dimensions || {};
  const detailBits = [];
  if (d.focus) detailBits.push(`<b>对焦</b>：${esc(d.focus.status || '')}${d.focus.detail ? ' — ' + esc(d.focus.detail) : ''}`);
  if (d.composition) {
    const tiltTxt = d.composition.tilt || '';
    const straightTxt = d.composition.straight === false
      ? `不够端正（${tiltTxt || '倾斜'}）`
      : (tiltTxt && tiltTxt !== '端正' ? `端正（${tiltTxt}）` : '端正');
    detailBits.push(`<b>构图</b>：${esc(straightTxt)} · ${esc(d.composition.framing || '')}${d.composition.detail ? ' — ' + esc(d.composition.detail) : ''}`);
  }
  if (d.shot_scale) detailBits.push(`<b>景别</b>：${esc(d.shot_scale.type || '')}${d.shot_scale.detail ? ' — ' + esc(d.shot_scale.detail) : ''}`);
  if (d.subject) detailBits.push(`<b>主体</b>：${esc(d.subject.clarity || '')}${d.subject.detail ? ' — ' + esc(d.subject.detail) : ''}`);
  if (d.exposure) detailBits.push(`<b>曝光</b>：${esc(d.exposure.status || '')}${d.exposure.detail ? ' — ' + esc(d.exposure.detail) : ''}`);
  if (d.color_light && d.color_light.detail) detailBits.push(`<b>光影色彩</b>：${esc(d.color_light.detail)}`);
  if (d.aesthetic && d.aesthetic.detail) detailBits.push(`<b>审美</b>：${esc(d.aesthetic.detail)}`);

  const strengths = (q.strengths || []).map(s => `<span class="q-good">＋ ${esc(s)}</span>`).join('');
  const weaknesses = (q.weaknesses || []).map(s => `<span class="q-bad">－ ${esc(s)}</span>`).join('');
  const r = q.raw || {};
  const ex = q.exif || {};
  const rm = r.metrics || {};
  const params = [];
  if (ex.camera) params.push(ex.camera);
  if (ex.lens) params.push(ex.lens);
  if (ex.shutter) params.push(ex.shutter);
  if (ex.aperture) params.push(ex.aperture);
  if (ex.iso) params.push('ISO ' + ex.iso);
  if (ex.focal_length) params.push(ex.focal_length);
  if (ex.exposure_bias) params.push('曝光补偿 ' + ex.exposure_bias);
  let rawLines = '';
  if (params.length || r.is_raw !== undefined) {
    rawLines += `<div class="qr-line"><span>拍摄参数</span><b>${esc(params.join(' · ') || '无 EXIF 信息')}</b></div>`;
    if (r.is_raw) {
      const sensor = rm.sensor || {};
      rawLines += `<div class="qr-line"><span>RAW 原始数据</span><b>${sensor.width || '?'}×${sensor.height || '?'} · ${sensor.bit_depth_hint || '?'}bit · 动态范围约 ${rm.estimated_stops_span != null ? rm.estimated_stops_span + ' 档' : '-'}</b></div>`;
      rawLines += `<div class="qr-line"><span>高光裁切 / 暗部死黑</span><b>${rm.highlight_clip_pct != null ? rm.highlight_clip_pct + '%' : '-'} / ${rm.shadow_clip_pct != null ? rm.shadow_clip_pct + '%' : '-'}</b></div>`;
      rawLines += `<div class="qr-line"><span>高光可恢复区 / 暗部可提亮区</span><b>${rm.highlight_recoverable_pct != null ? rm.highlight_recoverable_pct + '%' : '-'} / ${rm.shadow_liftable_pct != null ? rm.shadow_liftable_pct + '%' : '-'}</b></div>`;
    }
    rawLines += `<div class="qr-line"><span>曝光判断</span><b>${esc(r.exposure_verdict || '-')}</b></div>`;
    if (r.exposure_reason) rawLines += `<div class="qr-line"><span>依据</span><b style="font-weight:400">${esc(r.exposure_reason)}</b></div>`;
    rawLines += `<div class="qr-line"><span>是否可修</span><b class="${r.repairable ? 'q-ok' : 'q-no'}">${r.repairable ? '✓ 可修（有后期空间）' : '✕ 不可修/后期空间有限'}</b></div>`;
    rawLines += `<div class="qr-line"><span>高光可拉回 / 暗部可提亮</span><b>${r.highlight_recoverable ? '可' : '较难'} / ${r.shadow_recoverable ? '可' : '较难'}</b></div>`;
    const s2 = r.straight ? (r.straight_text && r.straight_text !== '端正' ? `端正（${r.straight_text}）` : '端正')
      : `不够端正（${r.straight_text || '倾斜'}）`;
    rawLines += `<div class="qr-line"><span>拍得正不正</span><b>${esc(s2)}</b></div>`;
  }
  const obj = q.objective || {};
  const objLine = `客观指标：清晰度(拉普拉斯方差) ${obj.sharpness_lapvar != null ? obj.sharpness_lapvar : '-'} · 平均亮度 ${obj.mean_luma != null ? Math.round(obj.mean_luma * 100) + '%' : '-'} · 暗部 ${obj.dark_ratio != null ? Math.round(obj.dark_ratio * 100) + '%' : '-'} · 亮部过曝 ${obj.bright_ratio != null ? Math.round(obj.bright_ratio * 100) + '%' : '-'}`;
  const adj = (q.adjustments || []).length ? `<div class="q-detail">客观校正：${esc((q.adjustments || []).join('；'))}</div>` : '';

  return `<div class="q-section" id="qualitySection">
    <div class="q-head">
      <div class="q-grade q-${esc(q.grade)}">${esc(q.grade)}</div>
      <div class="q-title-wrap">
        <div class="q-title">摄影师视角 · 质量评估</div>
        <div class="q-sub">「${esc(q.strictness || '标准')}」尺度 · 综合 ${esc(q.overall_score)} 分 · ${esc((q.analyzed_at || '').replace('T', ' '))}</div>
      </div>
      <span class="q-verdict v-${esc(q.verdict)}">${esc(q.verdict)}</span>
    </div>
    ${q.summary ? `<div class="q-summary">${esc(q.summary)}</div>` : ''}
    <div class="q-dims">${dims}</div>
    <div class="q-detail">${detailBits.join('<br>')}</div>
    ${(strengths || weaknesses) ? `<div class="q-tags">${strengths}${weaknesses}</div>` : ''}
    <div class="q-detail" style="margin-top:10px"><b>分级理由：</b>${esc(q.verdict_reason || '')}</div>
    ${q.repair_suggestion ? `<div class="q-detail"><b>后期/重拍建议：</b>${esc(q.repair_suggestion)}</div>` : ''}
    <div class="q-raw-box">
      <div class="qr-title">📷 RAW 隐藏信息与后期空间</div>
      ${rawLines || '<div class="muted small">无拍摄参数</div>'}
    </div>
    <div class="q-detail">${esc(objLine)}</div>
    ${adj}
    <div class="d-actions">
      <button class="btn ghost" id="qualityRunBtn">重新评估质量</button>
    </div>
  </div>`;
}

function bindQualityButtons(assetId) {
  const btn = $('#qualityRunBtn');
  if (!btn) return;
  btn.onclick = async () => {
    btn.disabled = true; btn.textContent = '质量评估中…（约 3–6 秒）';
    try {
      await api('/api/asset/' + assetId + '/quality', { method: 'POST', timeout: 180000 });
      toast('质量评估完成', 'ok');
      await openDetail(assetId);
      loadAssets();
      refreshStatus();
    } catch (e) {
      toast(e.message, 'err');
      btn.disabled = false; btn.textContent = '重新评估质量';
    }
  };
}

/* ---------------- 原图灯箱（缩放/平移） ---------------- */
function openLightbox(id) {
  let ids = state.currentList.slice();
  if (!ids.includes(id)) {
    const gridIds = Array.from(document.querySelectorAll('.card')).map(c => c.dataset.open).filter(Boolean);
    ids = gridIds.length ? gridIds : [id];
  }
  state.lb.ids = ids.length ? ids : [id];
  state.lb.index = Math.max(0, state.lb.ids.indexOf(id));
  $('#lightbox').classList.add('show');
  loadLightboxAsset();
}

function closeLightbox() {
  $('#lightbox').classList.remove('show');
  state.lb.dragging = false;
  $('#lbStage').classList.remove('dragging');
}

function loadLightboxAsset() {
  const lb = state.lb;
  const id = lb.ids[lb.index];
  if (!id) return;
  $('#lbTitle').textContent = '';
  $('#lbCounter').textContent = `${lb.index + 1} / ${lb.ids.length}`;
  $('#lbPrev').disabled = lb.index <= 0;
  $('#lbNext').disabled = lb.index >= lb.ids.length - 1;
  const img = $('#lbImg');
  img.classList.add('loading');
  img.src = '';
  $('#lbLoading').style.display = '';
  $('#lbLoading').textContent = '正在加载原图…';
  api('/api/asset/' + id).then(a => {
    if (lb.ids[lb.index] === id) $('#lbTitle').textContent = `${a.filename} · ${a.width}×${a.height}${a.is_raw ? ' · RAW' : ''}`;
  }).catch(() => {});
  img.onload = () => {
    const stage = $('#lbStage');
    const sw = stage.clientWidth || window.innerWidth;
    const sh = stage.clientHeight || (window.innerHeight - 110);
    const nw = img.naturalWidth, nh = img.naturalHeight;
    lb.fitScale = Math.min(sw * 0.96 / nw, sh * 0.96 / nh, 1);
    lb.scale = lb.fitScale;
    lb.tx = 0; lb.ty = 0;
    img.classList.remove('loading');
    $('#lbLoading').style.display = 'none';
    applyLbTransform();
  };
  img.onerror = () => {
    $('#lbLoading').style.display = '';
    $('#lbLoading').textContent = '原图加载失败（文件可能已不存在）';
  };
  img.src = '/api/asset/' + id + '/file';
}

function lbMinScale() { return Math.max(0.01, state.lb.fitScale * 0.5); }
function lbMaxScale() { return Math.max(4, state.lb.fitScale * 12); }

function applyLbTransform() {
  const lb = state.lb;
  const img = $('#lbImg');
  img.style.transform = `translate(${lb.tx}px, ${lb.ty}px) scale(${lb.scale})`;
  $('#lbZoomPct').textContent = Math.round(lb.scale * 100) + '%';
}

function lbFit() {
  const lb = state.lb;
  lb.scale = lb.fitScale; lb.tx = 0; lb.ty = 0;
  applyLbTransform();
}

function lbZoomAt(factor, clientX, clientY) {
  const lb = state.lb;
  const stage = $('#lbStage');
  const rect = stage.getBoundingClientRect();
  const cx = clientX !== undefined ? clientX - rect.left - rect.width / 2 : 0;
  const cy = clientY !== undefined ? clientY - rect.top - rect.height / 2 : 0;
  const old = lb.scale;
  const next = Math.min(lbMaxScale(), Math.max(lbMinScale(), old * factor));
  const k = next / old;
  lb.tx = cx - (cx - lb.tx) * k;
  lb.ty = cy - (cy - lb.ty) * k;
  lb.scale = next;
  applyLbTransform();
}

function lbActual() {
  const lb = state.lb;
  lb.scale = 1; lb.tx = 0; lb.ty = 0;
  applyLbTransform();
}

function initLightboxEvents() {
  const stage = $('#lbStage');
  stage.addEventListener('wheel', (e) => {
    e.preventDefault();
    lbZoomAt(e.deltaY < 0 ? 1.18 : 1 / 1.18, e.clientX, e.clientY);
  }, { passive: false });
  stage.addEventListener('dblclick', () => {
    const lb = state.lb;
    if (Math.abs(lb.scale - lb.fitScale) < lb.fitScale * 0.05) lbActual(); else lbFit();
  });
  stage.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    const lb = state.lb;
    lb.dragging = true; lb.startX = e.clientX; lb.startY = e.clientY;
    lb.origTx = lb.tx; lb.origTy = lb.ty;
    stage.classList.add('dragging');
    e.preventDefault();
  });
  window.addEventListener('mousemove', (e) => {
    const lb = state.lb;
    if (!lb.dragging) return;
    lb.tx = lb.origTx + (e.clientX - lb.startX);
    lb.ty = lb.origTy + (e.clientY - lb.startY);
    applyLbTransform();
  });
  window.addEventListener('mouseup', () => {
    const lb = state.lb;
    if (lb.dragging) { lb.dragging = false; stage.classList.remove('dragging'); }
  });
  $('#lbClose').addEventListener('click', closeLightbox);
  $('#lbZoomIn').addEventListener('click', () => lbZoomAt(1.25));
  $('#lbZoomOut').addEventListener('click', () => lbZoomAt(1 / 1.25));
  $('#lbFit').addEventListener('click', lbFit);
  $('#lbActual').addEventListener('click', lbActual);
  $('#lbPrev').addEventListener('click', () => {
    if (state.lb.index > 0) { state.lb.index -= 1; loadLightboxAsset(); }
  });
  $('#lbNext').addEventListener('click', () => {
    if (state.lb.index < state.lb.ids.length - 1) { state.lb.index += 1; loadLightboxAsset(); }
  });
}

/* ---------------- 删除 ---------------- */
function openDelete(ids) {
  state.deleteIds = ids.slice();
  $('#delTitle').textContent = `删除照片`;
  $('#delDesc').textContent = `确定删除所选的 ${ids.length} 张照片吗？默认只从图库中移除索引与缩略图缓存，不会删除你的原始照片文件。`;
  $('#deleteSource').checked = false;
  $('#delWarn').style.display = 'none';
  const btn = $('#deleteGo');
  btn.disabled = false;
  btn.textContent = '确认删除';
  $('#deleteOverlay').classList.add('show');
}
function closeDelete() { $('#deleteOverlay').classList.remove('show'); }

async function doDelete() {
  if (!state.deleteIds.length) return;
  const btn = $('#deleteGo'); btn.disabled = true; btn.textContent = '删除中…';
  try {
    const r = await api('/api/assets/delete', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ asset_ids: state.deleteIds, delete_source: $('#deleteSource').checked }),
    });
    closeDelete();
    state.selection.clear();
    if (state.drawerAsset && state.deleteIds.includes(state.drawerAsset.asset_id)) closeDrawer();
    state.deleteIds = [];
    toast(`已删除 ${r.deleted} 张` + (r.files_deleted ? `，同时删除原文件 ${r.files_deleted} 个` : '（原文件未动）'), 'ok');
    await loadAssets();
    refreshStatus();
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    btn.disabled = false;
    btn.textContent = '确认删除';
  }
}

/* ---------------- 文件夹浏览器（含图片缩略图 / 快捷方式 / 收藏） ---------------- */
function openFolderPicker(targetInputId, title) {
  state.folder.target = targetInputId;
  state.folder.title = title || '选择文件夹 / 图片';
  $('#folderTitle').textContent = state.folder.title;
  $('#folderOverlay').classList.add('show');
  const cur = $(targetInputId).value.trim().replace(/^"|"$/g, '');
  let startPath = cur;
  let pendingFile = null;
  if (cur && (isRawName(cur) || /\.(jpe?g|png|webp|bmp)$/i.test(cur))) {
    pendingFile = cur;
    startPath = cur.replace(/[\\/][^\\/]+$/, '');
  }
  state.folder.pendingFile = pendingFile;
  state.folder.selectedFile = pendingFile;
  browseFolder(startPath || '');
}

async function browseFolder(path) {
  state.folder.selectedFile = null;
  const list = $('#folderList');
  list.innerHTML = '<div class="folder-empty">读取中…</div>';
  $('#folderConfirm').disabled = true;
  try {
    const d = await api('/api/browse?path=' + encodeURIComponent(path || ''));
    const f = state.folder;
    f.data = d;
    f.path = d.path;
    f.parent = d.parent;
    f.isRoot = d.is_root;
    $('#folderPath').value = d.path;
    $('#folderUp').disabled = !d.path;
    renderFolderExtras(d);
    renderFolderList(d);
    // 如果是带着文件路径打开的浏览器，尽量在列表里预选该文件
    if (f.pendingFile) {
      const target = f.pendingFile;
      f.pendingFile = null;
      const norm = (s) => String(s || '').replace(/\//g, '\\').toLowerCase();
      const hit = (d.files || []).find(x => norm(x.path) === norm(target));
      if (hit) {
        f.selectedFile = hit.path;
        const el = Array.from(list.querySelectorAll('.file-card')).find(x => norm(x.dataset.file) === norm(hit.path));
        if (el) { el.classList.add('sel'); el.scrollIntoView({ block: 'nearest' }); }
      }
    }
    updateFolderFooter();
  } catch (e) {
    list.innerHTML = `<div class="folder-empty">${esc(e.message)}</div>`;
    $('#folderInfo').textContent = '';
    $('#folderConfirm').disabled = true;
  }
}

function renderFolderExtras(d) {
  const sc = $('#folderShortcuts');
  const sys = (d.shortcuts || []).map(s => `<button class="drive-chip" data-path="${esc(s.path)}">${esc(s.name)}</button>`).join('');
  const favs = (d.favorites || []).map(p => {
    const name = p.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || p;
    return `<button class="drive-chip fav" data-path="${esc(p)}" title="${esc(p)}">★ ${esc(name)}</button>`;
  }).join('');
  sc.innerHTML = `<span class="sc-label">快捷</span>${sys}${favs}`;
  sc.querySelectorAll('.drive-chip').forEach(b => b.addEventListener('click', () => browseFolder(b.dataset.path)));
  const dr = $('#folderDrives');
  const drives = (d.drives || []).map(x => `<button class="drive-chip" data-path="${esc(x.path)}">${esc(x.name)}</button>`).join('');
  dr.innerHTML = `<span class="sc-label">磁盘</span>${drives}`;
  dr.querySelectorAll('.drive-chip').forEach(b => b.addEventListener('click', () => browseFolder(b.dataset.path)));
  const isFav = d.path && (d.favorites || []).includes(d.path);
  const fb = $('#folderFavBtn');
  fb.textContent = isFav ? '★ 已固定（点击取消）' : '★ 固定此目录';
  fb.disabled = !d.path;
}

function renderFolderList(d) {
  const list = $('#folderList');
  const dirs = d.dirs || [];
  const files = d.files || [];
  let html = '';
  if (dirs.length) {
    html += `<div class="folder-section-title">子文件夹</div>`;
    html += dirs.map(x => `<div class="folder-item" data-nav="${esc(x.path)}">
      <span class="f-ico">${d.is_root ? '💽' : '📁'}</span><span class="f-name" title="${esc(x.path)}">${esc(x.name)}</span><span class="muted small">›</span>
    </div>`).join('');
  }
  if (!d.is_root) {
    if (files.length) {
      const total = d.files_total || files.length;
      html += `<div class="folder-section-title">图片文件（共 ${total} 张${d.raw_images ? `，其中 RAW ${d.raw_images} 张` : ''}${total > files.length ? `，显示前 ${files.length} 张` : ''}）</div>`;
      html += `<div class="file-grid">` + files.map(f => `<div class="file-card" data-file="${esc(f.path)}" title="${esc(f.name)}">
        ${f.is_raw || isRawName(f.name) ? '<span class="fc-badge">RAW</span>' : ''}
        <img class="fc-thumb" loading="lazy" src="/api/browse-thumb?path=${encodeURIComponent(f.path)}&size=240" alt="" onerror="imgFallback(this)">
        <div class="fc-name">${esc(f.name)}</div>
      </div>`).join('') + `</div>`;
    } else if (!dirs.length) {
      html = `<div class="folder-empty">这个文件夹里没有子文件夹，也没有支持的图片</div>`;
    }
  }
  if (!html) html = `<div class="folder-empty">此目录没有可显示的内容</div>`;
  list.innerHTML = html;
  list.querySelectorAll('.folder-item').forEach(el => {
    el.addEventListener('click', () => browseFolder(el.dataset.nav));
  });
  list.querySelectorAll('.file-card').forEach(el => {
    el.addEventListener('click', () => {
      state.folder.selectedFile = el.dataset.file;
      list.querySelectorAll('.file-card').forEach(x => x.classList.remove('sel'));
      el.classList.add('sel');
      updateFolderFooter();
    });
    el.addEventListener('dblclick', () => {
      state.folder.selectedFile = el.dataset.file;
      confirmFolder();
    });
  });
}

function updateFolderFooter() {
  const f = state.folder;
  const d = f.data;
  if (f.selectedFile) {
    const name = f.selectedFile.split(/[\\/]/).pop();
    $('#folderInfo').textContent = `已选图片：${name}`;
    $('#folderConfirm').textContent = '选择此图片';
    $('#folderConfirm').disabled = false;
    return;
  }
  $('#folderConfirm').textContent = '选择此文件夹';
  if (!d) { $('#folderInfo').textContent = ''; $('#folderConfirm').disabled = true; return; }
  if (d.is_root) {
    $('#folderInfo').textContent = '请选择磁盘 / 快捷方式，或直接输入路径';
    $('#folderConfirm').disabled = true;
    return;
  }
  $('#folderInfo').textContent = `当前目录含 ${d.images} 张图片` + (d.raw_images ? `（其中 RAW ${d.raw_images} 张）` : '');
  $('#folderConfirm').disabled = false;
}

function closeFolderPicker() { $('#folderOverlay').classList.remove('show'); }

function confirmFolder() {
  const f = state.folder;
  let p = f.selectedFile || f.path;
  if (!p) { toast('请选择一个文件夹或图片', 'err'); return; }
  if (f.target) {
    const el = $(f.target);
    if (el) { el.value = p; el.dispatchEvent(new Event('input', { bubbles: true })); }
  }
  closeFolderPicker();
}

async function toggleFolderFav() {
  const p = state.folder.path;
  if (!p) return;
  const d = state.folder.data || {};
  const isFav = (d.favorites || []).includes(p);
  try {
    await api('/api/favorites', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: p, action: isFav ? 'remove' : 'add' }),
    });
    toast(isFav ? '已取消固定该目录' : '已固定到快捷方式', 'ok');
    await browseFolder(p);
  } catch (e) { toast(e.message, 'err'); }
}

/* ---------------- 导入队列 ---------------- */
async function startImport() {
  const dir = $('#importDir').value.trim();
  if (!dir) { toast('请先选择或填写照片文件夹 / 图片路径', 'err'); return; }
  const btn = $('#startImportBtn');
  btn.disabled = true; btn.textContent = '正在添加…';
  try {
    await api('/api/import', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dir, skip_existing: $('#skipExisting').checked }),
    });
    toast('已加入导入队列，可继续添加下一个文件夹/图片', 'ok');
    state.settings.last_import_dir = dir;
    loadJobs();
    refreshStatus();
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    btn.disabled = false; btn.textContent = '添加导入任务';
  }
}

const JOB_STATUS_TEXT = { queued: '排队中', running: '进行中', done: '已完成', cancelled: '已取消', error: '出错' };

function taskCardHtml(j) {
  const st = j.status || 'queued';
  const active = st === 'queued' || st === 'running';
  const pct = st === 'queued' ? 0 : (j.total ? Math.round((j.done || 0) / j.total * 100)
    : (st === 'running' ? 2 : 100));
  let meta = '';
  if (st === 'queued') meta = '等待前面的任务完成后自动开始';
  else if (st === 'running') meta = `进度 ${j.done || 0}/${j.total || '?'}（${pct}%）` + (j.failed ? ` · 失败 ${j.failed}` : '') + (j.skipped ? ` · 跳过 ${j.skipped}` : '') + (j.current ? ` · 当前：${j.current}` : '');
  else meta = `${j.done || 0}/${j.total || 0} 张` + (j.skipped ? ` · 跳过 ${j.skipped}` : '') + (j.failed ? ` · 失败 ${j.failed}` : '');
  const logs = (j.logs || []);
  const logHtml = logs.length ? `<details class="task-log" ${st === 'running' || st === 'error' ? 'open' : ''}>
      <summary>查看日志（${logs.length} 行）</summary><pre style="margin:4px 0 0;white-space:pre-wrap;font-family:inherit">${esc(logs.join('\n'))}</pre></details>` : '';
  const actions = active
    ? `<button class="btn ghost sm danger" data-cancel="${esc(j.id)}">取消</button>`
    : `<button class="btn ghost sm" data-deljob="${esc(j.id)}" title="移出任务列表">✕</button>`;
  return `<div class="task-card ${st}" data-job="${esc(j.id)}">
    <div class="task-head">
      <span class="task-status ts-${st}">${JOB_STATUS_TEXT[st] || st}</span>
      <span class="task-dir" title="${esc(j.dir)}">${esc(j.dir)}</span>
      <span class="task-actions">${actions}</span>
    </div>
    <div class="task-meta">${esc(meta)}</div>
    <div class="task-progress"><div class="task-progress-bar" style="width:${pct}%"></div></div>
    ${logHtml}
  </div>`;
}

async function loadJobs() {
  if (state._loadingJobs) return;
  state._loadingJobs = true;
  try {
    const d = await api('/api/jobs?limit=30', { timeout: 8000 });
    const jobs = d.jobs || [];
    state.jobs = jobs;
    let newlyDone = false, activeCount = 0;
    jobs.forEach(j => {
      const prev = state.jobStatusMap[j.id];
      if (prev && prev !== j.status) {
        if (j.status === 'done') {
          if (j.kind === 'quality') {
            toast(`质量评估完成：共 ${j.total || 0} 张，失败 ${j.failed || 0} 张`, j.failed ? '' : 'ok');
            newlyDone = true;
          } else if (j.kind === 'preset') {
            toast(`专题评审完成：共 ${j.total || 0} 张` + (j.failed ? `，失败 ${j.failed} 张` : ''), j.failed ? '' : 'ok');
            newlyDone = true;
            if (state.view === 'preset') loadPresetSessionDetail(state.presetCurrent, true);
          } else {
            const newly = Math.max(0, (j.done || 0) - (j.skipped || 0));
            let msg;
            if (newly === 0 && (j.skipped || 0) > 0) msg = `导入完成：跳过 ${j.skipped} 张（均已入库），无新增`;
            else msg = `导入完成：新入库 ${newly} 张` + ((j.skipped || 0) ? `，跳过 ${j.skipped} 张` : '') + (j.failed ? `，失败 ${j.failed} 张` : '');
            toast(msg, j.failed ? '' : 'ok');
            newlyDone = true;
          }
        } else if (j.status === 'error') {
          const kname = j.kind === 'quality' ? '质量评估任务' : (j.kind === 'preset' ? '专题评审任务' : '导入任务');
          toast(kname + '出错：' + j.dir, 'err');
          if (j.kind === 'preset' && state.view === 'preset') loadPresetSessionDetail(state.presetCurrent, true);
        } else if (j.status === 'cancelled') {
          toast(j.kind === 'quality' ? '质量评估任务已取消' : (j.kind === 'preset' ? '专题评审已取消' : '导入任务已取消'));
          if (j.kind === 'preset' && state.view === 'preset') loadPresetSessionDetail(state.presetCurrent, true);
        }
      }
      state.jobStatusMap[j.id] = j.status;
      if (j.status === 'queued' || j.status === 'running') activeCount++;
    });
    state.jobsActive = activeCount > 0;
    renderJobs();
    const activePreset = jobs.filter(j => j.kind === 'preset' && (j.status === 'queued' || j.status === 'running')).length;
    const pbadge = $('#navPresetBadge');
    if (pbadge) {
      if (activePreset > 0) { pbadge.style.display = ''; pbadge.textContent = activePreset + ' 进行中'; }
      else pbadge.style.display = 'none';
    }
    const badge = $('#navTasks');
    if (activeCount > 0) { badge.style.display = ''; badge.textContent = activeCount + ' 队列'; }
    else badge.style.display = 'none';
    if (newlyDone) {
      refreshStatus();
      if (state.view === 'library') loadAssets();
    }
    if (state.jobsTimer) { clearTimeout(state.jobsTimer); state.jobsTimer = null; }
    if (state.jobsActive) state.jobsTimer = setTimeout(() => loadJobs(), 1000);
  } catch (e) {
    if (state.jobsTimer) { clearTimeout(state.jobsTimer); state.jobsTimer = null; }
  } finally {
    state._loadingJobs = false;
  }
}

function renderJobs() {
  const box = $('#taskList');
  const jobs = state.jobs || [];
  $('#taskCount').textContent = jobs.length;
  if (!jobs.length) { box.innerHTML = '<div class="muted small">暂无任务</div>'; return; }
  box.innerHTML = jobs.map(taskCardHtml).join('');
  box.querySelectorAll('[data-cancel]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await api('/api/jobs/' + b.dataset.cancel + '/cancel', { method: 'POST' }); toast('已请求取消任务'); loadJobs(); }
    catch (e) { toast(e.message, 'err'); b.disabled = false; }
  }));
  box.querySelectorAll('[data-deljob]').forEach(b => b.addEventListener('click', async () => {
    try { await api('/api/jobs/' + b.dataset.deljob, { method: 'DELETE' }); toast('已移出任务列表'); loadJobs(); }
    catch (e) { toast(e.message, 'err'); }
  }));
}

/* ---------------- 导出 ---------------- */
function openExport(ids) {
  state.exportIds = ids.slice();
  $('#exCount').textContent = ids.length + ' 张';
  if (!$('#exportDir').value && state.settings.last_export_dir) $('#exportDir').value = state.settings.last_export_dir;
  $('#exportResult').style.display = 'none';
  $('#exportGo').disabled = false;
  $('#exportGo').textContent = '开始导出';
  $('#exportOverlay').classList.add('show');
}
function closeExport() { $('#exportOverlay').classList.remove('show'); }

async function doExport() {
  const ids = state.exportIds;
  if (!ids.length) { toast('请先选择图片', 'err'); return; }
  const fmt = (document.querySelector('input[name="format"]:checked') || {}).value || 'both';
  const targetDir = $('#exportDir').value.trim();
  const body = {
    asset_ids: ids,
    format: fmt,
    target_dir: targetDir || null,
    copy_files: $('#exportCopy').checked,
    include_descriptions: $('#exportDesc').checked,
  };
  const btn = $('#exportGo');
  btn.disabled = true; btn.textContent = '导出中…';
  try {
    const r = await api('/api/export', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (targetDir) state.settings.last_export_dir = targetDir;
    const box = $('#exportResult');
    box.style.display = '';
    const dirParent = r.dir.replace(/[\\/][^\\/]+$/, '');
    const dirName = r.dir.replace(/^.*[\\/]/, '');
    box.innerHTML = `✓ 已导出 <b>${r.count}</b> 张${r.copied ? `（复制原文件 ${r.copied} 个）` : ''}
      <div class="export-path"><span>${esc(dirParent)}\\</span><b>${esc(dirName)}</b></div>
      <div style="margin-top:8px"><button class="btn sm primary" id="openExportDirBtn">打开导出目录</button></div>`;
    $('#openExportDirBtn').onclick = () => api('/api/open-folder?path=' + encodeURIComponent(r.dir), { method: 'POST' })
      .catch(e => toast(e.message, 'err'));
    toast(`导出完成：${r.count} 张`, 'ok');
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    btn.disabled = false; btn.textContent = '再次导出';
  }
}

/* ---------------- 初始化设置（记住上次目录） ---------------- */
async function loadSettings() {
  try {
    const d = await api('/api/settings', { timeout: 8000 });
    state.settings = d.settings || {};
    if (!$('#importDir').value && state.settings.last_import_dir) $('#importDir').value = state.settings.last_import_dir;
    if (!$('#exportDir').value && state.settings.last_export_dir) $('#exportDir').value = state.settings.last_export_dir;
  } catch (e) { /* ignore */ }
}

/* ---------------- 事件绑定 ---------------- */
$$('.nav-item').forEach(b => b.addEventListener('click', () => switchView(b.dataset.view)));
$('#searchBtn').addEventListener('click', doSearch);
$('#searchInput').addEventListener('keydown', e => { if (e.key === 'Enter') doSearch(); });
$('#exampleChips').querySelectorAll('.chip').forEach(c => c.addEventListener('click', () => {
  $('#searchInput').value = c.dataset.q; doSearch();
}));
$('#selectAllBtn').addEventListener('click', async () => {
  const lib = state.library;
  const p = new URLSearchParams();
  p.set('quality', lib.quality);
  p.set('sort', lib.sort);
  if (lib.month) p.set('year_month', lib.month);
  if (lib.q) p.set('q', lib.q);
  try {
    const d = await api('/api/gallery/ids?' + p.toString(), { timeout: 15000 });
    const ids = d.ids || [];
    ids.forEach(id => state.selection.add(id));
    syncSelectionDom();
    updateToolbarButtons();
    toast(`已选中当前筛选条件下的 ${ids.length} 张照片`, 'ok');
  } catch (e) { toast(e.message, 'err'); }
});
$('#clearSelBtn').addEventListener('click', () => {
  state.selection.clear();
  syncSelectionDom();
  updateToolbarButtons();
});
$('#presetEvalBtn').addEventListener('click', () => openPresetModal(Array.from(state.selection)));
$('#sortSelect').addEventListener('change', e => {
  state.library.sort = e.target.value || 'taken_desc';
  loadAssets();
});
$('#presetRefreshBtn').addEventListener('click', () => loadPresetSessions());
$('#presetGoSelectBtn').addEventListener('click', () => switchView('library'));
$('#presetClose').addEventListener('click', closePresetModal);
$('#presetCancel').addEventListener('click', closePresetModal);
$('#presetStart').addEventListener('click', startPresetSession);
$('#presetOverlay').addEventListener('click', e => { if (e.target === $('#presetOverlay')) closePresetModal(); });
$$('#presetOverlay .preset-ex').forEach(b => b.addEventListener('click', () => {
  const ta = $('#presetCustomPrompt');
  ta.value = b.dataset.example || '';
  ta.focus();
}));
$('#exportSelBtn').addEventListener('click', () => openExport(Array.from(state.selection)));
$('#deleteSelBtn').addEventListener('click', () => openDelete(Array.from(state.selection)));
$('#deleteClose').addEventListener('click', closeDelete);
$('#deleteCancel').addEventListener('click', closeDelete);
$('#deleteGo').addEventListener('click', doDelete);
$('#deleteSource').addEventListener('change', e => {
  $('#delWarn').style.display = e.target.checked ? '' : 'none';
});
$('#exportClose').addEventListener('click', closeExport);
$('#exportCancel').addEventListener('click', closeExport);
$('#exportGo').addEventListener('click', doExport);
$('#pickExportDirBtn').addEventListener('click', () => openFolderPicker('#exportDir', '选择导出目录'));
$('#pickFolderBtn').addEventListener('click', () => openFolderPicker('#importDir', '选择照片文件夹 / 单张图片'));
$('#startImportBtn').addEventListener('click', startImport);
$('#goImportBtn').addEventListener('click', () => switchView('import'));
$('#drawerClose').addEventListener('click', closeDrawer);
$('#drawerOverlay').addEventListener('click', () => {
  if (Date.now() - (state.drawerOpenedAt || 0) < 350) return;
  closeDrawer();
});
$('#refreshStatusBtn').addEventListener('click', () => { refreshStatus(true); loadSystem(); });
$('#setupLater').addEventListener('click', closeSetupOverlay);
$('#setupStartBtn').addEventListener('click', startSetupTask);
$('#setupCancelBtn').addEventListener('click', async () => {
  try { await api('/api/setup/cancel', { method: 'POST' }); toast('已请求取消模型准备任务'); await loadSetupStatus(); }
  catch (e) { toast(e.message, 'err'); }
});
$('#openSetupBtn').addEventListener('click', () => openSetupOverlay());
$('#sideStatus').addEventListener('click', () => openSetupOverlay());
$('#sideStatus').style.cursor = 'pointer';
$('#sideStatus').title = '模型状态 / 模型准备向导';
$('#computeMode').addEventListener('change', async e => {
  const val = e.target.value;
  try {
    await api('/api/settings', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values: { compute_mode: val } }),
    });
    toast('运行模式已保存，重启应用后生效（模型与提示词不变，识别质量不受影响）', 'ok', 5200);
    loadSystem();
  } catch (err) { toast(err.message, 'err'); }
});
$('#retryConnBtn').addEventListener('click', () => refreshStatus(true));
$('#qualityFilter').addEventListener('change', e => {
  state.qualityFilter = e.target.value || 'all';
  state.library.quality = state.qualityFilter;
  loadAssets();
});
$('#qualityStrictness').addEventListener('change', async e => {
  const val = e.target.value;
  try {
    await api('/api/settings', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values: { quality_strictness: val } }),
    });
    toast(`评判松紧尺度已设为「${val}」；已评测的旧结果仍按原尺度，点「全部重新评估」可按新尺度重算`, 'ok', 5200);
    refreshStatus(true);
  } catch (err) { toast(err.message, 'err'); }
});
$('#backfillQualityBtn').addEventListener('click', async () => {
  try {
    await api('/api/quality/backfill', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) });
    toast('已加入质量评估任务队列（评估全部未评测图片）', 'ok');
    switchView('import');
    loadJobs();
  } catch (e) { toast(e.message, 'err'); }
});
$('#recheckAllQualityBtn').addEventListener('click', async () => {
  try {
    await api('/api/quality/backfill', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ force: true }) });
    toast('已加入质量评估任务队列（按当前尺度全部重新评估）', 'ok');
    switchView('import');
    loadJobs();
  } catch (e) { toast(e.message, 'err'); }
});
$('#refreshQualityBtn').addEventListener('click', () => refreshStatus(true));
$('#openDataBtn').addEventListener('click', () => api('/api/open-folder?which=data', { method: 'POST' }).catch(e => toast(e.message, 'err')));
$('#openExportBtn').addEventListener('click', () => api('/api/open-folder?which=exports', { method: 'POST' }).catch(e => toast(e.message, 'err')));

/* 文件夹浏览器事件 */
$('#folderClose').addEventListener('click', closeFolderPicker);
$('#folderCancel').addEventListener('click', closeFolderPicker);
$('#folderConfirm').addEventListener('click', confirmFolder);
$('#folderUp').addEventListener('click', () => { if (state.folder.parent) browseFolder(state.folder.parent); });
$('#folderGo').addEventListener('click', () => browseFolder($('#folderPath').value.trim()));
$('#folderPath').addEventListener('keydown', e => { if (e.key === 'Enter') browseFolder($('#folderPath').value.trim()); });
$('#folderFavBtn').addEventListener('click', toggleFolderFav);

/* 键盘快捷键 */
document.addEventListener('keydown', e => {
  if ($('#lightbox').classList.contains('show')) {
    if (e.key === 'Escape') { closeLightbox(); e.preventDefault(); return; }
    if (e.key === 'ArrowLeft' && state.lb.index > 0) { state.lb.index -= 1; loadLightboxAsset(); e.preventDefault(); return; }
    if (e.key === 'ArrowRight' && state.lb.index < state.lb.ids.length - 1) { state.lb.index += 1; loadLightboxAsset(); e.preventDefault(); return; }
    if (e.key === '+' || e.key === '=') { lbZoomAt(1.25); e.preventDefault(); return; }
    if (e.key === '-') { lbZoomAt(1 / 1.25); e.preventDefault(); return; }
    if (e.key === '0') { lbFit(); e.preventDefault(); return; }
    if (e.key === '1') { lbActual(); e.preventDefault(); return; }
    return;
  }
  if (e.key === 'Escape') {
    if ($('#presetOverlay').classList.contains('show')) closePresetModal();
    else if ($('#folderOverlay').classList.contains('show')) closeFolderPicker();
    else if ($('#exportOverlay').classList.contains('show')) closeExport();
    else if ($('#deleteOverlay').classList.contains('show')) closeDelete();
    else if ($('#drawer').classList.contains('show')) {
      if ($('#editSaveBtn') && state.drawerAsset) { openDetail(state.drawerAsset.asset_id); }
      else closeDrawer();
    }
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault(); switchView('search');
  }
});

/* ---------------- 启动 ---------------- */
(function init() {
  initLightboxEvents();
  initLibraryEvents();
  let saved = null;
  try { saved = localStorage.getItem('ms_view'); } catch (e) { /* ignore */ }
  switchView(saved && ['search', 'library', 'import', 'preset', 'settings'].includes(saved) ? saved : 'library');
  loadSettings();
  ensurePresetsLoaded().catch(() => {});
  refreshStatus(true);
  loadJobs();
})();
