const test = require('node:test');
const assert = require('node:assert/strict');
const {
  STYLE_PRESETS, STYLE_TAIL, ASPECTS, WALLPAPER_GROUPS, WALLPAPER_PRESETS, DESKTOP_PRESETS, SCREEN_PRESETS, CINEMATIC_SUFFIX, styledPrompt, cinematicOn, aspectSize, presetAspect, upscaleWorthIt, renderAspect, cropAspect, wholeAspect
} = require('../app/static/presets.js');

test('styledPrompt sends the prompt as written without a style', () => {
  assert.equal(styledPrompt('a fox', null, false), 'a fox');
});

test('styledPrompt appends the style, then Cinematic, then the no-text tail', () => {
  const amoled = STYLE_PRESETS.find(s => s.id === 'amoled');
  assert.equal(styledPrompt('a fox', amoled, true), `a fox, ${amoled.suffix}, ${CINEMATIC_SUFFIX}, ${STYLE_TAIL}`);
  assert.equal(styledPrompt('a fox', null, true), `a fox, ${CINEMATIC_SUFFIX}, ${STYLE_TAIL}`);
});

test('Cinematic applies only to Pixel presets and only when switched on', () => {
  assert.equal(cinematicOn({ preset: 'pixel-native', cinematic: true }), true);
  assert.equal(cinematicOn({ preset: 'pixel-native', cinematic: false }), false);
  assert.equal(cinematicOn({ preset: 'iphone-native', cinematic: true }), false);
  assert.equal(cinematicOn(null), false);
});

test('aspectSize keeps the pixel budget in multiples of 64', () => {
  assert.deepEqual(aspectSize('1:1', { width: 1024, height: 1024 }), { width: 1024, height: 1024 });
  assert.deepEqual(aspectSize('9:16', { width: 1024, height: 1024 }), { width: 768, height: 1344 });
  assert.deepEqual(aspectSize('9:19.5', { width: 1024, height: 1024 }), { width: 704, height: 1536 });
});

test('phone presets never render taller than 9:16, the shape SD models handle without duplicating subjects', () => {
  const base = { width: 1024, height: 1024 };
  for (const p of WALLPAPER_PRESETS) {
    const size = aspectSize(renderAspect(presetAspect(p)), base);
    assert.ok(size.height / size.width <= 16 / 9 + 0.01, `${p.id} renders ${size.width}x${size.height}`);
    assert.ok(Math.abs(size.width * size.height / (base.width * base.height) - 1) < 0.1, `${p.id} budget`);
  }
  assert.deepEqual(aspectSize(renderAspect('9:20'), base), { width: 768, height: 1344 });
  assert.equal(renderAspect('9:16'), '9:16');
  assert.equal(renderAspect('2:3'), '2:3');
});

test('tall presets send a whole-number crop shape; 9:16 and wider shapes need no crop', () => {
  assert.deepEqual(cropAspect('9:20'), [9, 20]);
  assert.deepEqual(cropAspect('9:19.5'), [18, 39]);
  assert.equal(cropAspect('9:16'), null);
  assert.equal(cropAspect('2:3'), null);
  for (const p of WALLPAPER_PRESETS.filter(p => !p.native && p.aspect !== '9:16')) {
    const [a, b] = p.aspect.split(':').map(Number);
    const [ca, cb] = cropAspect(p.aspect);
    assert.ok(Number.isInteger(ca) && Number.isInteger(cb) && cb <= 100, p.id);
    assert.ok(Math.abs(ca / cb - a / b) < 1e-9, `${p.id} keeps its shape`);
  }
});

test('preset aspects parse', () => {
  for (const p of WALLPAPER_PRESETS) {
    const [a, b] = presetAspect(p).split(':').map(Number);
    assert.ok(a > 0 && b > a, p.id);
  }
});

test('desktop presets parse as landscape and preserve pixel budget in multiples of 64', () => {
  assert.ok(DESKTOP_PRESETS.length >= 5);
  assert.equal(SCREEN_PRESETS.length, WALLPAPER_PRESETS.length + DESKTOP_PRESETS.length);
  const base = { width: 1024, height: 1024 };
  for (const p of DESKTOP_PRESETS) {
    const [a, b] = presetAspect(p).split(':').map(Number);
    assert.ok(a > 0 && a > b, `${p.id} should be landscape`);
    const size = aspectSize(renderAspect(presetAspect(p)), base);
    assert.equal(size.width % 64, 0, `${p.id} width multiple of 64`);
    assert.equal(size.height % 64, 0, `${p.id} height multiple of 64`);
    assert.ok(Math.abs(size.width * size.height / (base.width * base.height) - 1) < 0.1, `${p.id} budget`);
  }
});

test('upscale model runs only for at least 2x enlargement', () => {
  const pixel = WALLPAPER_PRESETS.find(p => p.id === 'pixel-native').native;
  assert.equal(upscaleWorthIt({ width: 832, height: 1216 }, pixel), false);  // SDXL ~1 MP
  assert.equal(upscaleWorthIt({ width: 512, height: 1152 }, pixel), true);   // SD1.5-sized render
});

test('Pixel 10 variants have distinct exact screen sizes', () => {
  assert.deepEqual(WALLPAPER_PRESETS.find(p => p.id === 'pixel10').native, { width: 1080, height: 2424 });
  assert.deepEqual(WALLPAPER_PRESETS.find(p => p.id === 'pixel10-pro').native, { width: 1280, height: 2856 });
  assert.deepEqual(WALLPAPER_PRESETS.find(p => p.id === 'pixel10-pro-xl').native, { width: 1344, height: 2992 });
});

test('cinematic mode renders to the requested aspect instead of forcing 9:16 center crop', () => {
  assert.equal(renderAspect('1344:2992', true), '1344:2992');
  assert.equal(renderAspect('1344:2992'), '9:16');
});

test('video sizes follow resolution and orientation', () => {
  const { videoSize, videoShape } = require('../app/static/presets.js');
  assert.deepEqual(videoSize('720p', 'portrait'), { width: 720, height: 1280 });
  assert.deepEqual(videoSize('480p', 'square'), { width: 480, height: 480 });
  assert.deepEqual(videoShape({ width: 1280, height: 720 }), { res: '720p', orient: 'landscape' });
  assert.equal(videoSize('4k', 'landscape'), null);
});

test('phone presets cover recent Pixel and Galaxy screens, each in a known brand group', () => {
  const groups = new Set(WALLPAPER_GROUPS.map(g => g.id));
  for (const p of WALLPAPER_PRESETS) assert.ok(groups.has(p.group), `${p.id} group`);
  const native = id => WALLPAPER_PRESETS.find(p => p.id === id).native;
  assert.deepEqual(native('samsung-native'), { width: 1080, height: 2340 });
  assert.deepEqual(native('galaxy-ultra'), { width: 1440, height: 3120 });
  assert.equal(new Set(WALLPAPER_PRESETS.map(p => p.id)).size, WALLPAPER_PRESETS.length);
  // The server fits to at most 4096 a side.
  for (const p of SCREEN_PRESETS.filter(p => p.native)) assert.ok(Math.max(p.native.width, p.native.height) <= 4096, p.id);
});

test('Cinematic is offered on every Pixel phone preset except the near-square Fold, and on no other brand', () => {
  for (const p of WALLPAPER_PRESETS) assert.equal(!!p.cinematic, p.group === 'pixel' && p.id !== 'pixel-fold', p.id);
});

test('wholeAspect gives the server a whole-number crop for any preset shape, 9:16 included', () => {
  assert.deepEqual(wholeAspect('9:16'), [9, 16]);
  assert.deepEqual(wholeAspect('9:19.5'), [18, 39]);
  for (const p of WALLPAPER_PRESETS.filter(p => p.aspect)) {
    const [a, b] = wholeAspect(p.aspect);
    assert.ok(a >= 1 && b <= 100 && a / b >= 0.25, p.id);
  }
});
