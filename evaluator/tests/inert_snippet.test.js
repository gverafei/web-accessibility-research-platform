'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('playwright');

test('Lighthouse quotes a finding without running custom element constructors', async () => {
  require('../axe_name_guard').lighthouse();
  require('../axe_name_guard').lighthouse();
  const root = path.dirname(require.resolve('lighthouse'));
  const {pageFunctions} = require(path.join(root, 'lib/page-functions.js'));
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', args: ['--no-sandbox']});
  try {
    const page = await browser.newPage();
    await page.setContent('<x-carousel class="slides" style="color: red">A</x-carousel><script>window.built=0;'
      + 'customElements.define("x-carousel",class extends HTMLElement{constructor(){super();window.built++;}});</script>');
    const quote = name => page.evaluate(([source, name]) => {
      const value = (0, eval)('(' + source + ')')(document.querySelector('x-carousel'));
      return {value: name === 'getNodeDetails' ? value.snippet : value, built: window.built};
    }, [pageFunctions[name].toString(), name]);
    for (const name of ['getOuterHTMLSnippet', 'getNodeDetails']) {
      assert.deepEqual(await quote(name), {value: '<x-carousel class="slides" style="color: red">', built: 1});
    }
  } finally { await browser.close(); }
});
