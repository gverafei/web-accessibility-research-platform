'use strict';
const crypto=require('node:crypto');
const {requestedUrl}=require('./frozen_media');
const VERSION='declared-image-resources-v6';
// v6: a regenerated page showed broken pictures that its original page names and the web serves, because
// they were never saved. Pages with many pictures passed the old limits (200, one at a time, 60 s), and
// srcset variants, url(...) values, social pictures and script data without a file extension were not read.
const MAX_IMAGES=800,MAX_MS=60000,PARALLEL=6;
const entities=value=>value.replace(/&(?:amp|#0*38|#x0*26);/gi,'&').replace(/&(?:quot|#0*34|#x0*22);/gi,'"').replace(/&(?:apos|#0*39|#x0*27);/gi,"'");
// Every other way a page names a picture. The least likely to be shown come last: the limits cut from the end.
function named(document){
 const found=[],text=document.replace(/\\+u0026/gi,'&').replace(/\\+\//g,'/').replace(/\\+"/g,'"');
 const scripted=/"([A-Za-z_-]*(?:image|img|poster|thumb|photo|picture|logo|icon|banner)[A-Za-z_-]*|src)"\s*:\s*"((?:https?:\/\/|\/)[^"<>\s\\]+)"/gi;
 for(const match of text.matchAll(scripted)){
  // "src" alone may be a script or a frame: it counts when its own object also has an "alt".
  const end=match.index+match[0].length,before=text.slice(Math.max(0,match.index-300),match.index),after=text.slice(end,end+300);
  if(match[1].toLowerCase()==='src'&&!/"alt"\s*:/.test(before.slice(before.lastIndexOf('{')+1)+after.split('}')[0]))continue;
  if(!/\.(?:m?js|css|html?|php|json|xml|mp4|webm|m3u8|mp3|pdf)(?:[?#]|$)/i.test(match[2]))found.push(entities(match[2]));
 }
 for(const [tag] of document.matchAll(/<(?:meta|link)\s[^<>]*>/gi)){
  const value=name=>entities(new RegExp('\\s'+name+'\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\')','i').exec(tag)?.slice(1).find(v=>v!==undefined)||'');
  if(/^<meta/i.test(tag)&&/^(?:og:image(?::url|:secure_url)?|twitter:image(?::src)?)$/i.test(value('property')||value('name')))found.push(value('content'));
  if(/^<link/i.test(tag)&&/^image$/i.test(value('as')))found.push(value('href'));
 }
 for(const match of entities(document).matchAll(/url\(\s*(?:"([^"<>]+)"|'([^'<>]+)'|([^"'()<>\s]+))\s*\)/gi)){
  const value=match[1]||match[2]||match[3];
  if(!/\.(?:woff2?|ttf|otf|eot|css)(?:[?#]|$)/i.test(value))found.push(value);
 }
 for(const match of document.matchAll(/\s(?:data-[a-z-]*)?(?:image)?srcset\s*=\s*(?:"([^"]+)"|'([^']+)')/gi)){
  // A comma ends a candidate only before a space or after its descriptor: addresses may contain commas.
  for(const [,url] of entities(match[1]||match[2]).matchAll(/(?:^|,\s*|\s,)\s*([^\s,][^\s]*[^\s,])(?:\s+[\d.]+[wx])?(?=\s*(?:,|$))/g))found.push(url);
 }
 return found.filter(value=>value&&!/^(?:data|blob|about|javascript|file):|^#/i.test(value));
}
// Capture only image URLs declared by the acquired document. This neither
// executes widgets nor follows links, APIs, forms or arbitrary script strings.
function urls(document,base){
 // A secure page asks for its images over HTTPS even when it says http.
 const found={list:new Set(),add(url){this.list.add(requestedUrl(url,base));}};
 if(Array.isArray(document)){
  for(const value of document){if(typeof value!=='string'||!value)continue;try{const url=new URL(value,base);if(['http:','https:'].includes(url.protocol)&&!url.username&&!url.password)found.add(url.href);}catch{}}
  return [...found.list];
 }
 for(const match of document.matchAll(/["']((?:https?:\/\/|\/)[^"'<>\s]+\.(?:png|jpe?g|webp|gif|svg|avif)(?:\?[^"'<>\s]*)?)["']/gi)){
  try{const url=new URL(match[1].replace(/&amp;/g,'&').replace(/\\\//g,'/'),base);if(['http:','https:'].includes(url.protocol)&&!url.username&&!url.password)found.add(url.href);}catch{}
 }
 // A lazy loader may declare a path without a leading slash (data-src="img/photo.png"). Only
 // data-*src attributes of a tag are read, so a relative path in a script is still ignored.
 const declared=document.match(/<base\s[^>]*?href\s*=\s*["']([^"']+)["']/i);
 let root=base;try{if(declared)root=new URL(declared[1].replace(/&amp;/g,'&'),base).href;}catch{}
 for(const [tag] of document.matchAll(/<[a-z][^<>]*\sdata-[^<>]*>/gi)){
  for(const match of tag.matchAll(/\sdata-(?:[a-z-]+-)?(?:src|original)\s*=\s*["'](?![a-z][a-z0-9+.-]*:|\/|#)([^"'<>\s]+\.(?:png|jpe?g|webp|gif|svg|avif)(?:\?[^"'<>\s]*)?)["']/gi)){
   try{const url=new URL(match[1].replace(/&amp;/g,'&'),root);if(['http:','https:'].includes(url.protocol)&&!url.username&&!url.password)found.add(url.href);}catch{}
  }
 }
 for(const value of named(document))try{const url=new URL(value,root);if(['http:','https:'].includes(url.protocol)&&!url.username&&!url.password)found.add(url.href);}catch{}
 return [...found.list];
}
// Some servers send a picture without saying its type: its first bytes tell.
function signed(body){
 const start=body.subarray(0,12).toString('latin1');
 if(start.startsWith('RIFF')&&start.slice(8)==='WEBP')return 'image/webp';
 if(/^ftypavi[fs]$/.test(start.slice(4)))return 'image/avif';
 return start.startsWith('\x89PNG')?'image/png':start.startsWith('\xff\xd8\xff')?'image/jpeg':start.startsWith('GIF8')?'image/gif':'';
}
async function complete(document,base,assets,errors,fetch,validate,reserve,state={attempted:new Set(),elapsed_ms:0}){
 let total=assets.reduce((n,a)=>n+Buffer.from(a.body,'base64').length,0);
 const missing=urls(document,base).filter(url=>!state.attempted.has(url)&&!assets.some(a=>a.url===url||a.declared_capture?.requested_url===url||a.redirect_chain?.some(r=>r.from===url)));
 const remaining=Math.max(0,MAX_IMAGES-state.attempted.size);
 if(missing.length>remaining)errors.push({kind:'declared_image_limit',reason:'More than '+MAX_IMAGES+' missing declared images; bounded recovery only'});
 const started=Date.now(),deadline=started+Math.max(0,MAX_MS-state.elapsed_ms);
 const queue=missing.slice(0,remaining);let stopped=false;
 const worker=async()=>{while(queue.length&&!stopped){
  if(Date.now()>=deadline||total>=require('./evidence_limits').TOTAL_RESOURCE_BYTES){stopped=true;errors.push({kind:'declared_image_limit',reason:'Declared image recovery reached its time or aggregate byte limit'});break;}
  const requested=queue.shift();
  state.attempted.add(requested);
  try{
   let current=requested,result;const chain=[];
   for(let hop=0;hop<6;hop++){
    await validate(current);result=await fetch(current,require('./evidence_limits').IMAGE_BYTES);
    if(result.status>=300&&result.status<400&&result.headers.location){
     const next=new URL(result.headers.location,current).href;
     chain.push({from:current,to:next,status:result.status,headers:Object.fromEntries(Object.entries(result.headers).filter(([key])=>['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy','content-security-policy'].includes(key)))});current=next;continue;
    }
    break;
   }
   const mime=result.headers['content-type']||signed(result.body);
   if(result.status!==200||!/^image\//i.test(mime))throw Error('Declared image did not return an image body');
   const body=result.body;
   if(!body.length||body.length>require('./evidence_limits').resourceLimit(mime)||total+body.length>require('./evidence_limits').TOTAL_RESOURCE_BYTES)throw Error('Declared image capture budget');
   if(reserve)reserve(body.length);
   total+=body.length;
   assets.push({url:current,mime,http_status:200,body:body.toString('base64'),sha256:crypto.createHash('sha256').update(body).digest('hex'),
    redirect_chain:chain,headers:Object.fromEntries(Object.entries(result.headers).filter(([key])=>['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy','content-security-policy'].includes(key))),
    declared_capture:{version:VERSION,requested_url:requested,final_url:current,bytes:body.length}});
  }catch(error){errors.push({url:requested,kind:'declared_image_unavailable',reason:error.message});}
 }};
 try{await Promise.all(Array.from({length:PARALLEL},worker));}finally{state.elapsed_ms+=Date.now()-started;}
 return {assets,errors,bytes:total};
}
module.exports={VERSION,MAX_IMAGES,MAX_MS,urls,complete};
