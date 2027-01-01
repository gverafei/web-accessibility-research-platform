const PLATFORM_ORIGIN = new URL((globalThis.PLATFORM || 'http://localhost')).origin;
const API = `${PLATFORM_ORIGIN}/api/browser-extension`;
const TERMINAL = ['accepted', 'completed_with_warnings', 'failed', 'stopped'];
const $ = id => document.getElementById(id);

const copy = {
  es: {tagline: 'Harness de accesibilidad web', settings: 'Configuración',
    project: 'Proyecto', projectHelp: 'Aquí se guardan la evaluación y la remediación.', chooseProject: 'Elige un proyecto',
    storedIn: 'Se guardará en el proyecto', noProject: 'Elige el proyecto donde se guardará.', change: 'Cambiar', choose: 'Elegir',
    language: 'Idioma', theme: 'Tema', themeLight: 'Claro', themeDark: 'Oscuro', themeSystem: 'Sistema',
    currentPage: 'Página actual', modelStrategy: 'Modelo de remediación', policy: 'Política de remediación', options: 'Opciones',
    useRag: 'Usar RAG-ACT', reuseResults: 'Usar resultados guardados', create: 'Iniciar remediación',
    captureScope: 'La plataforma adquiere esta URL por su cuenta; no captura tu sesión ni lo que ves en la pestaña.',
    anotherPage: 'Nueva remediación', returnOriginal: 'Volver al sitio original',
    applied: 'La versión remediada se aplicó en esta pestaña.', selectedConfiguration: 'Configuración utilizada', yes: 'Sí', no: 'No',
    resultScores: 'Mediciones de accesibilidad', measure: 'Medida', original: 'Original', final: 'Remediada', target: 'Objetivo',
    axeIssues: 'Instancias Axe', ibmViolations: 'Violaciones IBM', ibmStatus: 'Estado IBM', viewReport: 'Ver reporte completo ↗',
    unsupported: 'Esta página no se puede remediar', unsupportedHelp: 'Abre un sitio con dirección http:// o https:// y vuelve a pulsar el icono.',
    requestFailed: 'No fue posible iniciar la remediación', retrying: 'Reintentando…',
    unreachable: `No se pudo conectar con A11yResearch en ${new URL(globalThis.PLATFORM || 'http://localhost').host}. Reintentando…`,
    notReady: missing => `La plataforma aún no está lista: falta ${missing}.`,
    stages: {queued: 'En cola', acquire: 'Adquirir', transform: 'Transformar', prompt: 'Prompt', generate: 'Generar', evaluate: 'Evaluar',
      complete: 'Completada', accepted: 'Aceptada', completed_with_warnings: 'Completada con advertencias', stopped: 'Detenida', failed: 'Error'}},
  en: {tagline: 'A11yResearch', settings: 'Settings',
    project: 'Project', projectHelp: 'The evaluation and the remediation are stored here.', chooseProject: 'Choose a project',
    storedIn: 'It will be stored in the project', noProject: 'Choose the project where it will be stored.', change: 'Change', choose: 'Choose',
    language: 'Language', theme: 'Theme', themeLight: 'Light', themeDark: 'Dark', themeSystem: 'System',
    currentPage: 'Current page', modelStrategy: 'Remediation model', policy: 'Remediation policy', options: 'Options',
    useRag: 'Use RAG-ACT', reuseResults: 'Use stored results', create: 'Start remediation',
    captureScope: 'The platform acquires this URL by itself; it does not capture your session or what the tab shows.',
    anotherPage: 'New remediation', returnOriginal: 'Return to original website',
    applied: 'The remediated version was applied to this tab.', selectedConfiguration: 'Configuration used', yes: 'Yes', no: 'No',
    resultScores: 'Accessibility measurements', measure: 'Measure', original: 'Original', final: 'Remediated', target: 'Target',
    axeIssues: 'Axe instances', ibmViolations: 'IBM violations', ibmStatus: 'IBM status', viewReport: 'View full report ↗',
    unsupported: 'This page cannot be remediated', unsupportedHelp: 'Open a website with an http:// or https:// address and click the icon again.',
    requestFailed: 'The remediation could not be started', retrying: 'Retrying…',
    unreachable: `Could not reach A11yResearch at ${new URL(globalThis.PLATFORM || 'http://localhost').host}. Retrying…`,
    notReady: missing => `The platform is not ready yet: missing ${missing}.`,
    stages: {queued: 'Queued', acquire: 'Acquire', transform: 'Transform', prompt: 'Prompt', generate: 'Generate', evaluate: 'Evaluate',
      complete: 'Complete', accepted: 'Accepted', completed_with_warnings: 'Completed with warnings', stopped: 'Stopped', failed: 'Error'}}
};

/* This panel belongs to one tab (`?tab=<id>`); its run lives under storage key `tab:<id>`. */
let TAB_ID = Number(new URLSearchParams(location.search).get('tab')) || null;
let locale = 'es', activeUrl = '', timer = null, catalogTimer = null;
let running = false, completionPending = false;
let runConfig = null, completionResult = null, candidateView = null, chosenProject = null;

const tabKey = () => `tab:${TAB_ID}`;
async function tabState() { const key = tabKey(); return (await chrome.storage.local.get({[key]: {}}))[key] || {}; }
async function patchTab(patch) {
  const next = {...await tabState(), ...patch};
  for (const [key, value] of Object.entries(next)) if (value === undefined) delete next[key];
  await chrome.storage.local.set({[tabKey()]: next});
}
const RUN_KEYS = {activeRequestId: undefined, runUrl: undefined, runConfig: undefined, runReused: undefined, lastCompletion: undefined, completedRequestId: undefined};
// The platform answers in the language of the panel.
const api = (path, options = {}) => fetch(`${API}${path}`, {...options, headers: {'Accept-Language': locale, ...options.headers}});

function showProblem(text) { $('error').textContent = text || ''; $('error').hidden = !text; }
const supported = url => /^https?:/.test(url);
const project = () => extensionControls.project(chosenProject);
function updateStart() { $('start').disabled = running || !supported(activeUrl) || !extensionControls.catalog?.ready || !project(); }

function applyTheme(value) {
  document.documentElement.dataset.theme = value === 'system'
    ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : value;
}
function paintProject() {
  const t = copy[locale], projects = extensionControls.catalog?.projects || [], current = project();
  const option = (value, text) => Object.assign(document.createElement('option'), {value, textContent: text});
  $('project').replaceChildren(...(current ? [] : [option('', t.chooseProject)]), ...projects.map(item => option(String(item.id), item.name)));
  $('project').value = current ? String(current.id) : '';
  $('projectNoteText').replaceChildren(...(current
    ? [`${t.storedIn} `, Object.assign(document.createElement('strong'), {textContent: current.name})] : [t.noProject]));
  $('changeProject').textContent = current ? t.change : t.choose;
  $('projectNote').hidden = !extensionControls.catalog || running || completionPending || !supported(activeUrl);
  updateStart();
}
function paint() { extensionControls.paint(locale); paintProject(); if (completionPending) paintCompletion(); }
function translate() {
  const t = copy[locale];
  document.documentElement.lang = locale;
  $('preferencesButton').setAttribute('aria-label', t.settings);
  $('preferencesButton').title = t.settings;
  document.querySelectorAll('[data-i18n]').forEach(node => {node.textContent = t[node.dataset.i18n];});
  document.querySelectorAll('[data-stage]').forEach(node => {node.textContent = t.stages[node.dataset.stage];});
  if (completionPending) $('phase').textContent = t.stages[completionResult?.status] || t.stages.complete;
  extensionControls.build(locale, paint);
  paint();
}
function openPreferences(open) {
  $('preferences').hidden = !open;
  $('preferencesButton').setAttribute('aria-expanded', String(open));
  if (open) extensionControls.refreshProjects(API).then(paintProject).catch(() => {});
}

function showPage(url) {
  let host = '';
  try { if (supported(url)) host = new URL(url).hostname; } catch { /* Not an address. */ }
  $('pageHost').textContent = host || copy[locale].unsupported;
  $('pageUrl').textContent = host ? url : copy[locale].unsupportedHelp;
}
function resetProgress() {
  clearTimeout(timer);
  timer = null;
  running = completionPending = false;
  runConfig = completionResult = null;
  const cleared = patchTab(RUN_KEYS);
  for (const id of ['progress', 'completionScores', 'completionSummary', 'newPage', 'returnOriginal']) $(id).hidden = true;
  $('runForm').hidden = false;
  $('progress').classList.remove('finished');
  delete $('phase').dataset.state;
  $('bar').style.width = '0%';
  $('percent').textContent = '0%';
  $('message').textContent = '';
  showProblem('');
  return cleared;
}
function readActiveTab(reset = false) {
  chrome.tabs.get(TAB_ID, tab => {
    if (chrome.runtime.lastError) tab = null;
    const nextUrl = extensionResults.sourceUrl(tab, candidateView);
    if (reset || nextUrl !== activeUrl) resetProgress();
    activeUrl = nextUrl;
    showPage(activeUrl);
    paintProject();
  });
}

function renderCompletion(item) {
  completionResult = item;
  activeUrl = item.url || activeUrl;
  runConfig = item.config || runConfig;
  completionPending = true;
  const state = item.status || 'complete';
  $('returnOriginal').hidden = !item.viewUrl;
  $('runForm').hidden = true;
  $('progress').hidden = false;
  $('progress').classList.add('finished');
  $('phase').textContent = copy[locale].stages[state] || copy[locale].stages.complete;
  $('phase').dataset.state = state;
  $('message').textContent = item.message || copy[locale].applied;
  $('completionSummary').hidden = false;
  $('newPage').hidden = false;
  showPage(activeUrl);
  paintCompletion();
  paintProject();
}
function paintCompletion() {
  const config = runConfig || {}, t = copy[locale];
  extensionResults.paint(completionResult, locale, $);
  const model = extensionControls.modelName(config.selectedModel) || config.modelName;
  $('completedModel').textContent = model || '—';
  $('completedPolicy').textContent = extensionControls.policyName(config.strategy, locale) || '—';
  $('completedEvidence').textContent = config.rag ? t.yes : t.no;
  $('completedProject').textContent = config.projectName || '—';
}
async function restoreCompletion(item, requestId) {
  try {
    const restored = await extensionResults.restore(item, item.requestId || requestId, fetch, API);
    if (completionResult === item) {
      renderCompletion(restored);
      if (restored !== item) await patchTab({lastCompletion: restored});
    }
  } catch { /* Stored completion remains visible while the local backend is unavailable. */ }
}
async function recoverLatest(url) {
  try {
    const config = runConfig || currentConfig();
    const response = await api(`/requests/latest?url=${encodeURIComponent(url)}${config.projectId ? `&project_id=${config.projectId}` : ''}`);
    const data = await response.json();
    if (!response.ok) return false;
    activeUrl = url;
    runConfig = config;
    await patchTab({activeRequestId: data.id, runUrl: url, runConfig, lastCompletion: undefined});
    track(data.id, !TERMINAL.includes(data.status));
    return true;
  } catch { return false; }
}
/** Follow a request; the service worker applies its result even if the panel is closed. */
function track(id, active = true) {
  running = active;
  completionPending = false;
  $('runForm').hidden = true;
  $('progress').hidden = false;
  $('progress').classList.remove('finished');
  paintProject();
  chrome.runtime.sendMessage({type: 'TRACK_REMEDIATION'});
  poll(id);
}
async function poll(id) {
  clearTimeout(timer);
  try {
    const response = await api(`/requests/${id}`), data = await response.json();
    if (!response.ok) throw new Error(data.error || copy[locale].requestFailed);
    showProblem('');
    const key = (data.phase || data.status || 'acquire').toLowerCase(), progress = `${data.progress || 0}%`;
    $('phase').textContent = copy[locale].stages[key] || key.replaceAll('_', ' ');
    $('phase').dataset.state = key;
    $('percent').textContent = $('bar').style.width = progress;
    $('message').textContent = data.message || '';
    const current = Math.max(0, ['acquire', 'transform', 'prompt', 'generate', 'evaluate'].indexOf(key));
    document.querySelectorAll('#stages li').forEach((item, index) => {
      item.classList.toggle('completed', index < current);
      item.classList.toggle('current', index === current);
      if (index === current) item.setAttribute('aria-current', 'step'); else item.removeAttribute('aria-current');
    });
    if (TERMINAL.includes(data.status)) {
      chrome.runtime.sendMessage({type: 'FINISH_REMEDIATION', tabId: TAB_ID});
      return;
    }
    timer = setTimeout(() => poll(id), 2500);
  } catch (error) {
    showProblem(`${error.message} · ${copy[locale].retrying}`);
    timer = setTimeout(() => poll(id), 5000);
  }
}
function currentConfig() {
  const model = extensionControls.model(), destination = project();
  return {selectedModel: model?.id, modelName: model?.name, strategy: extensionControls.policy()?.key, rag: $('useRag').checked,
    projectId: destination?.id, projectName: destination?.name};
}
function showError(text) {
  clearTimeout(timer);
  running = false;
  if (/failed to fetch|fetch failed/i.test(text || '')) {
    // The request may have arrived: look for it before asking again.
    showProblem(copy[locale].unreachable);
    $('newPage').hidden = false;
    timer = setTimeout(async () => { if (!await recoverLatest(activeUrl)) { resetProgress(); paintProject(); loadCatalog(); } }, 4000);
    return;
  }
  // Refused before it started: the form stays, with the reason, so it can be corrected.
  resetProgress();
  showProblem(text);
  extensionControls.refreshProjects(API).then(paintProject).catch(() => {});
  paintProject();
}
// The catalogue is retried until the platform answers, so labels never stay empty.
function loadCatalog() {
  clearTimeout(catalogTimer);
  extensionControls.load(API).then(() => {
    const catalog = extensionControls.catalog;
    extensionControls.build(locale, paint);
    paint();
    if (!catalog.ready) showProblem(copy[locale].notReady(catalog.missing.join(', ')));
    else if (!running && !completionPending) showProblem('');
  }).catch(() => {
    updateStart();
    showProblem(copy[locale].unreachable);
    catalogTimer = setTimeout(loadCatalog, 5000);
  });
}

$('preferencesButton').onclick = () => openPreferences($('preferences').hidden);
$('changeProject').onclick = () => { openPreferences(true); $('project').focus(); };
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !$('preferences').hidden) { openPreferences(false); $('preferencesButton').focus(); }
});
$('project').onchange = () => {
  chosenProject = Number($('project').value) || null;
  chrome.storage.local.set({project: chosenProject});
  showProblem('');
  paintProject();
};
$('language').onchange = () => {
  locale = $('language').value;
  chrome.storage.local.set({locale});
  translate();
  showPage(activeUrl);
};
$('theme').onchange = () => { chrome.storage.local.set({theme: $('theme').value}); applyTheme($('theme').value); };
$('newPage').onclick = () => readActiveTab(true);
$('returnOriginal').onclick = async () => {
  const item = completionResult;
  if (!item?.url) return;
  try {
    await extensionResults.returnOriginal({...item, tabId: TAB_ID}, chrome.tabs);
    candidateView = null;
    await patchTab({candidateView: undefined});
    readActiveTab(true);
  } catch (error) { showProblem(error.message); }
};
$('runForm').onsubmit = async event => {
  event.preventDefault();
  if (!extensionControls.catalog || !project()) return;
  const config = currentConfig(), forceRerun = !$('reuseResults').checked;
  await resetProgress();
  runConfig = config;
  running = true;
  $('runForm').hidden = true;
  $('progress').hidden = false;
  $('phase').textContent = copy[locale].stages.acquire;
  paintProject();
  try {
    const response = await api('/requests', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({url: activeUrl, project_id: config.projectId, selected_model: config.selectedModel,
        strategy: config.strategy, use_rag: config.rag, force_rerun: forceRerun})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || copy[locale].requestFailed);
    await patchTab({activeRequestId: data.id, runUrl: activeUrl, runConfig, runReused: !!data.reused});
    track(data.id);
  } catch (error) { showError(error.message); }
};

// Only this panel's tab matters: other tabs have their own panel (or none).
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (tabId !== TAB_ID || extensionResults.viewChange(tabId, change, candidateView)) return;
  if (completionPending && (change.url && change.url !== activeUrl || change.status === 'loading')) { readActiveTab(true); return; }
  if (change.url && !running && !completionPending) readActiveTab(true);
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local') return;
  // The project chosen in the panel of another tab.
  if (changes.project) { chosenProject = changes.project.newValue ?? null; paintProject(); }
  if (!changes[tabKey()]) return;
  const next = changes[tabKey()].newValue || {};
  candidateView = next.candidateView || null;
  if (next.lastCompletion && JSON.stringify(next.lastCompletion) !== JSON.stringify(completionResult)) {
    running = false;
    clearTimeout(timer);
    renderCompletion(next.lastCompletion);
  }
});

async function start() {
  if (TAB_ID == null) { const [tab] = await chrome.tabs.query({active: true, lastFocusedWindow: true}); TAB_ID = tab?.id ?? null; }
  const key = tabKey(), prefs = await chrome.storage.local.get({locale: 'es', theme: 'light', project: null, [key]: {}}), state = prefs[key] || {};
  candidateView = state.candidateView || null;
  locale = prefs.locale;
  chosenProject = prefs.project;
  runConfig = state.runConfig || null;
  $('language').value = locale;
  $('theme').value = prefs.theme;
  applyTheme(prefs.theme);
  translate();
  if (state.activeRequestId && state.runUrl) {
    activeUrl = state.runUrl;
    showPage(activeUrl);
    track(state.activeRequestId);
  } else if (state.lastCompletion) {
    renderCompletion(state.lastCompletion);
    restoreCompletion(state.lastCompletion, state.completedRequestId);
  } else readActiveTab();
  loadCatalog();
}
// Links of the panel point to the platform this copy talks to.
document.querySelector('.brand').href = `${PLATFORM_ORIGIN}/`;
$('completionReport').href = `${PLATFORM_ORIGIN}/remediation/`;
start();
