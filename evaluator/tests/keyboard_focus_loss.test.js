// A control removed while focused must not end the traversal (aol.com).
const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{probe}=require('../keyboard_traversal');
const page_html=removal=>`<!doctype html><html><body><a href="#a">First</a>
<button id="next">Next slide</button><a href="#c">Third</a><button>Fourth</button>
<script>${removal?"document.getElementById('next').addEventListener('focus',e=>e.target.remove());":''}</script>
</body></html>`;
test('traversal resumes after focus falls to body and still ends at the real end',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage();
  await page.setContent(page_html(true));
  const lost=await probe(page);
  assert.equal(lost.version,'keyboard-traversal-v3');
  assert.ok(lost.completed);assert.equal(lost.trap,null);
  assert.ok(lost.reached.includes('A||Third')&&lost.reached.includes('BUTTON||Fourth'),JSON.stringify(lost.reached));
  assert.ok(lost.focus_losses>=1);
  await page.setContent(page_html(false));
  const normal=await probe(page);
  assert.deepEqual(normal.reached,['A||First','BUTTON||Next slide','A||Third','BUTTON||Fourth']);
  assert.equal(normal.destinations.length,4);assert.ok(normal.destinations[0].endsWith('#a'));assert.equal(normal.destinations[1],null);
  assert.equal(normal.focus_losses,0);assert.ok(normal.completed);
 }finally{await browser.close();}
});

test('a field is named by its label and not by its value, options or name attribute',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage();
  await page.setContent('<!doctype html><html><body><input type="text" value="1"><input type="text" value="1" aria-label="Quantity"><label>City <input name="c" value="x"></label>'+
   '<span id="n">Language</span><select aria-labelledby="n"><option>English</option></select><select><option>One</option></select><input type="submit" value="Send"><input type="submit" name="submit1" value=""><button name="go"></button></body></html>');
  assert.deepEqual((await probe(page)).reached,['INPUT|text|','INPUT|text|Quantity','INPUT||City','SELECT||Language','SELECT||','INPUT|submit|Send','INPUT|submit|','BUTTON||go']);
 }finally{await browser.close();}
});

test('a link inside a button and its inverse are recorded as nested stops',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage();
  await page.setContent('<!doctype html><html><body><a href="#z">Alone</a><button>Explore at <a href="#a">tool.test</a></button>'+
   '<button>Buy</button><a href="#b">Buy</a></body></html>');
  await page.evaluate(()=>{const a=document.createElement('a');a.href='#c';a.innerHTML='<button>Inverse</button>';document.body.append(a);});
  const value=await probe(page);
  assert.deepEqual(value.nested.map(index=>value.reached[index]),['A||tool.test','BUTTON||Inverse'],JSON.stringify(value.reached));
 }finally{await browser.close();}
});
