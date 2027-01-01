'use strict';
// A live broadcast never ends (radio of one site), so its download always timed out, the replay had
// no sound for a player that worked in the original and the page was rejected. The browser hands over
// the bytes it is already receiving: a second request is refused when the address of the stream works
// only once (unacar.mx). The first bytes are real and they are enough for the player to load.
const MAX_BYTES=2000000;
function isLive(response){
 const names=Object.keys(response.headers||{}).map(name=>name.toLowerCase());
 return response.status===200&&/^(?:audio|video)\//i.test(response.mimeType||'')&&!names.includes('content-length');
}
function record(page){
 const streams=new Map();let session;
 const ready=(async()=>{
  // Minimal page doubles do not expose CDP; actual native browsers always do.
  if(typeof page.context().newCDPSession!=='function')return;
  session=await page.context().newCDPSession(page);
  const add=(stream,data)=>{if(!data||stream.size>=MAX_BYTES)return;const chunk=Buffer.from(data,'base64');stream.chunks.push(chunk);stream.size+=chunk.length;};
  session.on('Network.dataReceived',e=>{const stream=streams.get(e.requestId);if(stream)add(stream,e.data);});
  session.on('Network.responseReceived',async e=>{
   if(!isLive(e.response)||streams.size>=20)return;
   // Data that arrives before the reply of the command belongs after its buffered bytes.
   const later={chunks:[],size:0};streams.set(e.requestId,later);
   try{
    const {bufferedData}=await session.send('Network.streamResourceContent',{requestId:e.requestId});
    const stream={url:e.response.url,chunks:[],size:0};add(stream,bufferedData);
    stream.chunks.push(...later.chunks);stream.size+=later.size;streams.set(e.requestId,stream);
   }catch{streams.delete(e.requestId);}
  });
  await session.send('Network.enable');
 })();
 return {ready,
  // The largest recording: a player may open the same broadcast more than once.
  bytes(url){const found=[...streams.values()].filter(s=>s.url===url&&s.size).sort((a,b)=>b.size-a.size)[0];return found?Buffer.concat(found.chunks).subarray(0,MAX_BYTES):null;},
  async finish(){await ready;if(session){await session.detach().catch(()=>{});session=null;}}};
}
module.exports={MAX_BYTES,isLive,record};
