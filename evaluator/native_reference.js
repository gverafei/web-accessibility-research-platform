'use strict';
const VERSION='native-reference-state-v15';
async function capture(page,collector,screenshotPath,policy=require('./run_axe').loadPolicy(),clock=require('./stage_clock').start()){
 await require('./frozen_media').settle(page);
 const initialPreparation=await require('./desktop_capture').prepare(page);
 clock.lap('reference_preparation');
 // Body retrieval can outlast a carousel interval. Finish that work before
 // choosing the acquired reference, never between its HTML and visible data.
 let resources=await collector.finish({close:false});
 clock.lap('resource_collection');
 const carouselState=await require('./carousel_measurement').prepare(page);
 // Segment traversal can activate images after the initial lazy-resource wait.
 // Decode those actual resources before freezing the reference, without a new navigation.
 await require('./run_axe').settleLazyResources(page,policy);
 await require('./frozen_media').settle(page);
 clock.lap('reference_resources');
 const measurementState=await require('./measurement_state').freeze(page);
 clock.lap('freeze');
 // Authored fetch promises can append a lazy image after the initial traversal.
 // Traverse the final frozen document too; built-in image loading is retained.
 const frozenPreparation=await require('./desktop_capture').prepare(page);
 await require('./run_axe').settleLazyResources(page,policy);
 const videoFrames=await require('./representative_video_frame').choose(page);
 const stability=await require('./run_axe').waitForDomStability(page,policy);
 if(!stability.stable)throw Error('Native reference did not stabilize after resource settlement');
 // Freezing timers/observers cannot cancel a fetch promise already in flight.
 // Keep collecting resources and rebuild the entire reference if that promise
 // changes the document. Never pair earlier HTML with a later screenshot.
 const attributeDrift=[];
 clock.lap('frozen_preparation');
 for(let attempt=1;attempt<=3;attempt++){
  let html=await page.content();
  const native_control_reference=await require('./native_control_state').capture(page);
  const visibleOnly=await require('./replay_admission').visibleEvidence(page);
  const visible={...visibleOnly,animation_reference:await require('./frozen_animation_state').capture(page),canvas_reference:await require('./frozen_canvas_state').capture(page)};
  clock.lap('visible_evidence');
  const screenshot=await require('./desktop_capture').capture(page,screenshotPath);
  clock.lap('screenshots');
  resources=await collector.finish({close:false});
  clock.lap('resource_collection');
  // Byte-identical HTML, or attribute-value-only drift with
  // identical visible evidence (attribute_drift.js). The recorded HTML is then
  // the latest document, and every tolerated change is retained as evidence.
  const unchanged=async()=>{
   const now=await page.content();if(now===html)return true;
   const drift=await require('./attribute_drift').compare(page,html,now);
   if(!drift.attribute_only)return false;
   const key=require('./attribute_drift').visibleKey;
   if(key(await require('./replay_admission').visibleEvidence(page))!==key(visibleOnly))return false;
   attributeDrift.push({attempt,...drift});html=now;return true;
  };
  if(await unchanged()){
   clock.lap('reference_checks');
   resources=await collector.finish();
   clock.lap('resource_collection');
   if(await unchanged()&&JSON.stringify((await require('./native_control_state').capture(page)).records)===JSON.stringify(native_control_reference.records)){
    const mse_buffer_reference=await require('./observed_mse_buffers').reference(page,visible);
    const worker_media_reference=await require('./observed_worker_media').reference(page,visible);
    if(JSON.stringify((await require('./native_control_state').capture(page)).records)!==JSON.stringify(native_control_reference.records))continue;
    const derivedBytes=mse_buffer_reference.total_bytes+worker_media_reference.total_bytes;
    if(derivedBytes){if(!collector.reserveDerived)throw Error('MSE derived resource accounting unavailable');collector.reserveDerived(derivedBytes);}
    resources={...resources,derived_mse_bytes:mse_buffer_reference.total_bytes,derived_worker_media_bytes:worker_media_reference.total_bytes,total_resource_evidence_bytes:collector.reservedBytes?collector.reservedBytes():resources.bytes||0};
    if(!(await unchanged()))throw Error('Native document changed while recording MSE evidence');
    visible.embedded_media_reference=await require('./frozen_frame_media').capture(page);
    clock.lap('reference_checks');
    return {version:VERSION,resources,mse_buffer_reference,worker_media_reference,native_control_reference,html,visible,screenshot,media_pause:await require('./native_media_pause').snapshot(page),video_frames:videoFrames,measurement_state:measurementState,carousel_state:carouselState,stabilization_attempts:attempt,attribute_drift:attributeDrift,resource_stability:stability,segment_preparation:{initial:initialPreparation,frozen:frozenPreparation}};
   }
   // The DOM can remain byte-identical while native values change.
   // Rebuild the entire reference, including its screenshot, in that case.
   if(await unchanged())continue;
   break;
  }
  // Keep the actual last source delta for technical diagnosis; a failed
  // stabilization remains invalid evidence and is never admitted here.
  require('node:fs').writeFileSync(screenshotPath+'.instability-dom.json',JSON.stringify({version:VERSION,attempt,before:html,after:await page.content()}));
 }
 throw Error('Native reference changed during desktop capture after bounded stabilization');
}
module.exports={VERSION,capture};
