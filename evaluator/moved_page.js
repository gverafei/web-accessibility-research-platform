'use strict';
// A homepage may leave for another address, or load again, some seconds after it opened: one goes
// to a subdomain after five. Its preparation broke, or the source of the first document was kept with
// the content of the second. The preparation starts again on the document that stays.
const MAX_MOVES=3;
const address=url=>url.split('#')[0];
function follow(page){
 let latest=null;
 page.on('response',response=>{
  try{const request=response.request();
   // A 204 or a download answers a navigation without replacing the document.
   if(request.isNavigationRequest()&&request.frame()===page.mainFrame()&&response.status()!==204&&(response.status()<300||response.status()>=400))latest=response;
  }catch{}
 });
 return {async settle(prepare,moved){
  for(let moves=0;;moves++){
   const before=latest;let result,failure;
   try{result=await prepare();}catch(error){failure=error;}
   // The old document may be torn down a moment before the page reports its new address.
   if(latest!==before)await page.waitForURL(url=>address(url.href)===address(latest.url()),{waitUntil:'commit',timeout:5000}).catch(()=>{});
   if(latest!==before)await page.waitForLoadState('domcontentloaded',{timeout:30000}).catch(()=>{});
   if(latest===before||address(latest.url())!==address(page.url())||moves>=MAX_MOVES){if(failure)throw failure;return result;}
   await moved(latest);
  }
 }};
}
module.exports={MAX_MOVES,follow};
