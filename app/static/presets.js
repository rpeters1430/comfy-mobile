// Wallpaper presets and the pure prompt/size helpers built on them. A plain script so app.js can use the
// globals, and a CommonJS module so tests/presets.test.js can run it under Node.
const STYLE_PRESETS = [
  { id: 'amoled', label: '🌑 AMOLED Dark', suffix: 'phone wallpaper, pure black background, deep shadows, glowing accents, high contrast, minimal, vertical composition' },
  { id: 'minimal', label: '◻️ Minimal', suffix: 'minimalist phone wallpaper, clean simple shapes, lots of negative space, soft muted palette, uncluttered, vertical composition' },
  { id: 'gradient', label: '🌈 Gradient', suffix: 'abstract gradient phone wallpaper, smooth flowing color blend, soft grain, no text, vertical composition' },
  { id: 'nature', label: '🏔️ Landscape', suffix: 'scenic landscape phone wallpaper, dramatic natural light, sharp detail, atmospheric depth, vertical composition, photography' },
  { id: 'anime', label: '🌸 Anime', suffix: 'anime style phone wallpaper, vibrant colors, detailed background art, cinematic lighting, vertical composition' },
  { id: 'cyberpunk', label: '🌃 Neon City', suffix: 'cyberpunk phone wallpaper, neon lights, rain-soaked streets, magenta and cyan glow, night, vertical composition' },
  { id: 'space', label: '🪐 Space', suffix: 'cosmic phone wallpaper, nebula, starfield, distant planets, deep space colors, vertical composition' },
  { id: 'lowpoly', label: '🔷 Low Poly', suffix: 'low poly geometric phone wallpaper, faceted shapes, flat shading, crisp edges, vertical composition' },
  { id: 'watercolor', label: '🎨 Watercolor', suffix: 'watercolor painting phone wallpaper, soft washes, paper texture, gentle bleeding edges, vertical composition' },
  { id: 'pixel', label: '👾 Pixel Art', suffix: 'pixel art phone wallpaper, retro 16-bit style, limited palette, crisp pixels, vertical composition' },
];
// The middle of the screen sits under the clock and app icons, so every style asks for no text.
const STYLE_TAIL = 'no text, no watermark';


function styledPrompt(text, style, cinematic) {
  return [text, style?.suffix, cinematic ? CINEMATIC_SUFFIX : null, style || cinematic ? STYLE_TAIL : null].filter(Boolean).join(', ');
}

const ASPECTS = ['1:1', '2:3', '3:2', '3:4', '4:3', '4:5', '9:16', '16:9', '16:10', '21:9'];

// Phone screens by brand, newest models first. `group` heads each row on the phone; ids are stored in saved
// settings, so keep an id when its label or size is updated. Exact sizes are the screens' native pixels.
const WALLPAPER_GROUPS = [
  { id: 'pixel', label: '📱 Google Pixel' },
  { id: 'galaxy', label: '🌌 Samsung Galaxy' },
  { id: 'iphone', label: '🍏 iPhone' },
  { id: 'other', label: '📐 Other phones' },
];

const WALLPAPER_PRESETS = [
  { id: 'pixel10', group: 'pixel', label: 'Pixel 9 / 10 (1080×2424)', aspect: null, native: { width: 1080, height: 2424 }, cinematic: true, desc: 'Exact screen of the Pixel 9, 9a, 10 and 10a' },
  { id: 'pixel10-pro', group: 'pixel', label: 'Pixel 9 Pro / 10 Pro (1280×2856)', aspect: null, native: { width: 1280, height: 2856 }, cinematic: true, desc: 'Exact screen of the Pixel 9 Pro and 10 Pro' },
  { id: 'pixel10-pro-xl', group: 'pixel', label: 'Pixel 9 / 10 Pro XL (1344×2992)', aspect: null, native: { width: 1344, height: 2992 }, cinematic: true, desc: 'Exact screen of the Pixel 9 Pro XL, 10 Pro XL and 8 Pro' },
  { id: 'pixel-fold', group: 'pixel', label: 'Pixel Pro Fold inner (2076×2152)', aspect: null, native: { width: 2076, height: 2152 }, desc: 'Exact inner screen of the Pixel 9 Pro Fold and 10 Pro Fold' },
  { id: 'pixel-native', group: 'pixel', label: 'Pixel 8 / 7 (1080×2400)', aspect: null, native: { width: 1080, height: 2400 }, cinematic: true, desc: 'Exact screen of the Pixel 8, 8a and 7' },
  { id: 'pixel', group: 'pixel', label: 'Any Pixel (20:9)', aspect: '9:20', native: null, cinematic: true, desc: 'Pixel 20:9 shape at the model’s own resolution' },
  { id: 'samsung-native', group: 'galaxy', label: 'Galaxy S24 / S25 / S26 (1080×2340)', aspect: null, native: { width: 1080, height: 2340 }, desc: 'Exact screen of the Galaxy S24, S25, S26 and A55/A56' },
  { id: 'galaxy-ultra', group: 'galaxy', label: 'Galaxy S+ / Ultra (1440×3120)', aspect: null, native: { width: 1440, height: 3120 }, desc: 'Exact screen of the Galaxy S24–S26 Plus, Ultra and S25 Edge' },
  { id: 'galaxy-fold', group: 'galaxy', label: 'Galaxy Z Fold7 inner (1968×2184)', aspect: null, native: { width: 1968, height: 2184 }, desc: 'Exact inner screen of the Galaxy Z Fold7' },
  { id: 'galaxy-flip', group: 'galaxy', label: 'Galaxy Z Flip7 (1080×2520)', aspect: null, native: { width: 1080, height: 2520 }, desc: 'Exact main screen of the Galaxy Z Flip7' },
  { id: 'samsung', group: 'galaxy', label: 'Any Galaxy (19.5:9)', aspect: '9:19.5', native: null, desc: 'Galaxy 19.5:9 shape at the model’s own resolution' },
  { id: 'iphone-native', group: 'iphone', label: 'iPhone 16 Pro / 17 (1206×2622)', aspect: null, native: { width: 1206, height: 2622 }, desc: 'Exact screen of the iPhone 16 Pro, 17 and 17 Pro' },
  { id: 'iphone-max', group: 'iphone', label: 'iPhone Pro Max (1320×2868)', aspect: null, native: { width: 1320, height: 2868 }, desc: 'Exact screen of the iPhone 16 Pro Max and 17 Pro Max' },
  { id: 'iphone', group: 'iphone', label: 'Any iPhone (19.5:9)', aspect: '9:19.5', native: null, desc: 'iPhone 19.5:9 shape at the model’s own resolution' },
  { id: 'qhd-native', group: 'other', label: 'QHD (1440×2560)', aspect: null, native: { width: 1440, height: 2560 }, desc: 'Quad HD 16:9 vertical' },
  { id: 'story', group: 'other', label: 'Story (9:16)', aspect: '9:16', native: null, desc: '9:16 vertical canvas at the model’s own resolution' },
];

const DESKTOP_PRESETS = [
  { id: 'desktop-fhd', label: '🖥️ 1080p FHD (1920×1080)', aspect: null, native: { width: 1920, height: 1080 }, desc: 'Standard 1080p Desktop Display' },
  { id: 'desktop-qhd', label: '🖥️ 1440p QHD (2560×1440)', aspect: null, native: { width: 2560, height: 1440 }, desc: 'Quad HD 2K Desktop Monitor' },
  { id: 'desktop-4k', label: '🖥️ 4K UHD (3840×2160)', aspect: null, native: { width: 3840, height: 2160 }, desc: '4K Ultra HD Display' },
  { id: 'desktop-16-10', label: '💻 16:10 Laptop (2560×1600)', aspect: null, native: { width: 2560, height: 1600 }, desc: 'MacBook & 16:10 Laptop Displays' },
  { id: 'ultrawide-21-9', label: '🖥️ 21:9 Ultrawide (3440×1440)', aspect: null, native: { width: 3440, height: 1440 }, desc: '21:9 Ultrawide Curved Monitor' },
];

const SCREEN_PRESETS = [...WALLPAPER_PRESETS, ...DESKTOP_PRESETS];

// Pixel's Cinematic wallpaper cuts the main subject out of the background on-device and moves the layers
// in 3D, so it works best with one clear subject, real depth and good contrast. The parallax also zooms in a
// little, which crops the edges, and the lock-screen clock sits at the top, so the subject stays low and central.
// Kept short: SDXL reads about 75 tokens per chunk and ignores numbers like "12%", so long framing text only
// dilutes the user's own prompt.
const CINEMATIC_SUFFIX = 'single clear main subject in the lower middle of the frame, subject sharply separated from the background, ' +
  'strong sense of depth, uncluttered background, open space in the top third, nothing important near the edges';

function cinematicOn(c) { return !!(c?.cinematic && SCREEN_PRESETS.find(p => p.id === c.preset)?.cinematic); }

function aspectSize(aspect, base) {
  const [a, b] = aspect.split(':').map(Number);
  const area = base.width * base.height;
  const width = Math.max(256, Math.round(Math.sqrt(area * a / b) / 64) * 64);
  return { width, height: Math.max(256, Math.round(width * b / a / 64) * 64) };
}

// Exact-resolution presets render at the preset's shape within the workflow's own pixel budget, then the
// server upscales and center-crops the saved image to the screen (see workflow_controls._apply_fit).
// A 4x upscale model costs minutes on a 1.5 MP render; below 2x enlargement lanczos looks the same after the
// downscale to screen size, so the model is only worth running for small renders (SD1.5) or big screens.
function upscaleWorthIt(render, target) {
  return target.width * target.height >= 4 * render.width * render.height;
}

function presetAspect(p) { return p.native ? `${p.native.width}:${p.native.height}` : p.aspect; }

// SD 1.5/SDXL-family models duplicate the subject (a second torso, stacked faces) when asked for a canvas
// much taller or wider than 16:9. Phone screens are ~9:20, so those presets render at 9:16 and the saved
// image is center-cropped to the screen shape, trimming only the sides.
const MAX_STRETCH = 16 / 9;

function renderAspect(aspect, cinematic = false) {
  // For Cinematic-ready exports, render close to the target shape to avoid the destructive
  // 9:16 -> 9:20 center crop. Keep the older conservative behavior for standard wallpapers.
  if (cinematic) return aspect;
  const [a, b] = aspect.split(':').map(Number);
  return b / a > MAX_STRETCH ? '9:16' : a / b > MAX_STRETCH ? '16:9' : aspect;
}

// The server crops each saved image at its own size (a hires pass saves larger than the render), so the
// phone sends only the shape, in whole numbers: 9:19.5 -> [18, 39].
function cropAspect(aspect) {
  return renderAspect(aspect) === aspect ? null : wholeAspect(aspect);
}

// An aspect in whole numbers of at most 100, the form the server's crop takes.
function wholeAspect(aspect) {
  let [a, b] = aspect.split(':').map(Number);
  while (!(Number.isInteger(a) && Number.isInteger(b)) && b < 100) { a *= 2; b *= 2; }
  return [Math.round(a), Math.round(b)];
}

// Video sizes by resolution and orientation (LTX-style workflows that take an exact size).
const VIDEO_RESOLUTIONS = [{ id: '480p', short: 480, long: 848 }, { id: '720p', short: 720, long: 1280 }, { id: '1080p', short: 1080, long: 1920 }];
function videoSize(res, orient) {
  const r = VIDEO_RESOLUTIONS.find(x => x.id === res);
  if (!r) return null;
  return orient === 'portrait' ? { width: r.short, height: r.long } : orient === 'square' ? { width: r.short, height: r.short } : { width: r.long, height: r.short };
}
// The resolution and orientation a size matches, so the chips show the current choice.
function videoShape(size) {
  const orient = size.width > size.height ? 'landscape' : size.width < size.height ? 'portrait' : 'square';
  return { res: VIDEO_RESOLUTIONS.find(r => r.short === Math.min(size.width, size.height))?.id || '', orient };
}
// Photo-sized video workflows (Wan image-to-video) keep the photo's shape; quality sets its pixel count.
const VIDEO_QUALITY = [{ id: 'fast', label: 'Fast', megapixels: 0.35 }, { id: 'standard', label: 'Standard', megapixels: null }, { id: 'high', label: 'High', megapixels: 0.8 }];

if (typeof module !== 'undefined') {
  module.exports = { STYLE_PRESETS, STYLE_TAIL, ASPECTS, WALLPAPER_GROUPS, WALLPAPER_PRESETS, DESKTOP_PRESETS, SCREEN_PRESETS, CINEMATIC_SUFFIX, styledPrompt, cinematicOn, aspectSize, presetAspect, upscaleWorthIt, renderAspect, cropAspect, wholeAspect, VIDEO_RESOLUTIONS, videoSize, videoShape, VIDEO_QUALITY };
}
