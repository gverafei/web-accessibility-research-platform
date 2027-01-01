'use strict';
// Requests that bring page content, followed from the start of the navigation.
//
// Playwright's "networkidle" load state is reached once per navigation: after that,
// waitForLoadState('networkidle') returns at once, so it never waited for what a page
// requests while it is scrolled. It also counts analytics and long polling, which kept
// busy sites waiting until the time limit. This watch can be asked at any moment, only
// follows the requests that can change what a visitor sees, and leaves out those that
// stay open longer than LONG_LIVED_MS.
const VERSION='content-network-watch-v1';
const CONTENT=new Set(['document','stylesheet','image','font','script','xhr','fetch']);
const LONG_LIVED_MS=5000;
const watches=new WeakMap();

function watch(page){
 if(watches.has(page))return watches.get(page);
 const pending=new Map();let changed=Date.now();
 const end=request=>{if(pending.delete(request))changed=Date.now();};
 page.on('request',request=>{if(CONTENT.has(request.resourceType())){pending.set(request,Date.now());changed=Date.now();}});
 page.on('requestfinished',end);page.on('requestfailed',end);
 page.on('framedetached',frame=>{for(const request of [...pending.keys()]){let owner;try{owner=request.frame();}catch{continue;}if(owner===frame)end(request);}});
 const active=()=>{const now=Date.now();let count=0;for(const started of pending.values())if(now-started<LONG_LIVED_MS)count++;return count;};
 const api={
  active,
  // Resolves when nothing has been pending for quietMs, or at the limit.
  async quiet({quietMs=500,limitMs=10000}={}){
   const started=Date.now();
   // A request made just before this call may not have been announced yet.
   await new Promise(resolve=>setTimeout(resolve,Math.min(100,quietMs)));
   for(;;){
    if(!active()&&Date.now()-changed>=quietMs)return {quiet:true,wait_ms:Date.now()-started};
    if(Date.now()-started>=limitMs)return {quiet:false,wait_ms:Date.now()-started};
    await new Promise(resolve=>setTimeout(resolve,50));
   }
  }
 };
 watches.set(page,api);return api;
}
module.exports={VERSION,LONG_LIVED_MS,watch};
