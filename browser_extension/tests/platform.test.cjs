const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=name=>fs.readFileSync(path.join(__dirname,'..',name),'utf8');

/* A top-level `const` is not a property of globalThis: the copy built for another
   platform kept calling localhost, because every reader fell back to it. */
test('the address written in platform.js is the one the other scripts read',()=>{
  const context=vm.createContext({});
  vm.runInContext(read('platform.js').replace('http://localhost','https://platform.example'),context);
  const readers=['sidepanel.js','service-worker.js','results.js'].map(read).join('\n').match(/globalThis\.PLATFORM \|\| '[^']+'/g);
  assert.ok(readers.length>=4);
  for(const expression of readers)assert.equal(vm.runInContext(`(${expression})`,context),'https://platform.example');
});

test('the build script writes the address in the same form',()=>{
  const script=fs.readFileSync(path.join(__dirname,'../../scripts/build_extension.sh'),'utf8');
  assert.match(script,/\\nglobalThis\.PLATFORM = '%s';/);
  assert.match(read('platform.js'),/^globalThis\.PLATFORM = 'http:\/\/localhost';$/m);
});
