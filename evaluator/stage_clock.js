'use strict';
/** Seconds spent in each stage of an acquisition, kept with its evidence. */
function start(){
 const seconds={};let last=Date.now();
 // The time since the previous mark belongs to `name`; repeated stages add up.
 return {lap(name){const now=Date.now();seconds[name]=Math.round(((seconds[name]||0)+(now-last)/1000)*1000)/1000;last=now;},seconds};
}
module.exports={start};
