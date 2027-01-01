'use strict';
const VERSION='resource-evidence-limits-v12';
// Amazonalexa.com shows PNGs of 10, 16.8 and 21.6 MB that
// the 8 MB cap dropped from the frozen replay, and colmex.mx an animated GIF of 38 MB. Images up to 64 MB, a page up to
// 128 MB of resources; the manifest grows with the base64 bodies.
const IMAGE_BYTES=64000000;
// Icon fonts with every glyph weigh 3 to 11 MB (Material Symbols, one site); without the font each
// icon shows its name as text.
const FONT_BYTES=16000000;
// An embedded page may be as large as the page itself (Power BI, ufpr.br).
function resourceLimit(mime){if(/^text\/html(?:;|$)/i.test(mime||''))return DOCUMENT_BYTES;if(/^(text\/css|(?:application|text)\/(?:javascript|ecmascript|x-javascript))(?:;|$)/i.test(mime||''))return 16000000;if(/^image\//i.test(mime||''))return IMAGE_BYTES;if(/^(?:font\/|application\/(?:x-)?font|application\/vnd\.ms-(?:fontobject|opentype))/i.test(mime||''))return FONT_BYTES;return /^(video|audio)\//i.test(mime||'')?8000000:2000000;}
const DOCUMENT_BYTES=8000000;
const TOTAL_RESOURCE_BYTES=128000000;
// Transport entries include captured native responses and bounded recovery
// resources. This cap never increases acquisition requests or byte budgets.
const SNAPSHOT_ASSET_ENTRIES=2000;
const MANIFEST_BYTES=192*1024*1024;
module.exports={VERSION,IMAGE_BYTES,resourceLimit,DOCUMENT_BYTES,TOTAL_RESOURCE_BYTES,MANIFEST_BYTES,SNAPSHOT_ASSET_ENTRIES};
