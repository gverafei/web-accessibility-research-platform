const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const COLORS = ['#64748b', '#2f9e66', '#2686c9', '#6558c8', '#9b4fc2', '#c3486b'];
const PROJECTS = [{id: 2, name: 'Harness 125'}, {id: 3, name: 'Final pass'}];

function controls(catalog, fetcher) {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, {vars: {}, classes: new Set(), classList: {toggle(name, on) { elements.get(id).classes[on ? 'add' : 'delete'](name); }},
      style: {setProperty(key, value) { elements.get(id).vars[key] = value; }}});
    return elements.get(id);
  };
  const context = vm.createContext({document: {getElementById: get}, fetch: fetcher});
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../controls.js'), 'utf8'), context);
  const subject = vm.runInContext('extensionControls', context);
  if (catalog) subject.catalog = catalog;
  return {subject, get};
}
const fixture = () => ({
  engine: 'harness', default_model: 'b', decision_model: 'Decider', default_policy: 'P2', projects: PROJECTS, default_project: null,
  models: [{id: 'a', name: 'OpenAI: GPT-6 Luna · Light reasoning', color: '#6cbbf4'}, {id: 'b', name: 'OpenAI: GPT-6 Luna · High reasoning', color: '#2686c9'}],
  policies: COLORS.map((color, i) => ({key: `P${i}`, color})),
  limits: {cost_usd: 2, iterations: 10, seconds: 900},
  ui_copy: Object.fromEntries(['en', 'es'].map(locale => [locale, {
    policies: COLORS.map((_, i) => ({key: `P${i}`, name: `${locale} name ${i}`, input: `${locale} input ${i}`, detail: `${locale} detail ${i}`})),
    adaptive: `${locale} adaptive`, decision: `${locale} decision:`}]))
});

test('each P0–P5 policy repaints its card without changing the model', () => {
  const {subject, get} = controls(fixture());
  for (const locale of ['en', 'es']) COLORS.forEach((color, i) => {
    subject.policyIndex = i;
    subject.paint(locale);
    assert.equal(get('policyCard').vars['--tier-color'], color);
    assert.equal(get('policyCard').vars['--tier-fraction'], String(i / 5));
    assert.equal(get('modelCard').vars['--tier-color'], '#6cbbf4');
    assert.equal(get('modelName').textContent, 'GPT-6 Luna');
    assert.equal(get('modelProvider').textContent, 'OpenAI');
    assert.equal(get('modelReasoning').textContent, locale === 'es' ? 'Razonamiento ligero' : 'Light reasoning');
    assert.equal(get('policyKey').textContent, `P${i}`);
    assert.equal(get('policyName').textContent, `${locale} name ${i}`);
    assert.equal(get('policyInput').textContent, `${locale} input ${i}`);
    assert.equal(get('policyDetail').textContent, `${locale} detail ${i}`);
    assert.equal(get('policyStep').textContent, `${i + 1} / 6`);
    // Runs from the panel have no targets, so none is announced.
    assert.match(get('recipe').textContent, /10 candidat.*2 USD.*15 min/);
    assert.doesNotMatch(get('recipe').textContent, /Axe|IBM|Lighthouse/);
  });
});

test('a catalogue that is not the harness one is refused', async () => {
  const {subject} = controls(null, async () => ({ok: true, json: async () => ({models: [{id: 'm'}], preservation: [1, 2, 3, 4, 5]})}));
  await assert.rejects(subject.load('http://localhost/api/browser-extension'), /Invalid platform configuration/);
});

test('the chosen project is kept only while it accepts work, and none is guessed', async () => {
  const fresh = fixture();
  const {subject} = controls(null, async () => ({ok: true, json: async () => fresh}));
  await subject.load('');
  assert.equal(subject.modelIndex, 1);
  assert.equal(subject.project(3).name, 'Final pass');
  assert.equal(subject.project(null), null);
  fresh.projects = [PROJECTS[0]];
  fresh.default_project = 2;
  subject.policyIndex = 5;
  await subject.refreshProjects('');
  assert.equal(subject.project(3).name, 'Harness 125');
  assert.equal(subject.policyIndex, 5);
});

test('a finished run names its model and policy from the catalogue', () => {
  const {subject} = controls(fixture());
  assert.equal(subject.modelName('b'), 'OpenAI: GPT-6 Luna · High reasoning');
  assert.equal(subject.policyName('P4', 'es'), 'P4 · es name 4');
  assert.equal(subject.policyName(undefined, 'es'), '');
});

test('P5 takes no chosen model: the default one is shown, locked, and the chosen one returns after', () => {
  const {subject, get} = controls(fixture());
  subject.modelIndex = 0;
  subject.choosePolicy(5);
  subject.paint('es');
  assert.equal(subject.modelIndex, 1);
  assert.equal(get('modelStops').inert, true);
  assert.equal(get('modelCard').classes.has('adaptive'), true);
  assert.equal(get('adaptiveNote').hidden, false);
  assert.equal(get('adaptiveText').textContent, 'es adaptive');
  assert.equal(get('adaptiveDecision').textContent, 'es decision: Decider');
  subject.choosePolicy(4);
  subject.choosePolicy(2);
  subject.paint('es');
  assert.equal(subject.modelIndex, 0);
  assert.equal(get('modelStops').inert, false);
  assert.equal(get('adaptiveNote').hidden, true);
});
