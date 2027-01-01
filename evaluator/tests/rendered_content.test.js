const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{record}=require('../rendered_content');
const page=(style='')=>`<html><head><style>.icon::before{content:"\\e050";font-size:20px}.only{position:absolute;width:1px;height:1px;overflow:hidden}${style}</style></head>
<body><section id="a"><h2>Special offers</h2><p>Repairs at home</p></section><section id="b"><h2>Service area</h2><span class="icon"></span>
<svg width="20" height="20"><path d="M0 0h20v20z"/></svg></section><p class="only">For screen readers</p><b>50.000</b>
<p style="transform:rotate(90deg)">Turned text</p><div style="opacity:0">Special offers</div></body></html>`;
const observed=async(browser,style)=>{const tab=await browser.newPage({viewport:{width:1200,height:800}});await tab.setContent(page(style));
 const result=await record(tab);assert.equal(result.status,'completed');return Object.fromEntries(result.items.map(i=>[i.kind+'|'+i.key,i]));};

test('each text and icon is recorded with what the page paints of it',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const plain=await observed(browser);
  assert.deepEqual([plain['text|Special offers'].visible,plain['text|Special offers'].scale,plain['text|Special offers'].opacity],[true,1,1]);
  assert.equal(plain['text|Turned text'].scale,1);assert.equal(plain['text|For screen readers'].visible,false);
  assert.equal(plain['text|50.000'],undefined);assert.equal(plain['icon|::beforee050'].visible,true);
  assert.equal(Object.values(plain).filter(i=>i.kind==='icon').length,2);
  // The damage of sat.services: the document is the same, its sections are not painted as before.
  const damaged=await observed(browser,'#a{transform:scale(.5)}#b{opacity:0}');
  assert.equal(damaged['text|Special offers'].scale,.5);assert.equal(damaged['text|Service area'].visible,false);
  assert.equal(damaged['icon|::beforee050'].visible,false);
 }finally{await browser.close();}
});

// minhngoc.net.vn #356: a link made inline-block shrinks its block, and the icon drawn at its right edge covers the name.
test('text covered by a picture the size of an icon is recorded with the share covered',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 const dot='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="18"><rect width="40" height="18"/></svg>');
 const html=extra=>`<html><head><style>td{width:300px}span{display:block;background:url("${dot}") no-repeat 100% 50%}${extra}</style></head>
  <body><table><tr><td><a href="#"><span>Lottery TP. HCM</span></a></td></tr></table></body></html>`;
 const covered=async extra=>{const tab=await browser.newPage({viewport:{width:1200,height:800}});await tab.setContent(html(extra));
  const result=await record(tab);await tab.close();return result.covered;};
 try{
  assert.deepEqual(await covered(''),[]);
  const after=await covered('a{display:inline-block;min-height:24px}');
  assert.equal(after.length,1);assert.equal(after[0].text,'Lottery TP. HCM');assert.match(after[0].picture,/^background:/);
  assert.ok(after[0].share>=.2,JSON.stringify(after));
 }finally{await browser.close();}
});

// Review of 21 Dec 2026: what the check must not count.
test('sprites, hidden or clipped pictures and edge offsets are judged by what is painted',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 const big='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400"><rect width="600" height="400"/></svg>');
 const dot='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20"/></svg>');
 const run=async body=>{const tab=await browser.newPage({viewport:{width:1200,height:800}});await tab.setContent(`<html><body>${body}</body></html>`);
  const result=await record(tab);await tab.close();return result;};
 try{
  // A sprite larger than an icon, clipped to a small link, is not an icon over the text.
  let result=await run(`<a style="display:inline-block;width:90px;background:url('${big}') no-repeat 0 -40px">Plants for sale</a>`);
  assert.deepEqual(result.covered,[]);
  // An invisible image and an image clipped away by its container cover nothing.
  result=await run(`<p style="position:relative">Delivery to your home</p>
   <img src="${dot}" style="position:absolute;left:8px;top:16px;visibility:hidden">
   <div style="position:absolute;left:8px;top:16px;width:0;height:0;overflow:hidden"><img src="${dot}"></div>`);
  assert.deepEqual(result.covered,[]);
  // A hidden element's background is neither measured nor requested.
  result=await run(`<div style="display:none;background:url('/never-fetched.png') no-repeat">Closed menu</div>`);
  assert.deepEqual(result.unmeasured,[]);
  // "right 10px center": the icon lies at the right edge, away from the text at the left.
  result=await run(`<p style="width:400px;margin:0;background:url('${dot}') no-repeat right 10px center">Opening hours</p>`);
  assert.deepEqual(result.covered,[]);
  result=await run(`<p style="width:400px;margin:0;background:url('${dot}') no-repeat left 2px center">Opening hours</p>`);
  assert.equal(result.covered.length,1,JSON.stringify(result));
  assert.equal(result.covered_truncated,false);
 }finally{await browser.close();}
});
