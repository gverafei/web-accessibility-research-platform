const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../app/static/js/workspace.js'), 'utf8');

test('language changes retain filters updated locally and the current report anchor', () => {
  let click;
  const language = {href: '/language/es?next=/remediation/',
    addEventListener(event, callback) {assert.equal(event, 'click'); click = callback;}};
  const document = {getElementById: () => null,
    querySelector: selector => selector === '[data-language-switch]' ? language : null};
  const location = {href: 'http://localhost:5088/remediation/', pathname: '/remediation/',
    search: '', hash: ''};
  vm.runInNewContext(source, {document, window: {location}, URL});
  location.search = '?remediationListFilterQuery=1326&remediationListFilterPage=2';
  location.hash = '#iteration-3112';
  click();
  const destination = new URL(language.href);
  assert.equal(destination.pathname, '/language/es');
  assert.equal(destination.searchParams.get('next'),
    '/remediation/?remediationListFilterQuery=1326&remediationListFilterPage=2#iteration-3112');
});

const base = fs.readFileSync(path.join(__dirname, '../app/templates/base.html'), 'utf8');
const beforePaint = base.match(/<div class="app-shell">[\s\S]*?<script>([\s\S]*?)<\/script>/)[1];

// One page load: the inline script of base.html runs while the menu is drawn, workspace.js later.
function loadPage(saved) {
  const storage = new Map(saved ? [['harness.sidebar.collapsed', saved]] : []);
  const localStorage = {getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value)};
  const classes = new Set(), handlers = {}, listeners = {};
  const shell = {classList: {add: name => classes.add(name), contains: name => classes.has(name),
    toggle(name, on) {if (on) classes.add(name); else classes.delete(name);}}};
  const toggle = {dataset: {showLabel: 'Show menu', hideLabel: 'Hide menu'}, attrs: {},
    setAttribute(key, value) {this.attrs[key] = value;}, focus() {this.focused = true;},
    addEventListener(event, handler) {handlers[event] = handler;}};
  const document = {currentScript: {parentElement: shell},
    querySelector: selector => selector === '.app-shell' ? shell : null,
    getElementById: id => id === 'dockToggle' ? toggle : null,
    addEventListener(event, handler) {listeners[event] = handler;}};
  vm.runInNewContext(beforePaint, {document, localStorage});
  const collapsedAtFirstPaint = classes.has('sidebar-collapsed');
  vm.runInNewContext(source, {document, window: {localStorage}, requestAnimationFrame: callback => callback()});
  return {classes, toggle, storage, handlers, listeners, collapsedAtFirstPaint};
}

test('a collapsed menu is already collapsed at the first paint of the next page', () => {
  const page = loadPage();
  assert.equal(page.collapsedAtFirstPaint, false);
  page.handlers.click();
  assert.equal(page.classes.has('sidebar-collapsed'), true);
  assert.equal(page.toggle.attrs['aria-expanded'], 'false');
  assert.equal(page.toggle.attrs['aria-label'], 'Show menu');
  assert.equal(loadPage(page.storage.get('harness.sidebar.collapsed')).collapsedAtFirstPaint, true);
  page.handlers.click();
  assert.equal(loadPage(page.storage.get('harness.sidebar.collapsed')).collapsedAtFirstPaint, false);
});

test('Windows and macOS shortcuts expand a collapsed menu', () => {
  for (const modifier of ['ctrlKey', 'metaKey']) {
    const page = loadPage('true');
    let prevented = false;
    page.listeners.keydown({[modifier]: true, shiftKey: true, key: 'M', preventDefault() {prevented = true;}});
    assert.equal(prevented, true);
    assert.equal(page.classes.has('sidebar-collapsed'), false);
  }
});

test('capture polling opens its execution without submitting the task again', async () => {
  let destination, calls = 0;
  const progress = {dataset: {submissionStatus: '/sessions/task/status', status: 'queued'}, querySelector: () => ({})};
  const document = {getElementById: () => null, querySelector: selector => selector === '[data-submission-status]' ? progress : null};
  const window = {location: {href: 'http://localhost:5088/?submission=task', origin: 'http://localhost:5088', replace(value) {destination = value;}}};
  const fetch = async (url, options) => {
    calls++;
    assert.equal(url, '/sessions/task/status');
    assert.equal(options.method, undefined);
    return {ok: true, json: async () => ({destination: '/remediation/1327'})};
  };
  vm.runInNewContext(source, {document, window, fetch, URL});
  await new Promise(setImmediate);
  assert.equal(destination, 'http://localhost:5088/remediation/1327');
  assert.equal(calls, 1);
});

test('capture failure stops the activity state without requiring the launch form', async () => {
  const attributes={}, message={textContent:''};
  const progress={dataset:{submissionStatus:'/sessions/task/status',status:'queued'},
    querySelector:()=>message,querySelectorAll:()=>[],setAttribute(key,value){attributes[key]=value;}};
  const document={getElementById:()=>null,querySelector:selector=>selector==='[data-submission-status]'?progress:null};
  let timers=0;
  const window={location:{href:'http://localhost/remediation/preparing/task',origin:'http://localhost'}};
  vm.runInNewContext(source,{document,window,URL,setTimeout(){timers++;},
    fetch:async()=>({ok:true,json:async()=>({status:'failed',phase:'capturing',message:'Capture failed'})})});
  await new Promise(setImmediate);
  assert.equal(progress.dataset.status,'failed');
  assert.equal(attributes['aria-busy'],'false');
  assert.equal(attributes.role,'alert');
  assert.equal(message.textContent,'Capture failed');
  assert.equal(timers,0);
});

test('temporary status failure keeps the task and schedules only a GET retry', async () => {
  const message={textContent:''};
  const progress={dataset:{submissionStatus:'/sessions/task/status',status:'queued',connectionMessage:'Reconnecting'},querySelector:()=>message};
  const document={getElementById:()=>null,querySelector:selector=>selector==='[data-submission-status]'?progress:null};
  let retries=0;
  vm.runInNewContext(source,{document,window:{AbortSignal:undefined},URL,setTimeout(callback,delay){assert.equal(delay,5000);retries++;},
    fetch:async(url,options)=>{assert.equal(options.method,undefined);throw new Error('Disconnected');}});
  await new Promise(setImmediate);
  assert.equal(message.textContent,'Reconnecting');
  assert.equal(retries,1);
});
