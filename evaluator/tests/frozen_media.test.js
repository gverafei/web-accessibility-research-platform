const test=require('node:test'),assert=require('node:assert/strict');
const {response,complete}=require('../frozen_media');
test('frozen media honors initial, seek, suffix and invalid ranges without live access',()=>{
 const asset={body:Buffer.from('0123456789'),mime:'video/webm',headers:{'access-control-allow-origin':'*'}};
 for(const [range,body,header]of [['bytes=0-3','0123','bytes 0-3/10'],['bytes=6-','6789','bytes 6-9/10'],['bytes=-2','89','bytes 8-9/10']]){
  const r=response(asset,range);assert.equal(r.status,206);assert.equal(r.body.toString(),body);assert.equal(r.headers['content-range'],header);assert.equal(r.headers['access-control-allow-origin'],'*');
 }
 assert.equal(response(asset,'bytes=20-').status,416);assert.equal(response(asset,'bytes=0-1,3-4').status,416);assert.equal(response(asset).body.length,10);
});
test('partial acquisition retains original fragments and appends bounded complete media once',async()=>{
 const fragment={url:'https://example.com/a.webm',mime:'video/webm',body:Buffer.from('34').toString('base64'),http_status:206,sha256:'old',headers:{'content-range':'bytes 3-4/10'}};
 const assets=[fragment],errors=[],visited=[];let requests=0;
 const fetch=async()=>{requests++;return {status:206,headers:{'content-range':'bytes 0-9/10'},body:Buffer.from('0123456789')};};
 await complete(assets,errors,fetch,async u=>visited.push(u));assert.equal(errors.length,0);assert.equal(assets[0],fragment);assert.equal(assets[1].http_status,200);assert.equal(assets[1].media_capture.complete,true);assert.deepEqual(visited,[fragment.url]);
 await complete(assets,errors,fetch,async()=>{});assert.equal(requests,1);
});
test('incomplete or oversized media cannot be presented as a complete frozen resource',async()=>{
 const assets=[{url:'https://example.com/a.webm',mime:'video/webm',body:'eA==',http_status:206}],errors=[];
 await complete(assets,errors,async()=>({status:206,headers:{'content-range':'bytes 1-2/10'},body:Buffer.from('12')}),async()=>{});
 assert.equal(assets.length,2);assert.equal(assets[1].http_status,206);assert.equal(assets[1].media_capture.complete,false);assert.equal(errors[0].kind,'incomplete_media');
});

test('recorded partial ranges keep original offsets and total, deny holes and conflicting overlaps',()=>{
 const {assemble}=require('../frozen_media');
 const part=(start,bytes)=>({url:'https://example.com/a.webm',mime:'video/webm',http_status:206,headers:{'content-range':`bytes ${start}-${start+bytes.length-1}/20`},body:Buffer.from(bytes)});
 const asset=assemble([part(10,'ABCDEFGHIJ'),part(0,'01234'),part(3,'3456')]);
 for(const [range,body,header]of [['bytes=0-','0123456','bytes 0-6/20'],['bytes=12-15','CDEF','bytes 12-15/20'],['bytes=-2','IJ','bytes 18-19/20']]){
  const result=response(asset,range);assert.equal(result.status,206);assert.equal(result.body.toString(),body);assert.equal(result.headers['content-range'],header);
 }
 assert.equal(response(asset,'bytes=7-').status,416);
 assert.equal(response(part(10,'ABCDEFGHIJ')).headers['content-range'],'bytes 10-19/20');
 assert.throws(()=>assemble([part(0,'01234'),part(3,'xx')]),/overlap/);
 assert.throws(()=>assemble([{...part(0,'01234'),headers:{'content-range':'bytes 0-5/20'}}]),/Invalid/);
});
test('bounded recovery keeps an actual prefix for an oversized observed movie, without repeating it',async()=>{
 const assets=[],errors=[],attempted=new Set(),observed=[{url:'https://example.com/large.webm',mime:'video/webm',headers:{}}];let calls=0;
 const fetch=async()=>{calls++;return {status:206,headers:{'content-range':'bytes 0-4/20','content-length':'5'},body:Buffer.from('01234')};};
 for(let i=0;i<3;i++)await complete(assets,errors,fetch,async()=>{},attempted,observed);
 assert.equal(calls,1);assert.equal(assets.length,1);assert.equal(assets[0].media_capture.complete,false);
 assert.equal(assets[0].headers['content-range'],'bytes 0-4/20');assert.equal(assets[0].headers['content-length'],undefined);
});

test('complete media has an explicit eight-megabyte limit with bounded code/CSS and smaller opaque resources',()=>{const {resourceLimit}=require('../evidence_limits');assert.equal(resourceLimit('video/webm'),8000000);assert.equal(resourceLimit('audio/ogg'),8000000);assert.equal(resourceLimit('image/png'),64000000);for(const font of ['font/woff2','application/font-woff2','application/x-font-ttf','application/vnd.ms-fontobject'])assert.equal(resourceLimit(font),16000000);assert.equal(resourceLimit('text/javascript'),16000000);assert.equal(resourceLimit('text/css; charset=utf-8'),16000000);assert.equal(resourceLimit('application/octet-stream'),2000000);});

test('observed loaded video records a genuine complete HLS root and its redirects for declared recovery',async()=>{
 const url='https://example.com/playback',final='https://cdn.example.com/root',body=Buffer.from('#EXTM3U\n#EXTINF:5,\nfirst.ts\n');
 const assets=[],errors=[],visited=[];let reserved=0;
 await complete(assets,errors,async u=>u===url?{status:302,headers:{location:final},body:Buffer.alloc(0)}:{status:200,headers:{'content-type':'application/vnd.apple.mpegurl','access-control-allow-origin':'*'},body},async u=>visited.push(u),new Set(),[{url,mime:'video/unknown',observed_kind:'VIDEO',headers:{}}],n=>reserved+=n);
 assert.equal(errors.length,0);assert.equal(assets.length,1);assert.equal(assets[0].url,final);assert.equal(assets[0].redirect_chain[0].from,url);assert.equal(assets[0].headers['access-control-allow-origin'],'*');assert.equal(reserved,body.length);assert.deepEqual(visited,[url,final]);
 await require('../declared_hls_resources').complete(assets,errors,async u=>{assert.equal(u,'https://cdn.example.com/first.ts');return {status:200,headers:{'content-type':'video/mp2t'},body:Buffer.from('actual-segment')};},async()=>{});
 assert.equal(assets.length,2);assert.equal(errors.length,0);
});
test('observed HLS rejects wrong MIME, false signatures, partial playlists and oversized opaque bodies',async()=>{
 const valid=Buffer.from('#EXTM3U\n#EXTINF:5,\nfirst.ts\n');
 for(const result of [
  {status:200,headers:{'content-type':'text/html'},body:valid},
  {status:200,headers:{'content-type':'application/vnd.apple.mpegurl'},body:Buffer.from('<html>not a playlist</html>')},
  {status:200,headers:{'content-type':'application/vnd.apple.mpegurl'},body:Buffer.from('#EXTM3Ugarbage')},
  {status:206,headers:{'content-type':'application/vnd.apple.mpegurl','content-range':`bytes 0-${valid.length-1}/${valid.length+20}`},body:valid},
  {status:200,headers:{'content-type':'application/vnd.apple.mpegurl'},body:Buffer.concat([valid,Buffer.alloc(2000000)])}
 ]){
  const assets=[],errors=[];let reserved=0;
  await complete(assets,errors,async()=>result,async()=>{},new Set(),[{url:'https://example.com/playback',mime:'video/unknown',observed_kind:'VIDEO'}],n=>reserved+=n);
  assert.equal(assets.length,0);assert.equal(errors.length,1);assert.equal(reserved,0);
 }
});
test('a complete ranged HLS response retains its bytes without retaining a misleading partial header',async()=>{
 const body=Buffer.from('#EXTM3U\r\n#EXT-X-ENDLIST\r\n'),assets=[],errors=[];
 await complete(assets,errors,async()=>({status:206,headers:{'content-type':'audio/x-mpegurl; charset=utf-8','content-range':`bytes 0-${body.length-1}/${body.length}`},body}),async()=>{},new Set(),[{url:'https://example.com/playback',mime:'video/unknown',observed_kind:'VIDEO'}]);
 assert.equal(errors.length,0);assert.equal(assets[0].http_status,200);assert.equal(assets[0].headers['content-range'],undefined);assert.equal(Buffer.from(assets[0].body,'base64').toString(),body.toString());
});
test('native selected-only recovery keeps unrelated segment fragments and spends no bytes completing them',async()=>{
 const fragment={url:'https://cdn.example.com/old-segment',mime:'video/mp2t',http_status:206,headers:{'content-range':'bytes 0-2/10000000'},body:Buffer.from('abc').toString('base64')};
 const assets=[fragment],errors=[],calls=[];let reserved=0;const selected='https://cdn.example.com/selected-playlist';
 await complete(assets,errors,async url=>{calls.push(url);return {status:200,headers:{'content-type':'application/vnd.apple.mpegurl'},body:Buffer.from('#EXTM3U\n#EXT-X-ENDLIST\n')};},async()=>{},new Set(),[{url:selected,mime:'video/unknown',observed_kind:'VIDEO'}],n=>reserved+=n,true);
 assert.deepEqual(calls,[selected]);assert.equal(assets[0],fragment);assert.equal(assets.length,2);assert.equal(errors.length,0);assert.equal(reserved,Buffer.from(assets[1].body,'base64').length);
 const emptyAssets=[fragment];await complete(emptyAssets,[],async()=>assert.fail('MSE segment is already frozen'),async()=>{},new Set(),[],()=>assert.fail('No completion reservation'),true);assert.deepEqual(emptyAssets,[fragment]);
});
test('an already captured native redirect alias is not downloaded again as a different playlist',async()=>{
 const original={url:'https://cdn.example.com/native-signed/root',mime:'application/vnd.apple.mpegurl',http_status:200,body:Buffer.from('#EXTM3U\n#EXT-X-ENDLIST\n').toString('base64'),redirect_chain:[{from:'https://example.com/current-source',to:'https://cdn.example.com/native-signed/root',status:302}]};
 const assets=[original],errors=[];
 await complete(assets,errors,async()=>assert.fail('Do not replace an already frozen native root'),async()=>{},new Set(),[{url:'https://example.com/current-source',mime:'video/unknown',observed_kind:'VIDEO'}],()=>assert.fail('No duplicate reservation'),true);
 assert.deepEqual(assets,[original]);assert.deepEqual(errors,[]);
});

test('selected media fragments are HTTP keys while original requested identity is recorded',async()=>{
 const media=require('../frozen_media'),url='https://media.example/video.webm',body=Buffer.from('original');let requested=[];
 const result=await media.complete([],[],async u=>{requested.push(u);return{status:200,headers:{'content-type':'video/webm'},body};},async()=>{},new Set(),[{url:url+'#t=0.1',mime:'video/unknown',observed_kind:'VIDEO'}],()=>{},true);
 assert.deepEqual(requested,[url]);assert.equal(result.assets[0].url,url);assert.equal(result.assets[0].media_capture.requested_url,url+'#t=0.1');
 requested=[];await media.complete(result.assets,[],async u=>{requested.push(u);},async()=>{},new Set(),[{url:url+'#t=1',mime:'video/unknown',observed_kind:'VIDEO'}],()=>{},true);assert.deepEqual(requested,[]);
});
test('a server too slow for the whole prefix still leaves the start of its video',async()=>{
 const total=9900000,asked=[],url='https://slow.example/home.mp4';
 const serve=slowest=>async(_url,limit)=>{asked.push(limit);if(limit>slowest)throw Error('apiRequestContext.get: Timeout 15000ms exceeded.');
  return {status:206,headers:{'content-type':'video/mp4','content-range':`bytes 0-${limit-1}/${total}`},body:Buffer.alloc(limit)};};
 const observed=[{url,mime:'video/unknown',observed_kind:'VIDEO'}],assets=[],errors=[];
 await complete(assets,errors,serve(2000000),async()=>{},new Set(),observed);
 assert.deepEqual(asked,[8000000,2000000]);assert.equal(assets.length,1);assert.equal(assets[0].headers['content-range'],'bytes 0-1999999/'+total);
 asked.length=0;const lost=[];await complete([],lost,serve(1000),async()=>{},new Set(),observed);
 assert.deepEqual(asked,[8000000,2000000]);assert.match(lost[0].reason,/Timeout/);
 asked.length=0;await complete([],lost,async()=>{asked.push(1);throw Error('certificate has expired');},async()=>{},new Set(),observed);
 assert.equal(asked.length,1,'only a timeout asks again');
});

test('an oversized video keeps its whole prefix while the page has few resources, and 4 MB afterwards',async()=>{
 const total=52770695,urls=Array.from({length:8},(_,i)=>`https://videos.example/${i}.webm`),assets=[];
 const serve=async(_url,limit)=>({status:206,headers:{'content-type':'video/webm','content-range':`bytes 0-${limit-1}/${total}`},body:Buffer.alloc(limit)});
 await complete(assets,[],serve,async()=>{},new Set(),urls.map(url=>({url,mime:'video/unknown',observed_kind:'VIDEO'})));
 assert.deepEqual(assets.map(a=>a.media_capture.bytes),[8,8,8,8,8,8,4,4].map(mb=>mb*1e6));
});

test('the media of a secure page is requested over HTTPS, as the browser does',()=>{
 const {requestedUrl}=require('../frozen_media');
 assert.equal(requestedUrl('http://unsj.example/a.mp4','https://www.unsj.example/'),'https://unsj.example/a.mp4');
 assert.equal(requestedUrl('http://unsj.example/a.mp4','http://www.unsj.example/'),'http://unsj.example/a.mp4');
 assert.equal(requestedUrl('https://unsj.example/a.mp4','https://www.unsj.example/'),'https://unsj.example/a.mp4');
});
test('a bounded WebM keeps the index that follows its clusters',async()=>{
 const id=hex=>Buffer.from(hex,'hex'),size=n=>Buffer.from([0x40|(n>>8),n&255]),long=n=>{const b=Buffer.alloc(8);b.writeBigUInt64BE(BigInt(n)|(1n<<56n));return b;};
 const element=(name,body)=>Buffer.concat([id(name),size(body.length),body]);
 const cuesAt=9000000,position=Buffer.alloc(4);position.writeUInt32BE(cuesAt);
 const head=element('114d9b74',element('4dbb',Buffer.concat([element('53ab',id('1c53bb6b')),element('53ac',position)])));
 const start=Buffer.concat([element('1a45dfa3',Buffer.from('4282847765626d','hex')),id('18538067'),long(9500000)]),total=start.length+9500000;
 const whole=Buffer.alloc(total,1);start.copy(whole);head.copy(whole,start.length);
 const asked=[],assets=[],errors=[];
 const fetch=async(url,limit,range)=>{asked.push(range);const from=range?Number(/=(\d+)/.exec(range)[1]):0,body=whole.subarray(from,Math.min(total,from+limit));return {status:206,headers:{'content-type':'video/webm','content-range':`bytes ${from}-${from+body.length-1}/${total}`},body};};
 await require('../frozen_media').complete(assets,errors,fetch,async()=>{},new Set(),[{url:'https://example.org/v.webm',mime:'video/unknown',observed_kind:'VIDEO'}]);
 assert.equal(assets.length,2);assert.equal(assets[1].media_capture.index_tail,true);
 assert.ok(assets[1].media_capture.start<=start.length+cuesAt);assert.match(asked[1],/^bytes=8388608-/);
});
test('a server that ignores ranges still leaves the bounded part that was asked for',()=>{
 const {cutRange,fragment}=require('../frozen_media'),body=Buffer.from('0123456789'),headers={'content-type':'video/mp4','content-length':'10'};
 const first=cutRange(200,headers,body,'bytes=0-3',4),last=cutRange(200,headers,body,'bytes=8-9',2);
 assert.equal(first.status,206);assert.equal(first.body.toString(),'0123');assert.equal(first.headers['content-range'],'bytes 0-3/10');
 assert.equal(last.body.toString(),'89');assert.equal(fragment({http_status:206,...last}).start,8);
 assert.equal(cutRange(206,headers,body,'bytes=0-3',4),null);assert.equal(cutRange(200,{'content-type':'text/html'},body,'bytes=0-3',4),null);
});
test('a bounded fragmented MP4 keeps the header of every fragment, not its samples',async()=>{
 const box=(type,bytes)=>{const b=Buffer.alloc(bytes);b.writeUInt32BE(bytes);b.write(type,4,'latin1');return b;};
 const parts=[box('ftyp',36),box('moov',1329)],headers=[];let at=1365;
 for(let i=0;i<12;i++){headers.push(at);parts.push(box('moof',3324),box('mdat',1385062));at+=1388386;}
 headers.push(at);parts.push(box('mfra',1554));
 const whole=Buffer.concat(parts),total=whole.length,assets=[],errors=[];
 const fetch=async(url,limit,range)=>{const from=range?Number(/=(\d+)/.exec(range)[1]):0,body=whole.subarray(from,Math.min(total,from+limit));return {status:206,headers:{'content-type':'video/mp4','content-range':`bytes ${from}-${from+body.length-1}/${total}`},body};};
 const {complete,assemble,response}=require('../frozen_media');
 await complete(assets,errors,fetch,async()=>{},new Set(),[{url:'https://example.org/v.mp4',mime:'video/unknown',observed_kind:'VIDEO'}]);
 const video=assemble(assets.map(a=>({...a,body:Buffer.from(a.body,'base64')})));
 for(const offset of headers)assert.equal(response(video,`bytes=${offset}-`).status,206,'header at '+offset);
 assert.ok(assets.slice(1).every(a=>a.media_capture.fragment_header&&a.media_capture.bytes<=65536));
 assert.deepEqual(errors.map(e=>e.reason),['Bounded recorded fragment; full playback is not captured']);
});
test('text is served under the encoding the browser recorded it in, and bytes that are not UTF-8 stay as declared',()=>{
 const {response}=require('../frozen_media'),type=(body,mime)=>response({url:'https://a.test/',mime,http_status:200,headers:{},body}).headers['content-type'];
 assert.equal(type(Buffer.from('Programação'),'text/html; charset=iso-8859-1'),'text/html; charset=utf-8');
 assert.equal(type(Buffer.from('Programação','latin1'),'text/html; charset=iso-8859-1'),'text/html; charset=iso-8859-1');
 assert.equal(type(Buffer.from('plain'),'text/css'),'text/css');
 assert.equal(type(Buffer.from('é'),'image/png'),'image/png');
});
