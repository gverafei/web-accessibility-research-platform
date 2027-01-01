'use strict';
// Google Maps and other widgets ask for their data with POST. The copy kept only GET
// responses, so the map stayed empty. The answers that the page received are kept with it and served
// again to the same question. Nothing is sent to any server, and a question without an answer stays blocked.
const crypto=require('node:crypto');
const VERSION='recorded-post-answers-v1';
const MAX_ANSWERS=200,MAX_BYTES=2000000,MAX_TOTAL=8000000;
const HEADERS=['access-control-allow-origin','access-control-allow-credentials','access-control-expose-headers'];
const sha=value=>crypto.createHash('sha256').update(value).digest('hex');
// A replay may ask with another time, random identifier or decimal of a position.
const shape=body=>sha(body.toString('latin1').replace(/-{2,}WebKitFormBoundary\w+/g,'boundary').replace(/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/gi,'id').replace(/\d+/g,'0'));
function collect(page){
 const answers=[],tasks=[];let sequence=0,total=0;
 const listener=response=>{
  const request=response.request();
  if(request.method()!=='POST'||response.status()!==200||tasks.length>=MAX_ANSWERS)return;
  const order=++sequence;
  tasks.push((async()=>{
   let timer;
   try{
    const asked=request.postDataBuffer()||Buffer.alloc(0),headers=response.headers();
    const body=await Promise.race([response.body(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('answer timeout')),15000);})]);
    if(body.length>MAX_BYTES||total+body.length>MAX_TOTAL)return;
    total+=body.length;
    answers.push({version:VERSION,url:response.url(),order,request_sha256:sha(asked),request_shape:shape(asked),mime:headers['content-type']||'',
     headers:Object.fromEntries(Object.entries(headers).filter(([name])=>HEADERS.includes(name))),body:body.toString('base64'),sha256:sha(body)});
   }catch{/* An answer that cannot be read is a question that stays blocked. */}finally{clearTimeout(timer);}
  })());
 };
 page.on('response',listener);
 return {async finish(close=true){if(close)page.off('response',listener);await Promise.allSettled(tasks);return answers.slice().sort((a,b)=>a.order-b.order);}};
}
// Before a POST to another site the browser asks for permission (OPTIONS). An answer that the page
// received with its CORS headers proves that the permission was given, so the copy gives the same one.
function permission(record,headers){
 const asked=Object.fromEntries(Object.entries(headers||{}).map(([k,v])=>[k.toLowerCase(),String(v)]));
 if(asked['access-control-request-method']!=='POST'||!record?.headers['access-control-allow-origin'])return null;
 return {status:204,headers:{...record.headers,'access-control-allow-methods':'POST',...(asked['access-control-request-headers']?{'access-control-allow-headers':asked['access-control-request-headers']}:{})},body:''};
}
function index(records=[]){
 if(!Array.isArray(records)||records.length>MAX_ANSWERS)throw Error('Invalid recorded answers');
 const byUrl=new Map();let total=0;
 for(const record of records){
  const url=new URL(record.url),body=Buffer.from(record.body,'base64');total+=body.length;
  if(record.version!==VERSION||!['http:','https:'].includes(url.protocol)||url.username||url.password||sha(body)!==record.sha256||total>MAX_TOTAL)throw Error('Invalid recorded answer');
  byUrl.set(url.href,[...(byUrl.get(url.href)||[]),{...record,body,used:0}]);
 }
 return {size:records.length,permission:(url,headers)=>permission(byUrl.get(url)?.[0],headers),
  // The same question first; then one that differs only in its numbers or random identifiers. The least used, in the order received.
  lookup(url,asked){
   const known=byUrl.get(url);if(!known)return null;
   const body=asked||Buffer.alloc(0);let found=known.filter(r=>r.request_sha256===sha(body));
   if(!found.length)found=known.filter(r=>r.request_shape===shape(body));
   const chosen=found.sort((a,b)=>a.used-b.used||a.order-b.order)[0];if(!chosen)return null;
   chosen.used++;
   return {status:200,headers:{...chosen.headers,...(chosen.mime?{'content-type':chosen.mime}:{})},body:chosen.body};
  }};
}
module.exports={VERSION,collect,index};
