'use strict';
// Web components keep their content in shadow roots that outerHTML
// leaves out (tradingview.com <relative-time>); the snapshot must replay them without scripts.
const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{materialize}=require('../cssom_snapshot');
const page_html=`<!doctype html><html><body><p>Before</p><relative-time></relative-time><x-card></x-card><closed-time></closed-time>
<script>
customElements.define('closed-time',class extends HTMLElement{constructor(){super();const t=document.createElement('time');t.textContent='2 hours ago';this.attachShadow({mode:'closed'}).appendChild(t);}});
customElements.define('relative-time',class extends HTMLElement{connectedCallback(){this.attachShadow({mode:'open'}).textContent='35 minutes ago';}});
customElements.define('x-card',class extends HTMLElement{connectedCallback(){const r=this.attachShadow({mode:'open'});
 const s=new CSSStyleSheet();s.replaceSync('b{color:rgb(255, 0, 0)}');r.adoptedStyleSheets=[s];
 r.innerHTML='<b>Card</b><relative-time></relative-time>';}});
</script></body></html>`;
test('open shadow roots are replayed as declarative shadow DOM without scripts',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
  try{
    const page=await browser.newPage();await page.setContent(page_html);
    const {html,evidence}=await materialize(page,await page.content());
    assert.equal(evidence.shadow_roots,2);
    assert.equal(evidence.closed_shadow_roots,1);
    assert.match(html,/<closed-time><template shadowrootmode="closed"><time>2 hours ago<\/time><\/template><\/closed-time>/);
    const replay=await browser.newPage({javaScriptEnabled:false});await replay.setContent(html);
    const text=await replay.evaluate(()=>[document.querySelector('relative-time').shadowRoot?.textContent,
      document.querySelector('x-card').shadowRoot?.querySelector('b')?.textContent,
      document.querySelector('x-card').shadowRoot?.querySelector('relative-time')?.shadowRoot?.textContent]);
    assert.deepEqual(text,['35 minutes ago','Card','35 minutes ago']);
    const color=await replay.evaluate(()=>getComputedStyle(document.querySelector('x-card').shadowRoot.querySelector('b')).color);
    assert.equal(color,'rgb(255, 0, 0)');
    // A closed root is not readable from the page, but it renders: the empty host would be 0 wide.
    assert.ok(await replay.evaluate(()=>document.querySelector('closed-time').getBoundingClientRect().width>0));
  }finally{await browser.close();}
});
test('a page without shadow roots or CSSOM rules is left unchanged',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
  try{
    const page=await browser.newPage();await page.setContent('<!doctype html><p>Plain</p>');
    const html=await page.content();
    assert.equal((await materialize(page,html)).html,html);
  }finally{await browser.close();}
});
