'use strict';
// A script that loads on its own (async, or inserted by another one) reached the original after the
// scripts of the document, but the copy answers at once and it could run first. The search box of
// one site changes Array.prototype: when it ran before the slider, the banner never started.
// Those scripts wait until the copy's document has been read. The wait has a limit for the whole
// document: a script that the reading itself needs is late only once.
const VERSION='recorded-script-order-v1';
const LIMIT_MS=3000;
const ATTRIBUTE=name=>new RegExp('\\s'+name+'(?:\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\'|([^\\s>]+)))?(?=[\\s>/]|$)','i');
const attribute=(tag,name)=>{const found=tag.match(ATTRIBUTE(name));return found&&(found[1]??found[2]??found[3]??'');};
function lateScripts(html,assets,base){
 const own=new Set();
 for(const [tag] of html.replace(/<!--[\s\S]*?-->/g,'').matchAll(/<script\b(?:"[^"]*"|'[^']*'|[^'">])*>/gi)){
  const type=attribute(tag,'type'),src=attribute(tag,'src');
  // The imports of a module are part of the reading of the document, and nothing names them.
  if(/^module$/i.test(type||''))return new Set();
  if(!src||attribute(tag,'async')!==null)continue;
  try{own.add(new URL(src.replace(/&amp;/g,'&'),base).href);}catch{/* Not an address. */}
 }
 const sequence=asset=>Number.isSafeInteger(asset?.native_response_sequence)?asset.native_response_sequence:null;
 const known=[...own].map(url=>sequence(assets.get(url))).filter(Boolean);
 if(!known.length)return new Set();
 const last=Math.max(...known);
 return new Set([...assets].filter(([url,asset])=>!own.has(url)&&/script/i.test(asset.mime||'')&&sequence(asset)>last).map(([url])=>url));
}
function hold(html,assets,base){
 const late=lateScripts(html,assets,base),waited=new Set();let release,expired=false;
 const read=new Promise(resolve=>{release=resolve;});let timer=null;
 return {
  // Called right after the document is written; its promise ends when the document has been read.
  start(page){
   timer=setTimeout(()=>{expired=true;release();},LIMIT_MS);
   page.evaluate(()=>window.__a11yHarnessDocumentRead).catch(()=>{}).then(release);
  },
  async turn(url){if(late.has(url)){waited.add(url);await read;}},
  finish(){clearTimeout(timer);release();return {version:VERSION,late_scripts:late.size,scripts_that_waited:waited.size,limit_reached:expired};}
 };
}
module.exports={VERSION,hold,lateScripts};
