const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = file => fs.readFileSync(path.join(__dirname, '..', file), 'utf8');
const tokens = block => Object.fromEntries([...block.matchAll(/(--(?:ui|brand)[\w-]*):\s*(#[0-9a-f]{6});/g)].map(match => [match[1], match[2]]));
const block = (css, start) => css.slice(css.indexOf(start), css.indexOf('}', css.indexOf(start)));

test('the panel keeps the colors of the platform in both themes', () => {
  const panel = read('sidepanel.css');
  const [theme, components] = ['theme.css', 'components.css'].map(name => read(`../web/app/static/css/${name}`));
  for (const [mine, inTheme, inComponents] of [[':root {', ':root {', ':root, html[data-theme] {'],
    ['html[data-theme="dark"] {', 'html[data-theme="dark"] {', 'html[data-theme="dark"] {']]) {
    const platform = {...tokens(block(theme, inTheme)), ...tokens(block(components, inComponents))};
    const used = tokens(block(panel, mine));
    assert.ok(Object.keys(used).length >= 12);
    for (const [name, value] of Object.entries(used)) assert.equal(value, platform[name], `${mine} ${name}`);
  }
});

test('every text of the panel exists in both languages and every id it uses exists', () => {
  const html = read('sidepanel.html'), script = read('sidepanel.js'), controls = read('controls.js');
  const copy = new Function(`${script.slice(script.indexOf('const copy ='), script.indexOf('/* This panel belongs'))}; return copy;`)();
  assert.deepEqual(Object.keys(copy.es), Object.keys(copy.en));
  assert.deepEqual(Object.keys(copy.es.stages), Object.keys(copy.en.stages));
  for (const [, key] of html.matchAll(/data-i18n="(\w+)"/g)) assert.ok(copy.es[key], key);
  const ids = new Set([...html.matchAll(/ id="(\w+)"/g)].map(match => match[1]));
  for (const [, id] of (script + controls).matchAll(/(?:\$|getElementById|set|paintCard)\('(\w+)'/g)) assert.ok(ids.has(id), id);
});

test('settings hold the project, the language and the theme; stored results and RAG-ACT start on', () => {
  const html = read('sidepanel.html');
  assert.match(html, /id="preferences" class="card preferences" hidden/);
  assert.match(html, /id="preferencesButton".*aria-expanded="false" aria-controls="preferences"/);
  const preferences = html.slice(html.indexOf('id="preferences"'), html.indexOf('</section>'));
  for (const id of ['project', 'language', 'theme']) assert.match(preferences, new RegExp(`<select id="${id}"`));
  for (const id of ['reuseResults', 'useRag']) assert.match(html, new RegExp(`id="${id}" type="checkbox" role="switch" checked`));
  const script = read('sidepanel.js');
  assert.match(script, /force_rerun: forceRerun/);
  assert.match(script, /project_id: config\.projectId/);
});
