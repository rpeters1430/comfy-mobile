const test = require('node:test');
const assert = require('node:assert/strict');
const { mergeHistory, nasJob, captionText, presetJob, modelGroups, loraTarget } = require('../app/static/mobile-tools.js');

test('NAS history restores rerun parameters while preserving device display state', () => {
 const remote = nasJob({id:'a', workflow:'Edit', prompt:'short', created:10, status:'success',
  params:{workflow_id:'edit.json', prompt:'full prompt', images:['upload.png'], seed:42, models:{'1':'model'}, stage:'render'}});
 const jobs = mergeHistory([{id:'a', created:10000, controlsText:'portrait'}, {id:'b',created:12000}], [remote]);
 assert.equal(jobs.length, 2);
 assert.equal(jobs[0].id, 'b');
 assert.equal(jobs[1].prompt, 'full prompt');
 assert.equal(jobs[1].controlsText, 'portrait');
 assert.equal(jobs[1].workflowId, 'edit.json');
 assert.equal(jobs[1].finished, true);
 assert.deepEqual(jobs[1].controls.models, {'1':'model'});
});

test('legacy records remain viewable without inventing rerun inputs', () => {
 const job = nasJob({id:'old', workflow:'Old', prompt:'cat', created:1, params:null, status:'success'});
 assert.equal(job.workflowId, undefined);
 assert.deepEqual(job.images, []);
 assert.equal(job.created, 1000);
});

test('caption editor reads only labelled preview outputs', () => {
 assert.deepEqual(captionText([{node:'mobile_review_positive',kind:'text',text:'portrait'},
  {node:'mobile_review_negative',kind:'text',text:'blur'}, {node:'other',kind:'text',text:'ignore'}]),
  {positive:'portrait',negative:'blur'});
});

test('named presets snapshot current defaults and exclude images', () => {
 const job = presetJob('one.json','cat',42, {models:[{node:'1'}],loras:[{node:'2'}],samplers:[{node:'3'}],captions:[{node:'4'}]},
  {models:{'1':'base'},loras:{'2':{name:'lora',strength:0.5,on:false}},sampling:{'3':{steps:20}},caption:{'4':{model:'vlm'}}}, {});
 assert.equal(job.models['1'], 'base');
 assert.equal(job.loras['2'].strength, 0);
 assert.equal(job.sampling['3'].steps, 20);
 assert.equal(job.caption['4'].model, 'vlm');
 assert.equal('images' in job, false);
 const video = presetJob('v.json', '', 1, { models: [], loras: [], samplers: [], captions: [], video: { seconds: 5 } }, { models: {}, loras: {}, video: { seconds: 5 } }, {});
 assert.deepEqual(video.video, { seconds: 5 });
});

test('legacy NAS metadata does not erase richer local rerun settings', () => {
 const local = {id:'old',created:1000,workflowId:'edit.json',images:['input.png'],prompt:'full local prompt',seed:9,controls:{models:{'1':'x'}}};
 const remote = nasJob({id:'old',workflow:'Old',created:1,prompt:'short',params:null,status:'success'});
 const [merged] = mergeHistory([local],[remote]);
 assert.equal(merged.workflowId,'edit.json');
 assert.equal(merged.prompt,'full local prompt');
 assert.deepEqual(merged.images,['input.png']);
});

test('photo details use recorded settings and approved prompt without guessing defaults', () => {
 const { photoDetails } = require('../app/static/mobile-tools.js');
 const rows = Object.fromEntries(photoDetails({id:'job',workflow:'Portrait',created:1000,seed:42,prompt:'old',
  review:{positive:'approved portrait',negative:'blur'},details:{models:[{node:'3',value:'model.safetensors'}],samplers:[{node:'5',values:{steps:25,cfg:7}}]}},
  {filename:'result.png'}, '1024 × 1536'));
 assert.equal(rows.Prompt, 'approved portrait');
 assert.equal(rows['Negative prompt'], 'blur');
 assert.match(rows.Models,/model.safetensors/);
 assert.match(rows.Sampling,/25/);
 assert.equal(rows.Resolution, '1024 × 1536');
 const legacy=Object.fromEntries(photoDetails({workflow:'Old'},{filename:'old.png'}));
 assert.equal(legacy.Models,'Not recorded');
 assert.equal(legacy['Auto LoRAs'], undefined);
 const auto=Object.fromEntries(photoDetails({controls:{auto_loras:'Auto LoRAs: TechWearXL (matched techwear, hood)'}},{}));
 assert.equal(auto['Auto LoRAs'],'TechWearXL (matched techwear, hood)');
});

test('synced workflows from ComfyUI replace bundled workflows when present', () => {
 const { preferredWorkflows } = require('../app/static/mobile-tools.js');
 const workflows = [
  {id:'synced/one.json',name:'one',runnable:false}, {id:'one.json',name:'one',runnable:true},
  {id:'synced/two.json',name:'two',runnable:true}, {id:'two.json',name:'two',runnable:true}];
 const selected = preferredWorkflows(workflows);
 assert.deepEqual(selected.map(w=>w.id),['synced/one.json','synced/two.json']);
 assert.deepEqual(preferredWorkflows([{id:'one.json',name:'one',runnable:true}]).map(w=>w.id),['one.json']);
});

test('model groups put the base family first, drop root duplicates and label odd folders', () => {
  const options = ['juggernaut.safetensors', 'SDXL/juggernaut.safetensors', 'Pony/jill_v1.safetensors',
    'Krea2/tessa.safetensors', 'fv.safetensors'];
  const families = { 'juggernaut.safetensors': 'SDXL', 'SDXL/juggernaut.safetensors': 'SDXL', 'Pony/jill_v1.safetensors': 'SDXL',
    'Krea2/tessa.safetensors': 'Krea 2' };
  const groups = modelGroups(options, families, 'SDXL', '');
  assert.deepEqual(groups.map(g => g.label), ['✓ SDXL', 'Krea 2', 'Unknown family']);
  assert.deepEqual(groups[0].items, [{ value: 'Pony/jill_v1.safetensors', text: 'jill v1 · Pony' },
    { value: 'SDXL/juggernaut.safetensors', text: 'juggernaut' }]);
  // A loose copy of unknown family is dropped when a folder copy's family is known.
  const fv = modelGroups(['fv.safetensors', 'SDXL/fv.safetensors'], { 'SDXL/fv.safetensors': 'SDXL' }, 'SDXL', '');
  assert.deepEqual(fv.map(g => g.items.map(i => i.value)), [['SDXL/fv.safetensors']]);
  // The current value survives deduplication even when it is the root copy.
  assert.equal(modelGroups(options, families, 'SDXL', 'juggernaut.safetensors')[0].items[1].value, 'juggernaut.safetensors');
  // LoRA pickers list only the checkpoint's family and unknown files, plus the current pick even if it doesn't fit.
  assert.deepEqual(modelGroups(options, families, 'SDXL', '', true).map(g => g.label), ['✓ SDXL', 'Unknown family']);
  assert.deepEqual(modelGroups(options, families, 'SDXL', 'Krea2/tessa.safetensors', true).map(g => g.label), ['✓ SDXL', 'Krea 2', 'Unknown family']);
  // Without a known base family nothing is hidden.
  assert.equal(modelGroups(options, families, '', '', true).length, 3);
});

test('choicesFromJob restores form choices from recorded job controls', () => {
  const { choicesFromJob } = require('../app/static/mobile-tools.js');
  const restored = choicesFromJob({
    controls: {
      models: { '1': 'SDXL/a.safetensors' },
      loras: { '2': { name: 'SDXL/l1.safetensors', strength: 0 }, '3': { name: 'SDXL/l2.safetensors', strength: 0.8 } },
      extra_loras: [{ name: 'SDXL/extra.safetensors', strength: 0.6 }],
      sampling: { '7': { steps: 24 } },
      size: { width: 832, height: 1216 },
      fit: { width: 1080, height: 2400, upscaler: '4x-UltraSharp.pth' },
      skip_detailers: true,
      caption_suffix: '4ng3l face, red dress'
    }
  });
  assert.deepEqual(restored.models, { '1': 'SDXL/a.safetensors' });
  assert.deepEqual(restored.loras['2'], { name: 'SDXL/l1.safetensors', strength: 1, on: false });
  assert.deepEqual(restored.loras['3'], { name: 'SDXL/l2.safetensors', strength: 0.8, on: true });
  assert.deepEqual(restored.extra, [{ name: 'SDXL/extra.safetensors', strength: 0.6 }]);
  assert.deepEqual(restored.adviserSize, { width: 832, height: 1216 });
  assert.equal(restored.upscaler, '4x-UltraSharp.pth');
  assert.equal(restored.skipDetailers, true);
  assert.deepEqual(restored.triggers, ['4ng3l face', 'red dress']);
});

test('vision fixes extend the prompt, caption or review and the base sampler', () => {
  const { withVisionFixes } = require('../app/static/mobile-tools.js');
  const details = { negative_prompt: 'lowres', samplers: [{ node: '15', role: 'base', values: { steps: 20, cfg: 8 } }, { node: '17', role: 'refine', values: { steps: 15, cfg: 5 } }] };
  const caption = { id: 'a', workflowId: 'sdxl.json', prompt: '', seed: 5, details, controls: { caption_suffix: 'trigger', loras: { '8@0': { name: 'x', strength: 1 } } } };
  const fixed = withVisionFixes(caption, { prompt: 'detailed hands,', negative: 'extra fingers', steps: 30, cfg: 6 });
  assert.equal(fixed.id, undefined); assert.equal(fixed.seed, 5);
  assert.equal(fixed.controls.caption_suffix, 'trigger, detailed hands');
  assert.equal(fixed.negative_prompt, 'lowres, extra fingers');
  assert.deepEqual(fixed.controls.sampling, { 15: { steps: 30, cfg: 6 } });
  assert.deepEqual(fixed.controls.loras, caption.controls.loras);
  assert.equal(caption.controls.sampling, undefined, 'the original job is untouched');
  const typed = withVisionFixes({ prompt: 'a fox', controls: { negative_prompt: 'blurry' } }, { prompt: 'snow', negative: 'text' });
  assert.equal(typed.prompt, 'a fox, snow'); assert.equal(typed.negative_prompt, 'blurry, text');
  const reviewed = withVisionFixes({ prompt: '', review: { positive: 'cat', negative: '' }, controls: {} }, { prompt: 'whiskers', negative: 'blur' });
  assert.deepEqual(reviewed.review, { positive: 'cat, whiskers', negative: 'blur' });
  assert.equal(withVisionFixes({ prompt: '', controls: {} }, { negative: 'blur' }).negative_prompt, null, 'no negative prompt to extend');
});

test('quality chips scale steps from the workflow defaults and match back', () => {
 const { qualitySampling, qualityLevel } = require('../app/static/mobile-tools.js');
 const samplers = [{ node: '11', role: 'base', values: { steps: 30, cfg: 5, sampler_name: 'euler' } },
                   { node: '28', role: 'refine', values: { steps: 8, cfg: 4.5, denoise: 0.35 } }];
 const fast = qualitySampling(samplers, 'fast', ['SDXL/RealVis.safetensors']);
 assert.deepEqual(fast.sampling['11'], { steps: 18, cfg: 5, sampler_name: 'euler' });
 assert.equal(fast.sampling['28'].steps, 6);  // never below the refine floor
 assert.equal(fast.skipDetailers, true);
 assert.equal(qualitySampling(samplers, 'best', []).sampling['11'].steps, 42);
 assert.equal(qualitySampling(samplers, 'balanced', []).sampling['28'].steps, 8);
 assert.equal(qualityLevel(samplers, fast.sampling, true, []), 'fast');
 assert.equal(qualityLevel(samplers, fast.sampling, false, []), '');
 assert.equal(qualityLevel(samplers, { '11': { ...samplers[0].values }, '28': { ...samplers[1].values } }, false, []), 'balanced');
 // Speed models keep their step count; only the detailer choice changes.
 const turbo = qualitySampling(samplers, 'best', ['SDXL/dreamshaperXL_lightning.safetensors']);
 assert.equal(turbo.sampling['11'].steps, 30);
 assert.equal(qualitySampling(samplers, 'nope', []), null);
});

test('matchesControlQuery matches multi-word setting queries case-insensitively', () => {
 const { matchesControlQuery } = require('../app/static/mobile-tools.js');
 const haystack = 'Caption & LLM Caption / LLM model qwen3-vl Content (SFW / NSFW) Vulgar slang (NSFW)';
 assert.equal(matchesControlQuery(haystack, ''), true);
 assert.equal(matchesControlQuery(haystack, '   '), true);
 assert.equal(matchesControlQuery(haystack, 'llm'), true);
 assert.equal(matchesControlQuery(haystack, 'nsfw'), true);
 assert.equal(matchesControlQuery(haystack, 'llm model'), true);
 assert.equal(matchesControlQuery(haystack, 'caption sfw'), true);
 assert.equal(matchesControlQuery(haystack, 'denoise'), false);
});

test('an added LoRA goes to the loader whose noise level it names', () => {
  const targets = [{ node: '1', value: 'wan2.2_i2v_high_noise_14B.safetensors' }, { node: '2', value: 'Remix_low_lighting.safetensors' }];
  const pick = (name, current) => loraTarget(name, targets, current);
  assert.equal(pick('move_LOW_fp16.safetensors'), '2');
  assert.equal(pick('move_high_noise.safetensors', '2'), '1');
  assert.equal(pick('slow_flow.safetensors', '2'), '2');
  assert.equal(pick('style.safetensors'), '1');
  assert.equal(loraTarget("x", []), undefined);
});
