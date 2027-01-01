'use strict';
// Scrolls through a page as a visitor would, so that content loaded or revealed by
// scrolling is part of what is captured and measured. The same traversal runs in the
// live acquisition and in every replay.
//
// Modes:
//  document         the page scrolls: trusted wheel input, needed by some lazy loaders.
//  inner_container  an application shell (React, Angular...) of the size of the window whose
//                   content scrolls inside an element.
//  locked_document  a dialog (cookies, sign-up) blocks the scrolling of a longer page.
//  none             nothing to traverse. No gesture is sent: it could zoom a map.
// In the last two scrolling modes the position is set by script, never with the wheel,
// which could act on a control under the pointer.
const VERSION='lazy-exploration-v3';
const HEIGHT_STEP_LIMIT=100;      // the same 100 screens that desktop_capture.js records
const RETURN_DELAY_MS=150;        // going back up only has to cross the content again
const PENDING_STEP_MS=2500;       // longest wait for what one step requested
const PENDING_TOTAL_MS=20000;     // and for all the steps together
// v3: a section that appears only when most of it is on screen (one site, 1005 px tall) or that needs
// longer than one step was jumped over and stayed hidden. Back at the top, each large
// area that is still transparent is brought to the middle of the window and given time to appear.
// Nothing is invented: the page itself shows it, or it stays as it is (menus, windows). Slides, which
// share their place with a sibling, are left alone. Some pages hide the section again when the window
// goes back up; holdShown leaves it as its visitors see it when they get there.
const HIDDEN_LIMIT=60,REVEAL_MS=1500,REVEAL_TOTAL_MS=30000;
const watch=page=>require('./network_watch').watch(page);

function findScroller(){
 const root=document.scrollingElement||document.documentElement,blocked=['hidden','clip'];
 const html=getComputedStyle(document.documentElement).overflowY,body=document.body&&getComputedStyle(document.body).overflowY;
 const long=root.scrollHeight>innerHeight+1,locked=blocked.includes(html)||(html==='visible'&&blocked.includes(body));
 if(long&&!locked)return {mode:'document',node:null};
 // The main content of an application covers most of the window; a menu or a chat does not.
 let node=null,range=0;
 for(const element of document.querySelectorAll('body,body *')){
  if(element.scrollHeight<=element.clientHeight+1||element===root)continue;
  if(!['auto','scroll','overlay'].includes(getComputedStyle(element).overflowY))continue;
  if(element===document.body&&html==='visible')continue;      // its overflow belongs to the window
  if(!element.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))continue;
  const box=element.getBoundingClientRect();
  const width=Math.min(innerWidth,box.right)-Math.max(0,box.left),height=Math.min(innerHeight,box.bottom)-Math.max(0,box.top);
  if(width<=0||height<=0||width*height<innerWidth*innerHeight/2)continue;
  const extent=element.scrollHeight-element.clientHeight;
  if(extent>range){node=element;range=extent;}
 }
 if(node)return {mode:'inner_container',node};
 return {mode:long&&html!=='clip'&&!(html==='visible'&&body==='clip')?'locked_document':'none',node:null};
}

function findHidden({node},limit){
 const found=[];
 const transparent=style=>Number(style.opacity)<0.05;
 for(const element of document.body?.querySelectorAll('*')||[]){
  const style=getComputedStyle(element);
  if(!transparent(style)||style.visibility!=='visible'||style.pointerEvents==='none'&&style.position==='fixed')continue;
  const box=element.getBoundingClientRect();
  if(box.width*box.height<innerWidth*innerHeight*0.02||box.left>=innerWidth||box.right<=0)continue;
  // Only what scrolls with the page: not a fixed layer, nor the inside of something already hidden.
  let reachable=!node||node.contains(element);
  for(let parent=element;parent&&reachable;parent=parent.parentElement){
   const own=getComputedStyle(parent);
   if(own.position==='fixed'||(parent!==element&&transparent(own)))reachable=false;
  }
  const shares=[...element.parentElement?.children||[]].some(other=>{if(other===element)return false;const o=other.getBoundingClientRect();
   const width=Math.min(box.right,o.right)-Math.max(box.left,o.left),height=Math.min(box.bottom,o.bottom)-Math.max(box.top,o.top);
   return width>0&&height>0&&width*height>box.width*box.height/2;});
  if(reachable&&!shares&&found.push(element)>=limit)break;
 }
 return found;
}
// Brings each area that is still transparent to the middle of the window, once, and records how the page
// shows it. One that already appeared next to the previous one is recorded where it is.
async function revealHidden(scroller,settle){
 const areas=await scroller.evaluateHandle(findHidden,HIDDEN_LIMIT),count=await areas.evaluate(list=>list.length);
 const started=Date.now(),result={hidden:count,shown:0,wait_ms:0};
 const visible=(index,limit)=>areas.evaluate((list,{index,limit})=>new Promise(resolve=>{
  const element=list[index],end=performance.now()+limit;
  const look=()=>{const opacity=element.isConnected?Number(getComputedStyle(element).opacity):0;
   if(opacity<0.99){
    // One that has not begun to appear is given half the time.
    if(performance.now()>=end||(opacity<0.05&&performance.now()>=end-limit/2))resolve(false);else setTimeout(look,100);
    return;
   }
   const nodes=[];
   for(let node=element;node&&node!==document.body&&nodes.length<4;node=node.parentElement)nodes.push({node,values:['class','style'].map(name=>[name,node.getAttribute(name)])});
   (window.__a11yHarnessShown||=[]).push({element,nodes});resolve(true);};
  look();}),{index,limit});
 try{
  for(let index=0;index<count&&Date.now()-started<REVEAL_TOTAL_MS;index++){
   if(await visible(index,0)){result.shown++;continue;}
   await areas.evaluate((list,index)=>list[index].scrollIntoView({block:list[index].getBoundingClientRect().height>innerHeight?'start':'center',inline:'nearest',behavior:'instant'}),index);
   await settle();
   if(await visible(index,REVEAL_MS))result.shown++;
  }
  result.wait_ms=Date.now()-started;
  return result;
 }finally{await areas.dispose().catch(()=>{});}
}

// Called right before the freeze, after the last movement of the window that the page can hear.
async function holdShown(page){
 return page.evaluate(limit=>new Promise(resolve=>{
  const hidden=(window.__a11yHarnessShown||[]).filter(({element})=>element.isConnected&&Number(getComputedStyle(element).opacity)<0.99);
  for(const {nodes} of hidden)for(const {node,values} of nodes)for(const [name,value] of values)
   if(node.getAttribute(name)!==value)value===null?node.removeAttribute(name):node.setAttribute(name,value);
  const end=performance.now()+limit,look=()=>{const pending=hidden.filter(({element})=>Number(getComputedStyle(element).opacity)<0.99).length;
   if(!pending||performance.now()>=end)resolve({held:hidden.length-pending,not_held:pending});else setTimeout(look,100);};look();
 }),REVEAL_MS*2);
}

async function explore(page,policy){
 const report={version:VERSION,mode:'none',steps:0,step_limit:0,reached_end:true,content_height:0,unexplored_px:0,pending_wait_ms:0};
 const network=watch(page),scroller=await page.evaluateHandle(findScroller);
 try{
  report.mode=await scroller.evaluate(s=>s.mode);
  if(report.mode==='none')return report;
  const read=()=>scroller.evaluate(({node})=>node?{top:node.scrollTop,view:node.clientHeight,height:node.scrollHeight}
   :{top:scrollY,view:innerHeight,height:document.documentElement.scrollHeight});
  const place=top=>scroller.evaluate(({node},top)=>(node||window).scrollTo({top,behavior:'instant'}),top);
  // Lets the content requested by this step arrive, in addition to the fixed delay.
  const settle=async delay=>{
   await page.waitForTimeout(delay);
   const limitMs=Math.min(PENDING_STEP_MS,PENDING_TOTAL_MS-report.pending_wait_ms);
   if(limitMs>0&&network.active())report.pending_wait_ms+=(await network.quiet({quietMs:100,limitMs})).wait_ms;
  };
  const wheel=report.mode==='document';
  const initial=await read();
  // Everything present at the start is traversed; what a feed keeps adding is bounded by the policy.
  report.step_limit=Math.max(policy.max_scroll_steps,Math.min(HEIGHT_STEP_LIMIT,Math.ceil((initial.height-initial.view)/policy.scroll_step_px)+1));
  if(wheel){await page.mouse.move(2,2);await page.mouse.move(720,450,{steps:4});}
  let state=initial,previousHeight=0;report.reached_end=false;
  while(report.steps<report.step_limit){
   const before=state.top;
   if(wheel){
    await page.mouse.move(700+(report.steps%2)*40,430+(report.steps%3)*25,{steps:2});
    await page.mouse.wheel(0,policy.scroll_step_px);
   }else await place(before+policy.scroll_step_px);
   await settle(policy.scroll_delay_ms);
   state=await read();report.steps++;
   const atEnd=()=>state.top+state.view>=state.height-1;
   if(wheel&&state.top<=before&&!atEnd()){
    // A map, a list or a carousel under the pointer took the gesture.
    report.wheel_captured=(report.wheel_captured||0)+1;
    await place(before+policy.scroll_step_px);await settle(policy.scroll_delay_ms);state=await read();
   }
   if(atEnd()&&state.height===previousHeight){report.reached_end=true;break;}
   previousHeight=state.height;
  }
  report.content_height=state.height;
  report.unexplored_px=Math.max(0,Math.round(state.height-state.top-state.view));
  // Upward as well: several entrance animations only finish after an element has
  // entered and then left the viewport.
  for(let step=0;step<report.steps&&state.top>0;step++){
   if(wheel){
    await page.mouse.move(740-(step%2)*40,470-(step%3)*25,{steps:2});
    await page.mouse.wheel(0,-policy.scroll_step_px);
   }else await place(state.top-policy.scroll_step_px);
   await page.waitForTimeout(Math.min(RETURN_DELAY_MS,policy.scroll_delay_ms));
   state=await read();
  }
  const back=async()=>{await place(initial.top&&!wheel?initial.top:0);await page.waitForTimeout(Math.max(500,policy.scroll_delay_ms*2));};
  await back();
  report.hidden_areas=await revealHidden(scroller,()=>settle(policy.scroll_delay_ms));
  if(report.hidden_areas.hidden)await back();
  if(report.mode==='inner_container'){
   // The screenshots show the window, not what is further down inside the element.
   const end=await read();report.outside_screenshots_px=Math.max(0,Math.round(end.height-end.view));
  }
  return report;
 }finally{await scroller.dispose().catch(()=>{});}
}

// Regions that declare themselves as loading (aria-busy) get a few more seconds.
async function awaitBusyRegions(page,limitMs=5000){
 const busy=()=>[...document.querySelectorAll('[aria-busy="true"]')].filter(e=>{const box=e.getBoundingClientRect();
  return box.width&&box.height&&e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});}).length;
 const started=Date.now();
 await page.waitForFunction('('+busy+')()===0',null,{timeout:limitMs,polling:200}).catch(()=>{});
 return {remaining:await page.evaluate('('+busy+')()'),wait_ms:Date.now()-started};
}

function signals(report,busy){
 const found=[];
 if(report.mode==='locked_document')found.push('scroll_locked_by_dialog');
 if(report.outside_screenshots_px)found.push('inner_scroll_content_outside_screenshots');
 if(report.reached_end===false)found.push('exploration_incomplete');
 if(busy?.remaining)found.push('loading_regions_remaining');
 return found;
}
module.exports={VERSION,explore,holdShown,awaitBusyRegions,signals};
