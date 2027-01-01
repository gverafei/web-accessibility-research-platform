'use strict';
const VERSION='frozen-measurement-state-v15';
const ROTATION_VERSION='replay-rotation-hold-v1';
const FADE_WAIT_MS=3000;
// holdRotations (replays only): which slide of a rotating banner is on screen when the document is
// frozen depended on the seconds elapsed, so two replays of one page could measure different content
// (docker.com: Axe 17 and 21; tp-link.com: an image without alt on one slide only). Repeating timers
// of ROTATION_MS or more never fire, and single ones wait until runHeldTimers, which fires each once.
async function install(page,{holdRotations=false}={}){
 await page.addInitScript(holdRotations=>{
  const ROTATION_MS=2000,HELD_LIMIT_MS=15000;
  // A page may overwrite URL (template of the Brazilian federal sites: URL=document.URL).
  // The harness code that runs inside the page uses the browser's own.
  Object.defineProperty(window,'__a11yHarnessURL',{configurable:true,value:window.URL});
  const native={setTimeout:window.setTimeout.bind(window),setInterval:window.setInterval.bind(window),requestAnimationFrame:window.requestAnimationFrame.bind(window)};
  // A page may replace the scrolling functions: the viewer of Adobe drops "instant" and every jump of
  // the measurement became a slow movement. Freezing gives the browser's own back.
  const scrolling=[window,Element.prototype].flatMap(owner=>['scroll','scrollTo','scrollBy','scrollIntoView'].filter(name=>typeof owner[name]==='function').map(name=>[owner,name,owner[name]]));
  const timeouts=new Set(),intervals=new Set(),frames=new Set(),observers=new Set(),resizeObservers=new Set(),mutationObservers=new Set();
  let measurementFrozen=false;
  const liveTransports=new Set(),messageChannels=new Set();
  // Framework schedulers use MessageChannel independently of timers and workers.
  // Keep native ports open, gating callbacks only in the measured frozen state.
  const NativeChannel=window.MessageChannel;
  if(NativeChannel)window.MessageChannel=class extends NativeChannel{
   constructor(...args){super(...args);messageChannels.add(this);
    for(const port of [this.port1,this.port2])for(const type of ['message','messageerror'])
     port.addEventListener(type,event=>{if(measurementFrozen)event.stopImmediatePropagation();},true);
   }
  };
  // Live feeds can update market prices after timers/observers are paused.
  // Gate their events before authored handlers, keeping the acquired values
  // and open transport intact rather than closing it and triggering teardown.
  for(const name of ['WebSocket','EventSource','Worker']){
   const Original=window[name];if(!Original)continue;
   window[name]=class extends Original{
    constructor(...args){super(...args);liveTransports.add(this);
     for(const type of ['message','error','open','close'])this.addEventListener(type,event=>{if(measurementFrozen)event.stopImmediatePropagation();},true);
    }
   };
  }
  // Install before authored listeners. Non-bubbling Window events execute
  // target listeners in registration order, so a late gate cannot stop them.
  // A slider that listens to scrollend starts its rotation again when a capture moves it.
  // A slow site can finish loading after the freeze, and its load handlers start sliders.
  const installGates=()=>{for(const type of ['load','pageshow','scroll','scrollend','resize','mouseover','mouseout','mouseenter','mouseleave','pointerover','pointerout','pointerenter','pointerleave','mousemove','pointermove'])window.addEventListener(type,event=>{if(measurementFrozen)event.stopImmediatePropagation();},true);};
  installGates();
  // document.open clears Window event listeners before injected scripts run.
  // Reinstall the gates immediately after opening, before document.write.
  const open=document.open;
  document.open=function(...args){const result=Reflect.apply(open,this,args);if(args.length<3)installGates();return result;};
  const focus=HTMLElement.prototype.focus;
  HTMLElement.prototype.focus=function(options){
   // Auditors may temporarily focus descendants and restore focus while
   // leaving an overflow carousel scrolled. Preserve focus semantics but
   // prevent this implicit movement of the acquired measurement viewport.
   return Reflect.apply(focus,this,[measurementFrozen?{...(options&&typeof options==='object'?options:{}),preventScroll:true}:options]);
  };
  const held=new Map(),nativeClear={clearTimeout:window.clearTimeout.bind(window),clearInterval:window.clearInterval.bind(window)};let rotations=0;
  const hold=entry=>{const id=native.setTimeout(()=>{},0x7fffffff);held.set(id,entry);timeouts.add(id);return id;};
  const call=(callback,args)=>{if(typeof callback==='function')callback(...args);else (0,eval)(callback);};
  if(holdRotations)for(const name of ['clearTimeout','clearInterval'])window[name]=id=>{held.delete(id);nativeClear[name](id);};
  window.setTimeout=(callback,delay,...args)=>{
   if(holdRotations&&delay>=ROTATION_MS)return hold({callback,args,delay:Number(delay),due:performance.now()+Number(delay)});
   let id;id=native.setTimeout(()=>{timeouts.delete(id);call(callback,args);},delay);timeouts.add(id);return id;};
  window.setInterval=(callback,delay,...args)=>{
   if(holdRotations&&delay>=ROTATION_MS){rotations++;return hold({repeating:true});}
   const id=native.setInterval(callback,delay,...args);intervals.add(id);return id;};
  if(holdRotations)Object.defineProperty(window,'__harnessReleaseTimers',{value:()=>{holdRotations=false;},writable:false,configurable:false});
  if(holdRotations)Object.defineProperty(window,'__harnessRunHeldTimers',{value:()=>{
   const due=[...held].filter(([,t])=>!t.repeating&&t.delay<=HELD_LIMIT_MS).sort((a,b)=>a[1].due-b[1].due);
   for(const [id,{callback,args}] of due){held.delete(id);timeouts.delete(id);nativeClear.clearTimeout(id);
    const run=native.setTimeout(()=>{timeouts.delete(run);call(callback,args);},0);timeouts.add(run);}
   return {timers_run:due.length,repeating_timers_held:rotations,longer_timers_held:[...held.values()].filter(t=>!t.repeating).length};
  },writable:false,configurable:false});
  window.requestAnimationFrame=callback=>{let id;id=native.requestAnimationFrame(time=>{frames.delete(id);callback(time);});frames.add(id);return id;};
  const Intersection=window.IntersectionObserver;
  if(Intersection)window.IntersectionObserver=class extends Intersection{constructor(callback,...args){super(typeof callback==='function'?function(...values){if(!measurementFrozen)Reflect.apply(callback,this,values);}:callback,...args);observers.add(this);}};
  const Resize=window.ResizeObserver,Mutation=window.MutationObserver;
  if(Resize)window.ResizeObserver=class extends Resize{constructor(callback,...args){super(typeof callback==='function'?function(...values){if(!measurementFrozen)Reflect.apply(callback,this,values);}:callback,...args);resizeObservers.add(this);}};
  if(Mutation)window.MutationObserver=class extends Mutation{constructor(callback,...args){super(typeof callback==='function'?function(...values){if(!measurementFrozen)Reflect.apply(callback,this,values);}:callback,...args);mutationObservers.add(this);}};
  Object.defineProperty(window,'__harnessFreezeMeasurement',{value:()=>{
   measurementFrozen=true;
   const result={timeouts:timeouts.size,intervals:intervals.size,animation_frames:frames.size,intersection_observers:observers.size,resize_observers:resizeObservers.size,mutation_observers:mutationObservers.size,message_channels:messageChannels.size,message_channel_callbacks_suspended:true,live_transports:liveTransports.size,live_transport_callbacks_suspended:true,implicit_focus_scrolling_suspended:true};
   for(const id of timeouts)clearTimeout(id);for(const id of intervals)clearInterval(id);for(const id of frames)cancelAnimationFrame(id);for(const observer of [...observers,...resizeObservers,...mutationObservers])observer.disconnect();
   Object.assign(window,native);
   for(const [owner,name,value] of scrolling)owner[name]=value;
   // Keep observer gates installed: a pending hydration promise can construct
   // new observers after the acquired ones were disconnected.
   // Measurement scrolling documents an already acquired state; it must not
   // trigger navigation hiding, autoplay or newly initialized lazy widgets.
   // Offscreen content-visibility regions can create CSS animations only when
   // the measurement scroll reveals them. Pause those future animations too.
   const style=document.createElement('style');style.dataset.harnessMeasurementFreeze='v3';
   style.textContent='*,*::before,*::after{animation-play-state:paused!important;transition-property:none!important;}';
   (document.head||document.documentElement).append(style);
   const animations=document.getAnimations();for(const animation of animations)animation.pause();
   // SVG SMIL timelines are independent of timers and the Web Animations API.
   // Pause their acquired time without deleting authored animation elements.
   const svgTimelines=[...document.querySelectorAll('svg')].filter(svg=>typeof svg.pauseAnimations==='function');
   for(const svg of svgTimelines)svg.pauseAnimations();
   const animate=Element.prototype.animate;
   Element.prototype.animate=function(...args){const animation=animate.apply(this,args);animation.pause();return animation;};
   return {...result,animations:animations.length,svg_animation_timelines:svgTimelines.length,svg_animations_suspended:true,future_animations_suspended:true,scroll_callbacks_suspended:true,resize_callbacks_suspended:true,hover_callbacks_suspended:true};
  },writable:false,configurable:false});
 },holdRotations);
}
async function runHeldTimers(page){
 const frames=[];
 for(const frame of page.frames())frames.push(await frame.evaluate(()=>window.__harnessRunHeldTimers?.()).catch(()=>null));
 return {version:ROTATION_VERSION,...frames.filter(Boolean).reduce((sum,f)=>{for(const [k,v] of Object.entries(f))sum[k]=(sum[k]||0)+v;return sum;},{})};
}
// Traversing the page starts the entrance effects of its sections. Freezing then
// records text at a tenth of its opacity, as contrast failures that no reader meets.
// Let finite fades end first; endless, scroll-driven and longer ones are frozen as they are.
async function settleFades(page){
 return page.evaluate(async limit=>{
  const started=performance.now(),left=()=>limit-(performance.now()-started),awaited=new Set();
  const frames=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  const pending=()=>document.getAnimations().filter(a=>{
   if(a.playState!=='running'||!(a.timeline instanceof DocumentTimeline)||!(a.playbackRate>0)||!a.effect?.getKeyframes)return false;
   if(!a.effect.getKeyframes().some(frame=>'opacity' in frame))return false;
   return (a.effect.getComputedTiming().endTime-(a.currentTime||0))/a.playbackRate<=left();
  });
  await frames();
  for(let fades=pending();fades.length&&left()>0;fades=pending()){
   for(const fade of fades)awaited.add(fade);
   let timer;
   await Promise.race([Promise.all(fades.map(a=>a.finished.catch(()=>{}))),new Promise(resolve=>timer=setTimeout(resolve,left()))]);
   clearTimeout(timer);await frames();
  }
  // Scripts also fade by writing inline opacity as the page scrolls: back at the top, docker.com
  // needs about two seconds to bring its heading back, and it was frozen invisible. Wait until
  // the opacities on screen stop changing; one that never stops is frozen at the limit.
  const written=()=>new Map([...document.querySelectorAll('[style*="opacity"]')].filter(e=>{
   const box=e.getBoundingClientRect();return box.width&&box.height&&box.bottom>0&&box.top<innerHeight;
  }).map(e=>[e,e.style.opacity]));
  const scriptStarted=performance.now(),changing=new Set();let still=0;
  for(let last=written();still<2&&performance.now()-scriptStarted<limit;){
   await new Promise(resolve=>setTimeout(resolve,150));
   const now=written(),moved=[...now].filter(([e,value])=>last.has(e)&&last.get(e)!==value);
   for(const [e] of moved)changing.add(e);
   still=moved.length?0:still+1;last=now;
  }
  return {fades_awaited:awaited.size,script_fades_awaited:changing.size,script_fades_settled:still>=2,
   fade_wait_ms:Math.round(performance.now()-started)};
 },FADE_WAIT_MS);
}
// Freezing gives the main document its native timers back; embedded frames keep the held ones.
// Axe waits in each frame for its media with a ten-second timer: held, the audit never ended
//. The timers already held stay held, so no slide moves.
async function releaseFrameTimers(page){
 for(const frame of page.frames())if(frame!==page.mainFrame())await frame.evaluate(()=>window.__harnessReleaseTimers?.()).catch(()=>{});
}
async function freeze(page){
 // Measurement scrolling must not create hover states under the browser pointer.
 await page.mouse.move(-1,-1);
 const shown_sections=await require('./lazy_exploration').holdShown(page);
 const fades=await settleFades(page);
 const frozen=await page.evaluate(()=>window.__harnessFreezeMeasurement());
 await releaseFrameTimers(page);
 const settled=await page.evaluate(async()=>{
  // Resolve pending compositor pauses before recording the first phase. Reading
  // offscreen styles also initializes content-visibility animation timelines.
  for(const element of document.querySelectorAll('*')){element.getBoundingClientRect();getComputedStyle(element).opacity;}
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  const animations=document.getAnimations();for(const animation of animations)animation.pause();
  // An inactive ScrollTimeline can leave pause().ready pending forever.
  // Bound that compositor wait; subsequent document/paint phase checks still
  // reject drift. Never claim that an unresolved pause has settled.
  let timer;
  const resolved=await Promise.race([
   Promise.all(animations.map(animation=>animation.ready.catch(()=>{}))).then(()=>true),
   new Promise(resolve=>timer=setTimeout(()=>resolve(false),1000))
  ]);clearTimeout(timer);
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  return {animation_pause_settled:resolved&&animations.every(a=>!a.pending),
   animation_pause_wait_ms:1000,pending_animation_pauses:animations.filter(a=>a.pending).length};
 });
 return {version:VERSION,shown_sections,...fades,...frozen,...settled};
}
module.exports={VERSION,ROTATION_VERSION,install,runHeldTimers,freeze};
