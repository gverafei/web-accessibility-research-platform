'use strict';
// Scripts can put blocks inside a paragraph (the letters of LayerSlider, or a menu).
// Written as HTML, the parser closes the paragraph before the first block, and what was inside loses its
// style. cssom_snapshot.js marks those paragraphs and their end; here the copy puts the content back.
const VERSION='nested-paragraphs-v1';
async function restore(page){
 return page.evaluate(version=>{
  let restored=0,unmatched=0;
  for(const paragraph of document.querySelectorAll('p[data-a11y-holds]')){
   const label='a11y-holds '+paragraph.getAttribute('data-a11y-holds'),inside=[];let node=paragraph.nextSibling;
   while(node&&!(node.nodeType===Node.COMMENT_NODE&&node.data.trim()===label)){inside.push(node);node=node.nextSibling;}
   if(!node){unmatched++;continue;}
   // The closing tag that was left alone became an empty paragraph.
   const last=inside.at(-1);if(last?.nodeName==='P'&&!last.attributes.length&&!last.childNodes.length){inside.pop();last.remove();}
   paragraph.append(...inside);if(inside.length)restored++;
  }
  return {version,restored,unmatched};
 },VERSION);
}
module.exports={VERSION,restore};
