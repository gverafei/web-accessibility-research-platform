// Observed sequential keyboard navigation.
// Runs after every measurement of the frozen document, so pressing Tab cannot
// alter the screenshots, Axe or Lighthouse results. The original replay and each
// candidate replay are probed identically; the controller compares them.
const VERSION='keyboard-traversal-v3';
// 250 presses stopped both sides of a portal (sohu, taobao, qq) at the
// same point, so a regeneration that kept 4 % of the links compared as 97 % coverage.
const LIMIT=2000;

function describe() {
  let element=document.activeElement;
  // Shadow roots keep focus inside their host; follow it to the focused control.
  while(element&&element.shadowRoot&&element.shadowRoot.activeElement)element=element.shadowRoot.activeElement;
  if(!element||element===document.body||element===document.documentElement)return {end:true};
  const path=[];
  for(let node=element;node&&node.nodeType===1&&node!==document.documentElement;){
    const parent=node.parentElement||(node.getRootNode()&&node.getRootNode().host)||null;
    const peers=parent?[...parent.children].filter(peer=>peer.tagName===node.tagName):[node];
    path.unshift(node.tagName.toLowerCase()+':nth-of-type('+(peers.indexOf(node)+1)+')');
    node=parent;
  }
  // A field is named by its label, never by what it holds: 33 quantity fields called "1" by their
  // value became "Quantity" in a repair and were counted as 33 lost controls (rlan.bg).
  const field=/^(INPUT|SELECT|TEXTAREA)$/.test(element.tagName),press=element.tagName==='INPUT'&&/^(submit|button|reset)$/.test(element.type);
  const referenced=field?(element.getAttribute('aria-labelledby')||'').split(/\s+/).map(id=>id&&element.getRootNode().getElementById?.(id)?.textContent||'').join(' ').trim():'';
  const label=(referenced||element.getAttribute('aria-label')||(field?[...element.labels||[]].map(item=>item.innerText).join(' ').trim():element.innerText)||
    (press||!field?element.value:'')||element.getAttribute('title')||element.getAttribute('alt')||element.getAttribute('placeholder')||
    (field?'':element.getAttribute('name'))||'').toString().replace(/\s+/g,' ').trim().slice(0,160);
  const box=element.getBoundingClientRect();
  return {path:path.join(' > '),key:[element.tagName,element.getAttribute('type')||'',label].join('|'),
    // Same name and same destination identify the copies of a scrolling strip (apptimize.com).
    destination:element.tagName==='A'&&element.hasAttribute('href')?element.href:null,
    // A link inside a button, or the inverse, is one task with two stops (bemobtrcks.com).
    nested:/^(A|BUTTON)$/.test(element.tagName)&&Boolean(element.parentElement&&element.parentElement.closest(element.tagName==='A'?'button':'a[href]')),
    frame:element.tagName==='IFRAME',rendered:box.width>0&&box.height>0};
}

async function probe(page, limit=LIMIT) {
  const started=Date.now();
  try {
    await page.evaluate(()=>{if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();scrollTo(0,0);});
    const reached=[],destinations=[],nested=[],seen=new Map();let presses=0,completed=false,trap=null,inside=0,previous=null,hidden=0,lost=0;
    for(;presses<limit;){
      await page.keyboard.press('Tab');presses++;
      let focus=await page.evaluate(describe);
      if(focus.end){
        // Focus also falls to <body> when a script removes or hides the
        // focused control (aol.com: an auto-rotating carousel), not only past the last control.
        // One more Tab tells them apart: the real end wraps to the first stop; a lost focus
        // resumes at the next control after the removed one.
        if(!reached.length||presses>=limit){completed=true;break;}
        await page.keyboard.press('Tab');presses++;
        focus=await page.evaluate(describe);
        if(focus.end||seen.get(focus.path)===0){completed=true;break;}
        lost++;
      }
      // Focus moving inside an iframe keeps the same host element in this document.
      if(focus.frame&&previous===focus.path){inside++;continue;}
      previous=focus.path;
      if(seen.has(focus.path)){
        // Returning to the first stop is the browser wrapping around the document.
        if(seen.get(focus.path)===0)completed=true;
        else trap={first_index:seen.get(focus.path),cycle_length:reached.length-seen.get(focus.path),key:focus.key};
        break;
      }
      seen.set(focus.path,reached.length);reached.push(focus.key);destinations.push(focus.destination||null);if(focus.nested)nested.push(reached.length-1);if(!focus.rendered)hidden++;
    }
    return {version:VERSION,presses,completed,trap,reached,destinations,nested,reached_count:reached.length,unrendered_focus:hidden,
      frame_presses:inside,focus_losses:lost,limit,seconds:(Date.now()-started)/1000,
      scope:'Sequential Tab navigation from the document start in the frozen replay; activation and task success are not assessed.'};
  } catch(error) {
    return {version:VERSION,error:String(error&&error.message||error).slice(0,500)};
  }
}
module.exports={VERSION,probe};
