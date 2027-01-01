const test=require('node:test'),assert=require('node:assert/strict');
const {contextOptions,lighthouseFlags,viewport}=require('../desktop_profile');
test('desktop context and Lighthouse share dimensions without mobile emulation',()=>{
 assert.deepEqual(viewport,{width:1920,height:1080});
 assert.equal(contextOptions().isMobile,false);
 const flags=lighthouseFlags();assert.equal(flags.formFactor,'desktop');assert.equal(flags.screenEmulation.mobile,false);
 assert.equal(flags.screenEmulation.width,viewport.width);assert.equal(flags.screenEmulation.height,viewport.height);
 assert.equal(lighthouseFlags(true).screenEmulation.disabled,true);assert.equal(lighthouseFlags(true).disableFullPageScreenshot,true);
 const first=contextOptions();first.viewport.width=1;assert.equal(contextOptions().viewport.width,1920);
});

test('a per-request screen size stays inside its own scope', async () => {
  const profile = require('../desktop_profile');
  assert.equal(profile.VERSION, 'desktop-1920x1080-eager-images-no-sw-webgl-v6');
  const seen = await Promise.all(['1366x768', '1280x720'].map(size => profile.withViewport(size, async () => {
    await new Promise(resolve => setTimeout(resolve, 5));
    return [profile.contextOptions().viewport.width, profile.lighthouseFlags().screenEmulation.height, profile.childEnvironment().HARNESS_VIEWPORT];
  })));
  assert.deepEqual(seen, [[1366, 768, '1366x768'], [1280, 720, '1280x720']]);
  assert.deepEqual(profile.viewport, { width: 1920, height: 1080 });
  assert.deepEqual(profile.withViewport('1440x1000', () => profile.contextOptions().viewport), { width: 1440, height: 1000 });
  assert.throws(() => profile.withViewport('800x600', () => {}), /Unsupported viewport/);
});

test('the declared identity reaches every browser of its request and says it is automated', async () => {
  const profile = require('../desktop_profile');
  assert.equal('userAgent' in profile.contextOptions(), false);
  assert.equal(profile.lighthouseFlags().emulatedUserAgent, false);
  const [agent, flags, snapshot, child] = await profile.withViewport(null, async () => {
    await new Promise(resolve => setTimeout(resolve, 5));
    return [profile.contextOptions().userAgent, profile.lighthouseFlags(), profile.lighthouseFlags(true), profile.childEnvironment()];
  }, 'declared');
  assert.match(agent, /WebAccessibilityStudy\/1\.0; automated academic research\) Chrome\/\d+\.0\.0\.0/);
  assert.equal(flags.emulatedUserAgent, false, 'its browser already declares it');
  assert.equal(snapshot.emulatedUserAgent, false, 'the snapshot reads a tab that already has it');
  assert.equal(child.HARNESS_BROWSER_IDENTITY, 'declared');
  const {execFileSync} = require('node:child_process');
  const seen = execFileSync(process.execPath, ['-p', "require('./desktop_profile').contextOptions().userAgent"], {env: child, encoding: 'utf8', cwd: require('node:path').join(__dirname, '..')});
  assert.equal(seen.trim(), agent);
  assert.throws(() => profile.withViewport(null, () => {}, 'person'), /Unsupported browser identity/);
});
