'use strict';
// 1920x1080, the most common desktop screen resolution
// worldwide (StatCounter Global Stats, desktop, 2026).
// The size can be chosen per acquisition among the most common desktop sizes and
// 1440x1000, the window of the published SoftwareX study.
// Each request runs inside its own scope (AsyncLocalStorage), so concurrent
// requests with different sizes never mix; isolated child processes receive it
// through HARNESS_VIEWPORT.
const {AsyncLocalStorage}=require('node:async_hooks');
const DEFAULT_VIEWPORT='1920x1080';
const PRESETS=Object.freeze(Object.fromEntries(['1920x1080','1536x864','1366x768','1280x720','1440x1000'].map(key=>{
 const [width,height]=key.split('x').map(Number);return [key,Object.freeze({width,height})];})));
const scope=new AsyncLocalStorage();
function viewportKey(value){
 if(value===undefined||value===null||value==='')return DEFAULT_VIEWPORT;
 const key=String(value);if(!Object.prototype.hasOwnProperty.call(PRESETS,key))throw new Error('Unsupported viewport '+key);return key;}
// How the browser introduces itself. By default it says HeadlessChrome, which many firewalls
// refuse. 'declared' states that it is an automated academic study;
// it never poses as a person's browser. Chosen per acquisition, like the screen size.
// The browser asks for English unless a language follows ('declared-es'): some homepages answer an
// English request with a translation or with an error.
const LANGUAGES=Object.freeze({es:'es-419',pt:'pt-BR',fr:'fr',nl:'nl'});
const IDENTITIES=Object.freeze(['','declared',...Object.keys(LANGUAGES).map(key=>'declared-'+key)]);
const language=()=>LANGUAGES[currentIdentity().split('-')[1]]||null;
function identityKey(value){
 const key=value===undefined||value===null?'':String(value);
 if(!IDENTITIES.includes(key))throw new Error('Unsupported browser identity '+key);return key;}
function currentIdentity(){
 const scoped=scope.getStore();return scoped?scoped.identity:identityKey(process.env.HARNESS_BROWSER_IDENTITY);}
let major=process.env.HARNESS_CHROMIUM_MAJOR;
function chromiumMajor(){
 major??=/(\d+)\./.exec(require('node:child_process').execFileSync(process.env.CHROMIUM_PATH||'/usr/bin/chromium',['--version'],{encoding:'utf8'}))[1];
 return major;}
function userAgent(){
 return currentIdentity().startsWith('declared')?'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko; compatible; WebAccessibilityStudy/1.0; automated academic research) Chrome/'+chromiumMajor()+'.0.0.0 Safari/537.36':null;}
function currentKey(){
 const scoped=scope.getStore()?.viewport;if(scoped)return scoped;
 try{return viewportKey(process.env.HARNESS_VIEWPORT);}catch{return DEFAULT_VIEWPORT;}}
function current(){return PRESETS[currentKey()];}
function withViewport(value,callback,identity){return scope.run({viewport:viewportKey(value),identity:identityKey(identity)},callback);}
function childEnvironment(){
 const identity=currentIdentity();
 return {...process.env,HARNESS_VIEWPORT:currentKey(),HARNESS_BROWSER_IDENTITY:identity,...(identity?{HARNESS_CHROMIUM_MAJOR:chromiumMajor()}:{})};}
// Acquisition did not block service workers while every
// replay and audit did. A worker can answer from its own cache with synthetic
// headers (no CORS grant), so a crossorigin image recorded that way replays
// blocked (e.g. saojoaofarmacias.com.br). All stages now load from the network.
function contextOptions(){const agent=userAgent();return {viewport:{...current()},isMobile:false,deviceScaleFactor:1,serviceWorkers:'block',...(agent?{userAgent:agent}:{})};}
// Given a user agent, Lighthouse adds client hints of "Google Chrome on macOS" that contradict it, so
// its browser is started with the declared one instead.
function launchArgs(){return [...browserArgs,...(language()?['--accept-lang='+language()]:[])];}
function lighthouseBrowserArgs(){const agent=userAgent();return [...launchArgs(),...(agent?['--user-agent='+agent]:[])];}
function lighthouseFlags(snapshot=false){const viewport=current();return {formFactor:'desktop',emulatedUserAgent:false,disableFullPageScreenshot:true,
 screenEmulation:snapshot?{disabled:true}:{mobile:false,width:viewport.width,height:viewport.height,deviceScaleFactor:1,disabled:false}};}
// Native lazy loading depends on where the page happens
// to be (a carousel slide, a scroll position) when an image is reached, so an
// image fetched at acquisition may never be requested in a replay. Disabled
// identically in acquisition, replay and audits: every image is requested,
// without changing the DOM that Axe and Lighthouse measure.
// The acquisition hides scrollbars (Playwright's default) but the replay browser did not, so every
// replay was laid out 15 px narrower than the live page. All stages now hide them.
// Software WebGL (package chromium-swiftshader): the container has no GPU, and pages drawn with it
// stayed black in every stage (theghostintheshell-anime.jp).
const browserArgs=Object.freeze(['--blink-settings=lazyLoadEnabled=false','--hide-scrollbars','--enable-unsafe-swiftshader']);
module.exports={DEFAULT_VIEWPORT,PRESETS,viewportKey,identityKey,userAgent,currentKey,withViewport,childEnvironment,contextOptions,launchArgs,lighthouseBrowserArgs,lighthouseFlags,browserArgs};
// The 1920x1080 version string is unchanged, so earlier acquisitions keep their identity.
Object.defineProperty(module.exports,'VERSION',{enumerable:true,get:()=>'desktop-'+currentKey()+'-eager-images-no-sw-webgl-v6'});
Object.defineProperty(module.exports,'viewport',{enumerable:true,get:()=>current()});
