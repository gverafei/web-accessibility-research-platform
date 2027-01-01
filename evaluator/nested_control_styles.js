'use strict';
// The rendered box of each button and link nested in each other. The repair
// leaves one link, and site rules written for the `button` tag stop matching it: bemobtrcks.com
// reached zero findings and lost the background of its button. Read-only.
const VERSION='nested-control-styles-v1',LIMIT=40;

function collect(limit) {
  const BOX=['display','box-sizing','padding-top','padding-right','padding-bottom','padding-left','margin-top','margin-right',
    'margin-bottom','margin-left','border-top','border-right','border-bottom','border-left','border-top-left-radius',
    'border-top-right-radius','border-bottom-right-radius','border-bottom-left-radius','background-color','background-image',
    'background-size','background-position','background-repeat','box-shadow','min-height','min-width','max-width','align-items',
    'justify-content','column-gap','row-gap','text-align','vertical-align','float','align-self','cursor'];
  const TEXT=['color','font-family','font-size','font-weight','font-style','line-height','letter-spacing','text-transform',
    'text-decoration-line','white-space'];
  const text=node=>(node.textContent||'').replace(/\s+/g,' ').trim();
  const controls='a[href],button,input,select,textarea,iframe,summary';
  const items=[];
  for(const outer of document.querySelectorAll('button,a[href]')){
    if(items.length>=limit)break;
    const inside=outer.querySelectorAll(controls);
    if(inside.length!==1||inside[0].tagName===outer.tagName||!['A','BUTTON'].includes(inside[0].tagName))continue;
    const button=outer.tagName==='BUTTON'?outer:inside[0],link=outer.tagName==='A'?outer:inside[0];
    const box=getComputedStyle(button),words=getComputedStyle(inside[0]),style={};
    for(const name of BOX)style[name]=box.getPropertyValue(name);
    for(const name of TEXT)style[name]=words.getPropertyValue(name);
    // A button shrinks to its content whatever its display; a block or flex link would not.
    const parent=outer.parentElement,room=parent?parent.clientWidth-parseFloat(getComputedStyle(parent).paddingLeft)-parseFloat(getComputedStyle(parent).paddingRight):0;
    const width=button.getBoundingClientRect().width;
    style.width=width>0&&Math.abs(width+parseFloat(box.marginLeft)+parseFloat(box.marginRight)-room)<1?'100%':'fit-content';
    if(style.display==='inline')style.display='inline-block';
    items.push({href:link.href,text:text(outer),style});
  }
  return items;
}

async function probe(page) {
  try{return {version:VERSION,items:await page.evaluate(collect,LIMIT)};}
  catch(error){return {version:VERSION,items:[],error:String(error.message||error).slice(0,300)};}
}

module.exports={VERSION,probe};
