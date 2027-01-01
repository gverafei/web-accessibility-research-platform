'use strict';
// Script-drawn canvases (e.g. telegram.org's animated
// stickers) stop at whatever frame was current when timers were frozen, which
// differs between the live acquisition and each replay. Record the observed
// 2D pixels with the reference and repaint them after the replay is frozen,
// exactly as observed CSS animation times are restored. Only the bitmap
// changes; the HTML, attributes and scripts are untouched.
// v2: the photograph of a full-width slider (one site, 1920 x 1104) fits, compressed as WebP.
const VERSION='observed-canvas-state-v2';
const ACCEPTED=['observed-canvas-state-v1',VERSION];
const MAX_PIXELS=4000000,MAX_TOTAL_BYTES=4*1024*1024;

function observe({maxPixels,maxTotal,version}){
 const path=e=>{const parts=[];for(let n=e;n&&n!==document.documentElement;n=n.parentElement){if(!n.parentElement)return null;const peers=[...n.parentElement.children].filter(p=>p.tagName===n.tagName);parts.unshift(n.tagName.toLowerCase()+':nth-of-type('+(peers.indexOf(n)+1)+')');}return 'html > '+parts.join(' > ');};
 const records=[],skipped=[];let total=0;
 for(const canvas of document.querySelectorAll('canvas')){
  const p=path(canvas),w=canvas.width,h=canvas.height;
  if(!p||!w||!h){skipped.push({path:p,reason:'empty'});continue;}
  // The canvas of a slide out of sight can be empty; repainted, it would blank the banner of a copy
  // that shows that slide.
  if(!canvas.checkVisibility({opacityProperty:true,visibilityProperty:true})){skipped.push({path:p,reason:'hidden'});continue;}
  if(w*h>maxPixels){skipped.push({path:p,reason:'too_large'});continue;}
  let data;
  // Tainted, WebGL-only and offscreen-transferred canvases cannot be read here.
  try{data=canvas.toDataURL('image/png');}catch(e){skipped.push({path:p,reason:'unreadable'});continue;}
  if(data.length>400000)data=canvas.toDataURL('image/webp',0.92);
  if(!/^data:image\/(?:png|webp);base64,/.test(data)){skipped.push({path:p,reason:'unreadable'});continue;}
  if(total+data.length>maxTotal){skipped.push({path:p,reason:'budget'});continue;}
  total+=data.length;records.push({version,path:p,width:w,height:h,data});
 }
 const unique=records.filter(r=>records.filter(o=>o.path===r.path).length===1);
 return {version,records:unique,skipped,bytes:total};
}

async function capture(page){
 return page.evaluate(observe,{maxPixels:MAX_PIXELS,maxTotal:MAX_TOTAL_BYTES,version:VERSION});
}

async function restore(page,reference){
 const path=/^html(?: > [a-z][a-z0-9-]*:nth-of-type\([1-9]\d*\))+$/;
 const records=(reference&&ACCEPTED.includes(reference.version)&&Array.isArray(reference.records)?reference.records:[])
  .filter(r=>r&&ACCEPTED.includes(r.version)&&path.test(r.path)&&Number.isInteger(r.width)&&Number.isInteger(r.height)
   &&typeof r.data==='string'&&/^data:image\/(?:png|webp);base64,/.test(r.data));
 if(!records.length)return {version:VERSION,eligible:0,results:[]};
 const results=await page.evaluate(async records=>{
  const out=[];
  // Observed while its slide was leaving: the bitmap is almost transparent and would erase the slide
  // that the copy shows. A drawing that only changes its frame keeps a similar amount of ink.
  const amount=draw=>{const small=document.createElement('canvas');small.width=small.height=32;const c=small.getContext('2d');c.drawImage(draw,0,0,32,32);
   return c.getImageData(0,0,32,32).data.reduce((sum,v,i)=>i%4===3?sum+v:sum,0);};
  const faded=(context,image)=>{try{return amount(image)<amount(context.canvas)/4;}catch(e){return false;}};
  for(const r of records){
   let canvas=null;try{canvas=document.querySelector(r.path);}catch(e){}
   if(!(canvas instanceof HTMLCanvasElement)){out.push({path:r.path,status:'unmatched_reference'});continue;}
   if(canvas.width!==r.width||canvas.height!==r.height){out.push({path:r.path,status:'size_changed'});continue;}
   let context=null;try{context=canvas.getContext('2d');}catch(e){}
   if(!context){out.push({path:r.path,status:'not_2d'});continue;}
   try{
    const image=new Image();image.src=r.data;await image.decode();
    if(faded(context,image)){out.push({path:r.path,status:'faded_in_original'});continue;}
    context.save();context.setTransform(1,0,0,1,0,0);context.globalAlpha=1;context.globalCompositeOperation='copy';
    context.drawImage(image,0,0);context.restore();
    out.push({path:r.path,status:'restored'});
   }catch(e){out.push({path:r.path,status:'failed',error:String(e&&e.message||e)});}
  }
  return out;
 },records);
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 return {version:VERSION,eligible:records.length,results};
}

module.exports={VERSION,capture,restore};
