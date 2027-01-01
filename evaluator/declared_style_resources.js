'use strict';
// Style sheets and fonts that a page names but its browser did not need at the capture: another format of a
// font, a style of a hidden part, a file imported by a style. A repaired or regenerated page may need them,
// and without them its frozen replay showed another font or lost its design.
const crypto=require('node:crypto');
const {requestedUrl}=require('./frozen_media');
const VERSION='declared-style-resources-v1';
const MAX_FILES=200,MAX_MS=20000,PARALLEL=6;
const FONT=/\.(?:woff2?|ttf|otf)(?:[?#]|$)/i,STYLE=/\.css(?:[?#]|$)/i;
const HEADERS=['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy'];
const kept=headers=>Object.fromEntries(Object.entries(headers).filter(([key])=>HEADERS.includes(key)));
const decode=value=>value.replace(/&(?:amp|#0*38|#x0*26);/gi,'&').replace(/&(?:quot|#0*34);/gi,'"');

function absolute(value,base,page){
 try{const url=new URL(value,base);url.hash='';
  return ['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?requestedUrl(url.href,page):null;}catch{return null;}
}
function inStyle(text,base,page){
 const found=[];
 for(const match of text.matchAll(/@import\s+(?:url\(\s*)?["']?([^"'()\s;]+)/gi))found.push(match[1]);
 for(const match of text.matchAll(/url\(\s*["']?([^"'()\s]+)["']?\s*\)/gi))if(FONT.test(match[1])||STYLE.test(match[1]))found.push(match[1]);
 return found.map(value=>absolute(value,base,page)).filter(Boolean);
}
function inDocument(document,page){
 const declared=/<base\s[^>]*?href\s*=\s*["']([^"']+)["']/i.exec(document);
 const base=declared&&absolute(decode(declared[1]),page,page)||page,found=[];
 for(const [tag] of document.matchAll(/<link\s[^<>]*>/gi)){
  const href=/\shref\s*=\s*(?:"([^"]*)"|'([^']*)')/i.exec(tag),value=href&&decode(href[1]||href[2]||'');
  if(value&&(/\srel\s*=\s*["']?[^"'>]*stylesheet/i.test(tag)||/\sas\s*=\s*["']?(?:style|font)/i.test(tag)))found.push(absolute(value,base,page));
 }
 for(const match of document.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi))found.push(...inStyle(match[1],base,page));
 return found.filter(Boolean);
}
async function complete(document,page,assets,errors,fetch,validate,reserve){
 const known=new Set(assets.flatMap(a=>[a.url,a.declared_capture?.requested_url,...(a.redirect_chain||[]).map(r=>r.from)]));
 const queue=[],deadline=Date.now()+MAX_MS;let attempted=0,limited=false;
 const add=urls=>{for(const url of urls)if(!known.has(url)){known.add(url);queue.push(url);}};
 add(inDocument(document,page));
 for(const asset of [...assets])if(/^text\/css/i.test(asset.mime||''))add(inStyle(Buffer.from(asset.body,'base64').toString('utf8'),asset.url,page));
 const one=async requested=>{
  try{
   let current=requested,result;const chain=[];
   for(let hop=0;hop<6;hop++){
    await validate(current);result=await fetch(current,require('./evidence_limits').resourceLimit('text/css'));
    if(result.status<300||result.status>=400||!result.headers.location)break;
    const next=new URL(result.headers.location,current).href;
    chain.push({from:current,to:next,status:result.status,headers:kept(result.headers)});current=next;
   }
   const mime=result.headers['content-type']||'',style=/^text\/css/i.test(mime);
   if(result.status!==200||!(style||/font/i.test(mime)||/^application\/octet-stream/i.test(mime)&&FONT.test(requested)))throw Error('Declared file is not a style sheet or a font');
   if(!result.body.length||result.body.length>require('./evidence_limits').resourceLimit(style?'text/css':mime))throw Error('Declared style or font size limit');
   if(reserve)reserve(result.body.length);
   assets.push({url:current,mime,http_status:200,body:result.body.toString('base64'),sha256:crypto.createHash('sha256').update(result.body).digest('hex'),
    redirect_chain:chain,headers:kept(result.headers),declared_capture:{version:VERSION,requested_url:requested,final_url:current,bytes:result.body.length}});
   if(style)add(inStyle(result.body.toString('utf8'),current,page));
  }catch(error){errors.push({url:requested,kind:'declared_style_unavailable',reason:error.message});}
 };
 // In rounds: a recovered style can name more files.
 while(queue.length&&!limited){
  if(attempted>=MAX_FILES||Date.now()>=deadline){limited=true;errors.push({kind:'declared_style_limit',reason:'Style and font recovery reached its limit'});break;}
  const round=queue.splice(0,Math.min(PARALLEL,MAX_FILES-attempted));attempted+=round.length;
  await Promise.all(round.map(one));
 }
 return {assets,errors};
}
module.exports={VERSION,MAX_FILES,inStyle,inDocument,complete};
