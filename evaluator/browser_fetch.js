'use strict';
// Some servers omit an intermediate certificate. Chromium completes the chain and
// loads the page; Node cannot, so every file recovered outside the page was lost and the replay
// showed a broken video that the original does not have. Only after such a failure, the same file
// is requested by the page's own browser, which still verifies the certificate.
const INCOMPLETE_CHAIN=/unable to verify the first certificate|unable to get (local )?issuer certificate/i;
const BLANK='/__a11y_evidence_request__';
async function get(context,url,{headers={},timeout=15000,limit=Infinity}={}){
 const target=new URL(url),blank=target.origin+BLANK,helper=await context.newPage();
 try{
  // A blank document of the same origin: no page script, no CORS and no effect on the measured page.
  await helper.route(blank,route=>route.fulfill({status:200,contentType:'text/html',body:'<!doctype html>'}));
  await helper.goto(blank,{timeout});
  const result=await helper.evaluate(async({url,headers,timeout,limit})=>{
   const response=await fetch(url,{headers,redirect:'manual',credentials:'include',cache:'no-store',signal:AbortSignal.timeout(timeout)});
   if(response.type==='opaqueredirect')return {error:'redirect not readable in the browser'};
   if(Number(response.headers.get('content-length')||0)>limit)return {error:'media size limit'};
   const blob=await response.blob();if(blob.size>limit)return {error:'media size limit'};
   const body=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(reader.error);reader.readAsDataURL(blob);});
   return {status:response.status,headers:Object.fromEntries(response.headers),body:body.slice(body.indexOf(',')+1)};
  },{url:target.href,headers,timeout,limit:Number.isFinite(limit)?limit:Number.MAX_SAFE_INTEGER});
  if(result.error)throw Error(result.error);
  return {...result,body:Buffer.from(result.body,'base64')};
 }finally{await helper.close();}
}
module.exports={INCOMPLETE_CHAIN,get};
