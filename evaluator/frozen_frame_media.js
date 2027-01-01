'use strict';
// An embedded player (YouTube) asks for its video with POST requests, which a
// replay blocks, so a video that the acquisition showed was black in every replay and the page was
// rejected (calldorado.com, rlan.bg). The acquisition records a picture of each visible frame that
// shows a decoded streamed video, without what the page paints over it. When the same frame has no
// video in a replay, the picture is painted inside that frame with a constructed style sheet. No
// element, attribute or script changes in the page or in the frame, and the original and its
// candidates are treated alike.
const VERSION='observed-embedded-media-v1';
const MAX_FRAMES=4,MAX_TOTAL_BYTES=2*1024*1024,MIN_AREA=10000;

// The same player keeps its picture when a repair moves it: address without its query, then order.
async function frames(page){
 const found=[],seen=new Map();
 for(const frame of page.frames()){
  if(frame.parentFrame()!==page.mainFrame())continue;
  try{
   const element=await frame.frameElement();
   const key=await element.evaluate(e=>{const URL=window.__a11yHarnessURL||window.URL;try{const url=new URL(e.getAttribute('src'),document.baseURI);return /^https?:$/.test(url.protocol)?url.origin+url.pathname:null;}catch{return null;}});
   if(key)found.push({frame,element,key});
  }catch{ /* a frame can be detached while it is listed */ }
 }
 // page.frames() follows attachment, not the document: order by position.
 const order=await page.evaluate(elements=>elements.map(a=>elements.filter(b=>b!==a&&(b.compareDocumentPosition(a)&Node.DOCUMENT_POSITION_FOLLOWING)).length),found.map(x=>x.element));
 return found.map((x,i)=>({...x,order:order[i]})).sort((a,b)=>a.order-b.order).map(({order,...x})=>{
  const ordinal=seen.get(x.key)||0;seen.set(x.key,ordinal+1);return {...x,ordinal};
 });
}

// A decoded video fed by script: its bytes are not a recorded resource.
const streamed=frame=>frame.evaluate(()=>[...document.querySelectorAll('video')].some(v=>{
 const box=v.getBoundingClientRect();
 return v.readyState>=2&&v.videoWidth>0&&(v.srcObject||/^blob:/.test(v.currentSrc))&&box.width>1&&box.height>1;
}));

const settle=page=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));

async function picture(page,element){
 const scroll=await page.evaluate(()=>[scrollX,scrollY]);
 const sheet=await element.evaluateHandle(target=>{
  const chain=[];for(let n=target;n&&n!==document.documentElement;n=n.parentElement)
   chain.unshift(n.tagName.toLowerCase()+':nth-of-type('+([...n.parentElement.children].filter(p=>p.tagName===n.tagName).indexOf(n)+1)+')');
  const sheet=new CSSStyleSheet(),selector='html > '+chain.join(' > ');
  sheet.replaceSync('*,*::before,*::after{visibility:hidden!important;transition:none!important}'+selector+'{visibility:visible!important}');
  document.adoptedStyleSheets=[...document.adoptedStyleSheets,sheet];
  target.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
  return sheet;
 });
 try{
  await settle(page);
  const box=await element.evaluate(e=>{
   const r=e.getBoundingClientRect(),x=Math.max(0,r.left),y=Math.max(0,r.top);
   return {frame:{x:r.left,y:r.top,width:r.width,height:r.height},clip:{x,y,width:Math.min(innerWidth,r.right)-x,height:Math.min(innerHeight,r.bottom)-y}};
  });
  if(box.clip.width<2||box.clip.height<2)return null;
  const body=await page.screenshot({type:'jpeg',quality:80,clip:box.clip,caret:'initial'});
  const percent=(value,total)=>Math.round(value/total*1e4)/100;
  return {data:'data:image/jpeg;base64,'+body.toString('base64'),
   place:{left:percent(box.clip.x-box.frame.x,box.frame.width),top:percent(box.clip.y-box.frame.y,box.frame.height),
    width:percent(box.clip.width,box.frame.width),height:percent(box.clip.height,box.frame.height)}};
 }finally{
  await page.evaluate(([sheet,[x,y]])=>{
   document.adoptedStyleSheets=[...document.adoptedStyleSheets].filter(item=>item!==sheet);
   // Showing the page again must not start its own visibility transitions.
   getComputedStyle(document.documentElement).visibility;
   for(const a of document.getAnimations())if(a instanceof CSSTransition&&a.transitionProperty==='visibility')a.cancel();
   scrollTo({left:x,top:y,behavior:'instant'});
  },[sheet,scroll]);
  await sheet.dispose();await settle(page);
 }
}

// Called when the reference (HTML, evidence and screenshots) is already complete.
async function capture(page){
 const result={version:VERSION,records:[],skipped:[],bytes:0};
 try{
  for(const {frame,element,key,ordinal} of await frames(page)){
   const skip=reason=>result.skipped.push({key,ordinal,reason});
   try{
    const shown=await element.evaluate((e,area)=>{const r=e.getBoundingClientRect();return r.width*r.height>=area&&e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});},MIN_AREA);
    if(!shown||!await streamed(frame))continue;
    if(result.records.length>=MAX_FRAMES){skip('frame_limit');continue;}
    const taken=await picture(page,element);
    if(!taken){skip('outside_viewport');continue;}
    if(result.bytes+taken.data.length>MAX_TOTAL_BYTES){skip('budget');continue;}
    result.bytes+=taken.data.length;result.records.push({key,ordinal,...taken});
   }catch(error){skip(String(error.message||error).slice(0,200));}
  }
 }catch(error){result.error=String(error.message||error).slice(0,200);}
 return result;
}

async function restore(page,reference){
 const number=v=>Number.isFinite(v)&&v>=-100&&v<=200;
 const records=(reference?.version===VERSION&&Array.isArray(reference.records)?reference.records:[]).slice(0,MAX_FRAMES)
  .filter(r=>typeof r?.key==='string'&&/^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(r.data||'')&&['left','top','width','height'].every(k=>number(r.place?.[k])));
 if(!records.length)return {version:VERSION,eligible:0,results:[]};
 const present=await frames(page),results=[];
 for(const record of records){
  const name={key:record.key,ordinal:record.ordinal};
  const target=present.find(x=>x.key===record.key&&x.ordinal===record.ordinal);
  if(!target){results.push({...name,status:'unmatched_reference'});continue;}
  try{
   if(await streamed(target.frame)){results.push({...name,status:'video_present'});continue;}
   await target.frame.evaluate(async({data,place})=>{
    const image=new Image();image.src=data;await image.decode();
    const sheet=new CSSStyleSheet();
    sheet.replaceSync('html::after{content:""!important;display:block!important;position:fixed!important;left:'+place.left+'%!important;top:'+place.top+'%!important;width:'+place.width+'%!important;height:'+place.height
     +'%!important;background:url("'+data+'") 0 0/100% 100% no-repeat!important;z-index:2147483647!important;pointer-events:none!important}');
    document.adoptedStyleSheets=[...document.adoptedStyleSheets,sheet];
   },record);
   results.push({...name,status:'picture_shown'});
  }catch(error){results.push({...name,status:'failed',reason:String(error.message||error).slice(0,200)});}
 }
 await settle(page);
 return {version:VERSION,eligible:records.length,results};
}

module.exports={VERSION,capture,restore};
