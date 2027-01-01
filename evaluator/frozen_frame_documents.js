'use strict';
// Embedded players number their frame loads (calldorado.com: YouTube
// recorded "vf=6" and the replay asked for "vf=1"), so an exact lookup blocked a recorded frame.
// Embedded forms (one site: HubSpot) add a random identifier to each load.
// A missing frame document resolves to the only recorded HTML whose URL differs in one numeric
// counter or in random identifiers. Every use is recorded, and the acquisition verification still compares the views.
// v3: the same address with and without an empty query ("/radio?" and "/radio").
const VERSION='recorded-frame-document-counter-v3';
const COUNTER=/^\d{1,4}$/,RANDOM=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

function differsInOneCounter(requested, recorded) {
  if(requested.origin!==recorded.origin||requested.pathname!==recorded.pathname)return false;
  const left=[...requested.searchParams],right=[...recorded.searchParams];
  if(!left.length&&!right.length)return requested.href.split('#')[0].replace(/\?$/,'')===recorded.href.split('#')[0].replace(/\?$/,'');
  if(!left.length||left.length!==right.length)return false;
  let changed=0,random=0;
  for(let index=0;index<left.length;index++){
    if(left[index][0]!==right[index][0])return false;
    if(left[index][1]===right[index][1])continue;
    if(RANDOM.test(left[index][1])&&RANDOM.test(right[index][1])){random++;continue;}
    if(++changed>1||!COUNTER.test(left[index][1])||!COUNTER.test(right[index][1]))return false;
  }
  // One changed value identifies the document only when something else in the query does too.
  return changed+random>0&&left.length>changed+random;
}

function find(url, assets) {
  if(assets.has(url))return null;
  let requested;
  try{requested=new URL(url);}catch{return null;}
  const matches=[];
  for(const [key,asset] of assets){
    if(!/^text\/html(?:;|$)/i.test(asset.mime||'')||(asset.http_status??200)!==200)continue;
    if(differsInOneCounter(requested,new URL(key)))matches.push(asset);
  }
  return matches.length===1?matches[0]:null;
}

module.exports={VERSION,find};
