'use strict';
// CSS-in-JS libraries (styled-components, emotion, JSS)
// insert rules with CSSStyleSheet.insertRule. Those rules live only in the
// CSSOM: the <style> element's text stays empty or partial, so the serialized
// DOM loses the page's styling when it is replayed (e.g. edreams.de). The
// rendered snapshot therefore materializes, in an inert copy of the document,
// every <style> whose CSSOM holds more rules than its own text, plus the
// document's adopted style sheets. The live page that is measured is untouched.
// v2: open shadow roots too. Web components draw their content inside a shadow root
// that outerHTML leaves out, so the replay showed empty elements (tradingview.com: every
// <relative-time> "35 minutes ago"; the verification rejected the capture). Each open root becomes
// declarative shadow DOM (<template shadowrootmode="open">), which the browser attaches
// on parsing without running scripts; nested roots are serialized with getHTML, and a
// root's adopted style sheets become a <style> inside it.
// v3: closed shadow roots as well (tradingview.com's <relative-time> attaches a closed root):
// page scripts cannot read them, so they are read through the DevTools protocol (pierce) and
// written as <template shadowrootmode="closed">, the same mode the component would attach.
// v4: form ownership. Malformed markup (a <form> inside a <table>, minhngoc.net.vn) leaves
// the parser's form pointer associating controls that are not the form's descendants;
// serialization drops that association, so the replay had an empty form and orphaned
// controls. Such a control receives the standard form="<id>" attribute. A form whose id is
// missing or not the first of its value (two forms share id="tracuukqxs" there) gets a unique
// id, and its original one is kept in data-a11y-original-id, which the control signature reads.
// v5: paragraphs that hold blocks are marked, with a comment after them, for nested_paragraphs.js.
const VERSION='materialized-cssom-snapshot-v5';
const CLOSED_ROOT_LIMIT=1000;
async function closedRoots(page){
 let client;
 try{
  client=await page.context().newCDPSession(page);
  const {root}=await client.send('DOM.getDocument',{depth:-1,pierce:true});
  const found=[];
  // Light-DOM hosts only: content of nested roots is serialized with their host's root.
  const walk=(node,inShadow)=>{
   for(const shadow of node.shadowRoots||[])if(shadow.shadowRootType==='closed'&&!inShadow&&found.length<CLOSED_ROOT_LIMIT)found.push({host:node.backendNodeId,root:shadow.backendNodeId});
   for(const shadow of node.shadowRoots||[])walk(shadow,true);
   for(const child of node.children||[])walk(child,inShadow);
   if(node.contentDocument)return;
  };
  walk(root,false);
  const out=[];
  for(const {host,root:shadow} of found){
   const {object:hostObject}=await client.send('DOM.resolveNode',{backendNodeId:host});
   const {object:rootObject}=await client.send('DOM.resolveNode',{backendNodeId:shadow});
   const index=(await client.send('Runtime.callFunctionOn',{objectId:hostObject.objectId,returnByValue:true,
    functionDeclaration:'function(){return this.ownerDocument===document?[...document.documentElement.querySelectorAll("*")].indexOf(this):-1}'})).result.value;
   const html=(await client.send('Runtime.callFunctionOn',{objectId:rootObject.objectId,returnByValue:true,
    functionDeclaration:'function(){let s="";for(const sheet of this.adoptedStyleSheets||[]){try{s+=[...sheet.cssRules].map(r=>r.cssText).join("\\n")+"\\n"}catch(e){}}return {html:this.innerHTML,sheets:s,delegates:this.delegatesFocus}}'})).result.value;
   if(index>=0&&html)out.push({index,...html});
  }
  return {roots:out,found:found.length};
 }catch(error){return {roots:[],error:String(error&&error.message||error).slice(0,300)};}
 finally{if(client)await client.detach().catch(()=>{});}
}
async function materialize(page,html){
 const closed=await closedRoots(page);
 const result=await page.evaluate((closedHosts)=>{
  const live=[...document.querySelectorAll('style')],rules=[];
  for(const [index,style] of live.entries()){
   let sheet;try{sheet=style.sheet;}catch{continue;}
   if(!sheet)continue;
   let cssom;try{cssom=[...sheet.cssRules].map(r=>r.cssText);}catch{continue;}
   let authored=0;
   try{const probe=new CSSStyleSheet();probe.replaceSync(style.textContent||'');authored=probe.cssRules.length;}catch{authored=0;}
   if(cssom.length>authored)rules.push({index,text:cssom.join('\n'),cssom_rules:cssom.length,authored_rules:authored});
  }
  const adopted=[];
  for(const sheet of document.adoptedStyleSheets||[]){try{adopted.push([...sheet.cssRules].map(r=>r.cssText).join('\n'));}catch{}}
  // Open shadow roots of light-DOM hosts, with every nested open root for getHTML.
  const roots=[],collect=root=>{for(const element of root.querySelectorAll('*'))if(element.shadowRoot){roots.push(element.shadowRoot);collect(element.shadowRoot);}};
  collect(document);
  const lightElements=[...document.documentElement.querySelectorAll('*')];
  const hosts=[];
  for(const [index,element] of lightElements.entries()){
   const root=element.shadowRoot;if(!root)continue;
   let html;try{html=typeof root.getHTML==='function'?root.getHTML({shadowRoots:roots}):root.innerHTML;}catch{html=root.innerHTML;}
   let sheets='';for(const sheet of root.adoptedStyleSheets||[]){try{sheets+=[...sheet.cssRules].map(r=>r.cssText).join('\n')+'\n';}catch{}}
   hosts.push({index,html,sheets,delegates:root.delegatesFocus,mode:'open'});
  }
  for(const host of closedHosts)hosts.push({...host,mode:'closed'});
  const owned=[],renamed=new Map();
  for(const [index,element] of lightElements.entries()){
   const form=element.form;
   if(!(form instanceof HTMLFormElement)||form.contains(element)||element.hasAttribute('form'))continue;
   let id=form.id;
   if(!id||document.getElementById(id)!==form){
    if(!renamed.has(form)){let n=renamed.size+1;while(document.getElementById('a11y-form-owner-'+n))n++;renamed.set(form,'a11y-form-owner-'+n);}
    id=renamed.get(form);
   }
   owned.push({index,id});
  }
  const closesParagraph=new Set('ADDRESS ARTICLE ASIDE BLOCKQUOTE CENTER DETAILS DIALOG DIR DIV DL FIELDSET FIGCAPTION FIGURE FOOTER FORM H1 H2 H3 H4 H5 H6 HEADER HGROUP HR LI MAIN MENU NAV OL P PRE SECTION SUMMARY UL'.split(' '));
  const holding=[...lightElements.entries()].filter(([,e])=>e.localName==='p'&&[...e.children].some(c=>closesParagraph.has(c.tagName))).map(([index])=>index);
  if(!rules.length&&!adopted.length&&!hosts.length&&!owned.length&&!holding.length)return {changed:false,styles:0,adopted:0,shadow_roots:0};
  // Inert copy: importing into a document without a browsing context does not
  // run custom-element constructors or scripts.
  const inert=document.implementation.createHTMLDocument('');
  const clone=inert.importNode(document.documentElement,true);
  const copies=[...clone.querySelectorAll('style')];
  if(copies.length!==live.length)return {changed:false,error:'style element count differs in inert copy'};
  const cloned=[...clone.querySelectorAll('*')];
  if(cloned.length!==lightElements.length)return {changed:false,error:'element count differs in inert copy'};
  for(const [form,id] of renamed){const copy=cloned[lightElements.indexOf(form)];copy.setAttribute('data-a11y-original-id',form.id);copy.id=id;}
  for(const {index,id} of owned)cloned[index].setAttribute('form',id);
  for(const [number,index] of holding.entries()){cloned[index].setAttribute('data-a11y-holds',number+1);cloned[index].after(inert.createComment('a11y-holds '+(number+1)));}
  for(const {index,html,sheets,delegates,mode} of hosts){
   if(!cloned[index]||cloned[index].querySelector(':scope > template[shadowrootmode]'))continue;
   const template=inert.createElement('template');template.setAttribute('shadowrootmode',mode);
   if(delegates)template.setAttribute('shadowrootdelegatesfocus','');
   template.innerHTML=(sheets?'<style data-harness-cssom="shadow-adopted">'+sheets+'</style>':'')+html;
   cloned[index].insertBefore(template,cloned[index].firstChild);
  }
  for(const {index,text} of rules){copies[index].textContent=text;copies[index].setAttribute('data-harness-cssom','materialized');}
  for(const text of adopted){const s=inert.createElement('style');s.setAttribute('data-harness-cssom','adopted');s.textContent=text;(clone.querySelector('head')||clone).appendChild(s);}
  const doctype=document.doctype?'<!DOCTYPE '+document.doctype.name+(document.doctype.publicId?' PUBLIC "'+document.doctype.publicId+'"':'')+(document.doctype.systemId?' "'+document.doctype.systemId+'"':'')+'>':'';
  return {changed:true,html:doctype+clone.outerHTML,styles:rules.length,adopted:adopted.length,shadow_roots:hosts.filter(h=>h.mode==='open').length,closed_shadow_roots:hosts.filter(h=>h.mode==='closed').length,form_owners:owned.length,holding_paragraphs:holding.length,
   rules:rules.map(({index,cssom_rules,authored_rules})=>({index,cssom_rules,authored_rules}))};
 },closed.roots);
 if(!result.changed)return {html,evidence:{version:VERSION,changed:false,...(result.error?{error:result.error}:{}),...(closed.error?{closed_root_error:closed.error}:{})}};
 const {html:materialized,...evidence}=result;
 return {html:materialized,evidence:{version:VERSION,...evidence,...(closed.error?{closed_root_error:closed.error}:{})}};
}
module.exports={VERSION,materialize};
