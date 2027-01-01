'use strict';
// A video is paused at its first frame so that captures are repeatable, but many start with a fade
// from black: the hero of samsung.com/mx was captured as a black screen with black text over it, and
// the verification rejected a page that everyone sees complete. When the paused frame is a single
// colour, the first seconds are searched for a frame with content. The chosen position is recorded in
// the media reference as any other, so the frozen replay shows the same frame. A video that already
// shows something, or that never does, stays where it was.
const jpeg=require('jpeg-js');
const VERSION='representative-video-frame-v1';
const TIMES=[0.5,1,2,3]; // Oversized videos keep only a prefix (frozen_media.js): stay near the start.
const BLANK_SHARE=0.9,CLEAR_SHARE=0.6,TOLERANCE=12,MAX_VIDEOS=8,SEEK_MS=5000;
const pauseFor=ms=>new Promise(resolve=>setTimeout(resolve,ms));

// Share of pixels close to the median colour: about 1 in a blank frame, even with some text over it.
function uniformShare(image){
 const {width,height,data}=jpeg.decode(image,{useTArray:true,maxMemoryUsageInMB:256});
 const step=Math.max(1,Math.floor(Math.sqrt(width*height/20000))),pixels=[];
 for(let y=0;y<height;y+=step)for(let x=0;x<width;x+=step){const i=4*(y*width+x);pixels.push([data[i],data[i+1],data[i+2]]);}
 const median=[0,1,2].map(c=>pixels.map(p=>p[c]).sort((a,b)=>a-b)[pixels.length>>1]);
 return pixels.filter(p=>p.every((v,c)=>Math.abs(v-median[c])<=TOLERANCE)).length/pixels.length;
}

async function choose(page){
 const videos=await page.$$('video'),records=[];
 const scroll=await page.evaluate(()=>[scrollX,scrollY]);
 try{
  for(const video of videos){
   if(records.length>=MAX_VIDEOS)break;
   const state=await video.evaluate(e=>({time:e.currentTime,duration:e.duration,
    eligible:e.paused&&!e.ended&&e.readyState>=2&&/^https?:/.test(e.currentSrc)&&e.currentTime<0.5&&
     e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})}));
   if(!state.eligible)continue;
   const clip=await video.evaluate(e=>{
    e.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});const r=e.getBoundingClientRect();
    const x=Math.max(0,r.left),y=Math.max(0,r.top);
    return {x,y,width:Math.min(innerWidth,r.right)-x,height:Math.min(innerHeight,r.bottom)-y};
   });
   if(clip.width<64||clip.height<64)continue;
   const share=async()=>uniformShare(await page.screenshot({type:'jpeg',quality:90,clip,animations:'allow'}));
   // Page timers are frozen at this point: wait from here, never inside the page.
   const seek=async time=>{
    await video.evaluate((e,t)=>{e.pause();e.currentTime=t;},time);
    for(const end=Date.now()+SEEK_MS;Date.now()<end;await pauseFor(50)){
     const there=await video.evaluate((e,t)=>e.paused&&!e.seeking&&e.readyState>=2&&Math.abs(e.currentTime-t)<=0.01,time);
     if(there){await pauseFor(100);return true;}
    }
    return false;
   };
   const initial=await share();
   if(initial<BLANK_SHARE)continue;
   let best={time:state.time,share:initial};
   for(const time of TIMES){
    if(!(time<state.duration)||!await seek(time))break;
    const value=await share();
    if(value<best.share-0.05)best={time,share:value};
    if(value<CLEAR_SHARE)break;
   }
   if(best.share>=BLANK_SHARE)best={time:state.time,share:initial};
   const placed=await seek(best.time);
   records.push({src:await video.evaluate(e=>e.currentSrc),initial_time:state.time,
    initial_uniform_share:Number(initial.toFixed(3)),time:best.time,uniform_share:Number(best.share.toFixed(3)),placed});
  }
 }finally{await page.evaluate(([x,y])=>scrollTo({left:x,top:y,behavior:'instant'}),scroll);}
 return {version:VERSION,blank_share:BLANK_SHARE,videos:records};
}
module.exports={VERSION,choose,uniformShare};
