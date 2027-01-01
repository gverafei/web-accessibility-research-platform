const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{probe}=require('../nested_control_styles');

test('the rendered box of nested buttons and links is measured, and nothing else',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage();
  await page.setContent('<!doctype html><style>button{display:flex;background:rgb(1,2,3);border:0;border-radius:9px;padding:4px 8px}button a{color:rgb(9,8,7)}</style>'+
   '<div style="width:500px"><button>Explore <a href="https://tool.test/">tool.test</a></button><button style="width:100%"><a href="https://b.test/">B</a></button>'+
   '<button>Alone</button><button><a href="#1">1</a><a href="#2">2</a></button></div>');
  const {items}=await probe(page);
  assert.deepEqual(items.map(item=>[item.href,item.text]),[['https://tool.test/','Explore tool.test'],['https://b.test/','B']]);
  const [first,second]=items;
  assert.equal(first.style['background-color'],'rgb(1, 2, 3)');assert.equal(first.style.color,'rgb(9, 8, 7)');
  assert.equal(first.style['border-top-left-radius'],'9px');assert.equal(first.style.width,'fit-content');assert.equal(second.style.width,'100%');
 }finally{await browser.close();}
});
