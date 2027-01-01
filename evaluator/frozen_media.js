'use strict';
const crypto=require('node:crypto');
const VERSION='frozen-media-ranges-v13';
// A page with many large videos (letsdeel.com, eight MP4s of 20-48 MB) left the last ones without
// bytes. Once a page's resources reach AMPLE_RESOURCE_BYTES, a video larger than the limit keeps 4 MB.
// Until then it keeps the whole prefix: at 21 Mbit/s, 4 MB are 1.5 s, and a player that waits for
// bytes that were not recorded never completes the seek to the observed frame.
const BOUNDED_PREFIX_BYTES=4000000;
const AMPLE_RESOURCE_BYTES=48000000;
// A slow server does not deliver 8 MB before the time limit, and the
// video was lost whole. A paused video needs little more than its index and first frames.
const SLOW_PREFIX_BYTES=2000000;
// Some servers announce ranges and still send the whole file (one site, 42 MB). The part that was
// asked for is cut from it, so the video is kept as the bounded prefix that any other server sends.
function cutRange(status,headers,body,range,limit){
 const start=Number(/^bytes=(\d+)-/.exec(range||'')?.[1]);
 if(status!==200||!Number.isSafeInteger(start)||start>=body.length||body.length<=limit||!isMedia(headers['content-type']))return null;
 const part=body.subarray(start,start+limit);
 return {status:206,headers:{...headers,'content-range':`bytes ${start}-${start+part.length-1}/${body.length}`},body:part};
}
const timedOut=error=>/tim(?:ed|e) ?out/i.test(error.message);
async function fetchPrefix(fetch,url,limit){
 try{return await fetch(url,limit);}
 catch(error){if(!timedOut(error)||limit<=SLOW_PREFIX_BYTES)throw error;return fetch(url,SLOW_PREFIX_BYTES);}
}
// An MP4 larger than the per-resource limit is kept as a
// bounded prefix. When its index (moov) follows the sample data, the player
// asks for the file's tail before it can decode (letsdeel.com). Walking the
// top-level ISO-BMFF boxes of the prefix gives the exact offset where the
// boxes after the sample data begin; only that tail is requested.
function mp4TailStart(body,total){
 if(body.length<16||body.toString('latin1',4,8)!=='ftyp')return null;
 let offset=0;
 while(offset+8<=body.length){
  let size=body.readUInt32BE(offset);const type=body.toString('latin1',offset+4,offset+8);
  if(!/^[\x20-\x7e]{4}$/.test(type))return null;
  if(size===1){if(offset+16>body.length)return null;size=Number(body.readBigUInt64BE(offset+8));}
  if(size<8||!Number.isSafeInteger(size))return null;
  offset+=size;
 }
 // Chromium's media cache reads 32 KiB blocks, so the player asks for the
 // block that contains the first index byte (29065216 for a moov at 29072935).
 // Start at the enclosing 1 MiB boundary, a multiple of that block size.
 return offset<total?Math.max(0,offset-offset%1048576):null;
}
// The same for WebM: its index (Cues) may follow every cluster, and the player asks for it before
// it can seek to the observed frame (ibero.mx). The SeekHead at the start gives its exact place.
function webmTailStart(body,total){
 const number=(offset,keepMarker)=>{
  const first=body[offset];if(!first)return null;
  const length=Math.clz32(first)-23;if(offset+length>body.length)return null;
  let value=keepMarker?first:first&(0xff>>length);
  for(let i=1;i<length;i++)value=value*256+body[offset+i];
  return {value,next:offset+length};
 };
 const element=offset=>{const id=number(offset,true),size=id&&number(id.next,false);return size?{id:id.value,start:size.next,end:size.next+size.value}:null;};
 const header=element(0);if(header?.id!==0x1a45dfa3)return null;
 const segment=element(header.end);if(segment?.id!==0x18538067)return null;
 const children=(parent,limit)=>{const list=[];for(let offset=parent.start;offset<Math.min(parent.end,body.length)&&list.length<limit;){const item=element(offset);if(!item)break;list.push(item);offset=item.end;}return list;};
 const head=children(segment,10).find(item=>item.id===0x114d9b74);if(!head||head.end>body.length)return null;
 for(const seek of children(head,50)){
  const fields=children(seek,5),read=id=>{const field=fields.find(item=>item.id===id);return field?[...body.subarray(field.start,field.end)].reduce((n,byte)=>n*256+byte,0):null;};
  if(seek.id!==0x4dbb||read(0x53ab)!==0x1c53bb6b)continue;
  const offset=segment.start+read(0x53ac);
  return Number.isSafeInteger(offset)&&offset>=body.length&&offset<total?offset-offset%1048576:null;
 }
 return null;
}
const isMp4=mime=>/^(video\/(mp4|quicktime)|audio\/mp4)(;|$)/i.test(mime);
function indexTailStart(mime,body,total){
 if(isMp4(mime))return mp4TailStart(body,total);
 return /^(video|audio)\/webm(;|$)/i.test(mime)?webmTailStart(body,total):null;
}
// A fragmented MP4 has no single index: the player reads the header of every fragment before it shows
// a frame (one site, 39 fragments in 52 MB). Those headers are kept, not the samples. The
// player reads whole 32 KiB blocks, so each piece starts at a block and covers a full read.
const FRAGMENT_PIECE_BYTES=65536,FRAGMENT_LIMIT=400,FRAGMENT_TIME_MS=60000;
async function mp4FragmentHeaders(body,total,read){
 const pieces=[],deadline=Date.now()+FRAGMENT_TIME_MS;let offset=0,start=0,bytes=body,fragmented=false;
 if(body.length<16||body.toString('latin1',4,8)!=='ftyp')return pieces;
 while(offset<total){
  if(offset+16>start+bytes.length){
   if(!fragmented)return [];
   if(pieces.length>=FRAGMENT_LIMIT||Date.now()>deadline)throw Error('Media fragment headers beyond the capture budget');
   start=offset-offset%32768;const piece=await read(start,Math.min(FRAGMENT_PIECE_BYTES,total-start));bytes=piece.body;pieces.push({start,...piece});
   if(offset+8>start+bytes.length)throw Error('Incomplete media fragment header');
  }
  const at=offset-start;let size=bytes.readUInt32BE(at);const type=bytes.toString('latin1',at+4,at+8);
  if(size===1&&at+16<=bytes.length)size=Number(bytes.readBigUInt64BE(at+8));
  if(size<8||!Number.isSafeInteger(size)||!/^[\x20-\x7e]{4}$/.test(type))throw Error('Invalid media fragment header');
  if(type==='moof')fragmented=true;
  offset+=size;
 }
 return pieces;
}
// A browser asks for the media of a secure page over HTTPS even when the page says http
// (one site, whose server does not answer over HTTP).
function requestedUrl(value,pageUrl){const u=new URL(value);if(u.protocol==='http:'&&/^https:/.test(pageUrl||''))u.protocol='https:';return u.href;}
function transportUrl(value){const u=new URL(value);if(['http:','https:'].includes(u.protocol))u.hash='';return u.href;}
const isHls=m=>/^(application|audio)\/(vnd\.apple\.mpegurl|x-mpegurl|mpegurl)(?:\s*;|$)/i.test(m||'');
const isMedia=m=>/^(video|audio)\//i.test(m||'');
function fragment(asset){
 const match=/^bytes (\d+)-(\d+)\/(\d+)$/.exec(asset.headers?.['content-range']||'');
 if(asset.http_status!==206||!match)throw Error('Frozen partial media lacks its original range');
 const [start,end,total]=match.slice(1).map(Number);
 if(![start,end,total].every(Number.isSafeInteger)||start>end||end>=total||end-start+1!==asset.body.length)throw Error('Invalid frozen partial media range');
 return {start,end,total,body:asset.body};
}
function assemble(records){
 const full=records.filter(a=>a.http_status!==206),parts=records.filter(a=>a.http_status===206).map(fragment);
 if(full.length){
  const chosen=full[full.length-1];
  if(full.some(a=>!a.body.equals(chosen.body))||parts.some(p=>p.total!==chosen.body.length||!p.body.equals(chosen.body.subarray(p.start,p.end+1))))throw Error('Conflicting frozen media bytes');
  return chosen;
 }
 parts.sort((a,b)=>a.start-b.start);const segments=[];
 for(const part of parts){
  if(part.total!==parts[0].total)throw Error('Conflicting frozen media lengths');
  const prev=segments.at(-1);
  if(!prev||part.start>prev.end+1){segments.push({...part});continue;}
  const overlap=Math.min(prev.end,part.end)-part.start+1;
  if(overlap>0&&!prev.body.subarray(part.start-prev.start,part.start-prev.start+overlap).equals(part.body.subarray(0,overlap)))throw Error('Conflicting frozen media overlap');
  if(part.end>prev.end){prev.body=Buffer.concat([prev.body,part.body.subarray(Math.max(0,overlap))]);prev.end=part.end;}
 }
 return {...records.at(-1),fragments:segments,total:parts[0]?.total};
}
// A request for bytes past a bounded prefix asks for
// evidence that was never recorded. Answering 416 makes Chromium raise a media
// network error some time after the first frame, so whether a replay passed
// depended on when it was observed (letsdeel.com). The replay instead leaves
// such a request unanswered, as a stalled network would: no bytes are invented
// and the recorded frames stay decodable.
function unrecordedRange(asset,range){
 if(!asset?.fragments||!range)return false;
 const m=/^bytes=(\d+)-(\d*)$/.exec(range);if(!m)return false;
 const start=Number(m[1]);
 return Number.isSafeInteger(start)&&start<asset.total&&!asset.fragments.some(p=>p.start<=start&&p.end>=start);
}
// The browser hands every text response over as UTF-8, whatever its server declared. Served again under
// the old name, its accents were read twice (one site, a block of events in iso-8859-1).
function servedType(asset){
 const mime=asset.mime||'';
 if(!/^(?:text\/|application\/(?:javascript|x-javascript|json|xml|xhtml))/i.test(mime)||!asset.body?.some(byte=>byte>127))return asset.mime;
 try{new TextDecoder('utf-8',{fatal:true}).decode(asset.body);}catch{return asset.mime;}
 return mime.split(';')[0].trim()+'; charset=utf-8';
}
function response(asset,range){
 if(asset.body_representation?.kind==='unsupported_encoded_range')throw Error('Encoded partial response cannot supply logical byte offsets');
 if(asset.http_status===206&&!asset.fragments)asset=assemble([asset]);
 if(asset.fragments){
  const headers={...asset.headers,'content-type':asset.mime,'accept-ranges':'bytes'};delete headers['content-range'];delete headers['content-length'];
  const invalid=()=>({status:416,headers:{...headers,'content-range':'bytes */'+asset.total},body:Buffer.alloc(0)});
  let start,end;
  if(!range){start=asset.fragments[0].start;end=asset.fragments[0].end;}
  else{const m=/^bytes=(\d*)-(\d*)$/.exec(range);if(!m||(!m[1]&&!m[2]))return invalid();start=m[1]?Number(m[1]):Math.max(0,asset.total-Number(m[2]));end=m[1]?(m[2]?Number(m[2]):asset.total-1):asset.total-1;}
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end||start>=asset.total)return invalid();
  const part=asset.fragments.find(p=>p.start<=start&&p.end>=start);if(!part)return invalid();end=Math.min(end,part.end,asset.total-1);
  const body=part.body.subarray(start-part.start,end-part.start+1);
  return {status:206,headers:{...headers,'content-range':`bytes ${start}-${end}/${asset.total}`,'content-length':String(body.length)},body};
 }
 const body=asset.body,headers={...asset.headers,'content-type':servedType(asset)};delete headers['content-range'];delete headers['content-length'];
 if(!range||!isMedia(asset.mime))return {status:200,headers:{...headers,'content-length':String(body.length)},body};
 const m=/^bytes=(\d*)-(\d*)$/.exec(range);
 if(!m||(!m[1]&&!m[2]))return {status:416,headers:{...headers,'content-range':'bytes */'+body.length},body:Buffer.alloc(0)};
 let start=m[1]?Number(m[1]):Math.max(0,body.length-Number(m[2]));
 let end=m[1]?(m[2]?Number(m[2]):body.length-1):body.length-1;
 end=Math.min(end,body.length-1);
 if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end||start>=body.length)return {status:416,headers:{...headers,'content-range':'bytes */'+body.length},body:Buffer.alloc(0)};
 const part=body.subarray(start,end+1);return {status:206,headers:{...headers,'accept-ranges':'bytes','content-range':`bytes ${start}-${end}/${body.length}`,'content-length':String(part.length)},body:part};
}
async function complete(assets,errors,fetch,validate,attempted=new Set(),observed=[],reserve,selectedOnly=false){
 const partial=new Map();for(const a of assets)if(!selectedOnly&&isMedia(a.mime)&&a.http_status===206)partial.set(transportUrl(a.url),a);
 for(const a of observed)if(isMedia(a.mime)&&!partial.has(transportUrl(a.url)))partial.set(transportUrl(a.url),a);
 let total=assets.reduce((n,a)=>n+Buffer.from(a.body,'base64').length,0);
 for(const [url,a]of partial){
  if(assets.some(v=>v.http_status===200&&(transportUrl(v.url)===url||v.redirect_chain?.some(r=>transportUrl(r.from)===url))))continue;
  if(attempted.has(url))continue;attempted.add(url);
  try{
   let current=url,result;const chain=[];
   for(let hop=0;hop<6;hop++){
    await validate(current);result=await fetchPrefix(fetch,current,require('./evidence_limits').resourceLimit(a.mime));
    if(result.status>=300&&result.status<400&&result.headers.location){const next=new URL(result.headers.location,current).href;chain.push({from:current,to:next,status:result.status,headers:Object.fromEntries(Object.entries(result.headers).filter(([key])=>['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy','content-security-policy'].includes(key)))});current=next;continue;}
    break;
   }
   const actualMime=result.headers['content-type']||a.mime;
   if(a.observed_kind&&!new RegExp('^'+a.observed_kind.toLowerCase()+'/','i').test(actualMime)&&!isHls(actualMime))throw Error('Observed loaded media did not return matching media MIME');
   const limit=require('./evidence_limits').resourceLimit(actualMime);let body=result.body;
   let match=/^bytes 0-(\d+)\/(\d+)$/.exec(result.headers['content-range']||'');
   if(result.status===206&&match&&Number(match[2])>body.length&&body.length>BOUNDED_PREFIX_BYTES&&total+body.length>AMPLE_RESOURCE_BYTES&&!isHls(actualMime)){
    body=body.subarray(0,BOUNDED_PREFIX_BYTES);result.headers={...result.headers,'content-range':`bytes 0-${BOUNDED_PREFIX_BYTES-1}/${match[2]}`};
    match=/^bytes 0-(\d+)\/(\d+)$/.exec(result.headers['content-range']);
   }
   if(!body.length||body.length>limit||total+body.length>require('./evidence_limits').TOTAL_RESOURCE_BYTES)throw Error('media capture budget');
   if(isHls(actualMime)){
    if(!body.toString('utf8').startsWith('#EXTM3U\n')&&!body.toString('utf8').startsWith('#EXTM3U\r\n'))throw Error('Observed HLS media lacks a valid playlist signature');
    if(result.status!==200&&!(result.status===206&&match&&Number(match[1])+1===body.length&&Number(match[2])===body.length))throw Error('Observed HLS playlist is incomplete');
   }
   if(result.status===206&&!(match&&Number(match[1])+1===body.length&&Number(match[2])===body.length)){
    fragment({http_status:206,headers:result.headers,body});if(reserve)reserve(body.length);total+=body.length;
    const headers={...a.headers,...Object.fromEntries(Object.entries(result.headers).filter(([key])=>['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy','content-security-policy','content-range','accept-ranges'].includes(key)))};
    assets.push({...a,url:current,redirect_chain:[...(a.redirect_chain||[]),...chain],mime:actualMime,body:body.toString('base64'),sha256:crypto.createHash('sha256').update(body).digest('hex'),headers,http_status:206,
     media_capture:{version:VERSION,requested_url:a.url,final_url:current,complete:false,bounded_fragment:true,bytes:body.length}});
    errors.push({url,reason:'Bounded recorded fragment; full playback is not captured',kind:'incomplete_media'});
    const size=match?Number(match[2]):0;
    const read=async(start,length)=>{
     if(length>limit||total+length>require('./evidence_limits').TOTAL_RESOURCE_BYTES)throw Error('Media index beyond media capture budget');
     await validate(current);const part=await fetch(current,length,'bytes='+start+'-'+(start+length-1));
     if(part.status!==206)throw Error('Media index range was not served as a range');
     fragment({http_status:206,headers:part.headers,body:part.body});
     return part;
    };
    const keep=(start,part,kind)=>{
     if(reserve)reserve(part.body.length);total+=part.body.length;
     const partHeaders={...a.headers,...Object.fromEntries(Object.entries(part.headers).filter(([key])=>['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy','content-security-policy','content-range','accept-ranges'].includes(key)))};
     assets.push({...a,url:current,redirect_chain:[...(a.redirect_chain||[]),...chain],mime:actualMime,body:part.body.toString('base64'),sha256:crypto.createHash('sha256').update(part.body).digest('hex'),headers:partHeaders,http_status:206,
      media_capture:{version:VERSION,requested_url:a.url,final_url:current,complete:false,bounded_fragment:true,...kind,start,bytes:part.body.length}});
    };
    if(match)try{
     const pieces=isMp4(actualMime)?await mp4FragmentHeaders(body,size,read):[];
     for(const piece of pieces)keep(piece.start,piece,{fragment_header:true});
     const tail=pieces.length?null:indexTailStart(actualMime,body,size);
     if(tail!==null)keep(tail,await read(tail,size-tail),{index_tail:true});
    }catch(e){errors.push({url,reason:e.message,kind:'incomplete_media'});}
    continue;
   }
   if(result.status!==200&&!(result.status===206&&match))throw Error('media response remains partial');
   if(reserve)reserve(body.length);
   total+=body.length;const headers={...a.headers,...Object.fromEntries(Object.entries(result.headers).filter(([key])=>['access-control-allow-origin','access-control-allow-credentials','cross-origin-resource-policy','content-security-policy','accept-ranges'].includes(key)))};delete headers['content-range'];delete headers['content-length'];
   assets.push({...a,url:current,redirect_chain:[...(a.redirect_chain||[]),...chain],mime:actualMime,body:body.toString('base64'),sha256:crypto.createHash('sha256').update(body).digest('hex'),headers,http_status:200,
    media_capture:{version:VERSION,requested_url:a.url,final_url:current,complete:true,bytes:body.length,partial_hashes:assets.filter(v=>v.url===url).map(v=>v.sha256)}});
  }catch(e){errors.push({url,reason:e.message,kind:'incomplete_media'});}
 }
 return {assets,errors,bytes:total};
}
async function settle(page){
 await page.waitForFunction(()=>[...document.querySelectorAll('video,audio')].filter(e=>{const r=e.getBoundingClientRect();return r.width&&r.height&&getComputedStyle(e).display!=='none';}).every(e=>e.readyState>=2||e.error),{},{timeout:3000}).catch(()=>{});
 return page.evaluate(()=>[...document.querySelectorAll('video,audio')].map(e=>{e.pause();return {kind:e.tagName,src:e.currentSrc||e.src,ready_state:e.readyState,error:e.error?.code||null,current_time:e.currentTime};}));
}
module.exports={VERSION,mp4FragmentHeaders,cutRange,requestedUrl,transportUrl,isMedia,fragment,assemble,unrecordedRange,response,complete,settle};
