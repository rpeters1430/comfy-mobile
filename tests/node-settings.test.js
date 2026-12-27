const test = require('node:test');
const assert = require('node:assert/strict');
const tools = require('../app/static/mobile-tools.js');

const groups = [{ node: '2', title: 'PAG', fields: [
  { name: 'scale', type: 'float', value: 2.5, min: 0, max: 100 },
  { name: 'enabled', type: 'bool', value: true },
  { name: 'mode', type: 'combo', value: 'a', options: ['a', 'b'] },
  { name: 'steps', type: 'int', value: 4, min: 1, max: 10 }] }];

test('labels fields from their names', () => {
  assert.equal(tools.fieldLabel('include_lighting'), 'Lighting');
  assert.equal(tools.fieldLabel('exclude_text'), 'No text');
  assert.equal(tools.fieldLabel('max_new_tokens'), 'Max new tokens');
});

test('treats single-field primitive booleans as standalone Yes/No switches and uses node title', () => {
  const sw = { node: '52', title: 'NSFW Mode', fields: [{ name: 'value', type: 'bool', value: false }] };
  const logic = { node: '53', title: 'Keep PG', fields: [{ name: 'boolean', type: 'bool', value: true }] };
  const multi = groups[0];
  assert.equal(tools.isStandaloneSwitch(sw, sw.fields[0]), true);
  assert.equal(tools.isStandaloneSwitch(logic, logic.fields[0]), true);
  assert.equal(tools.isStandaloneSwitch(multi, multi.fields[1]), false);
  assert.equal(tools.settingLabel(sw, sw.fields[0]), 'NSFW Mode');
  assert.equal(tools.settingLabel(multi, multi.fields[1]), 'Enabled');
  assert.equal(tools.controlKeys({ settings: [sw] })['setting:52:value'], 'NSFW Mode');
});

test('restores saved settings only while they still fit the schema', () => {
  const restored = tools.restoreSettings(groups, { 2: { scale: 500, enabled: false, mode: 'gone', steps: 2.5 }, 9: { x: 1 } });
  assert.deepEqual(restored, { 2: { scale: 2.5, enabled: false, mode: 'a', steps: 4 } });
});

test('sends only changed settings', () => {
  assert.deepEqual(tools.settingsPayload(groups, { 2: { scale: 2.5, enabled: false, mode: 'b', steps: 4 } }), { 2: { enabled: false, mode: 'b' } });
  assert.deepEqual(tools.settingsPayload(groups, { 2: { scale: 2.5 } }), {});
});

test('reports what changed on the PC since last time', () => {
  const before = tools.controlKeys({ models: [{ node: '1', field: 'ckpt_name' }], settings: groups });
  const after = tools.controlKeys({ models: [{ node: '1', field: 'ckpt_name' }], loras: [{ node: '9#0', value: 'SDXL/detail.safetensors' }],
    settings: [{ node: '2', title: 'PAG', fields: [groups[0].fields[0]] }] });
  assert.equal(tools.controlChanges(null, after), null);  // first visit: nothing to report
  assert.equal(tools.controlChanges(after, after), null);
  const news = tools.controlChanges(before, after);
  assert.deepEqual(news.addedLabels, ['LoRA detail']);
  assert.deepEqual(news.removedLabels, ['PAG: Enabled', 'PAG: Mode', 'PAG: Steps']);
});

test('run again keeps whether the job named characters', () => {
  assert.equal(tools.choicesFromJob({ controls: { characters: true } }).characters, true);
  assert.equal(tools.choicesFromJob({ controls: {} }).characters, false);
});

test('model pickers and sampler values leave the Other list', () => {
  const f = (name, role) => ({ name, type: 'int', value: 1, ...(role ? { role } : {}) });
  const split = tools.splitSettings([
    { node: '1', title: 'Pinned', pinned: true, fields: [f('ckpt', 'image_model'), f('steps', 'sampling')] },
    { node: '2', title: 'Server', fields: [f('model', 'llm_model')] },
    { node: '3', title: 'Pack', fields: [f('steps', 'sampling'), f('lora_1', 'lora'), f('tile')] },
    groups[0]]);
  assert.deepEqual(split.image.map(x => [x.group.node, x.field.name]), [['1', 'ckpt']]);
  assert.deepEqual(split.llm.map(x => x.group.node), ['2']);
  assert.deepEqual(split.sampling.map(g => [g.node, g.part, g.fields.length]), [['3', 'sampling', 1]]);
  assert.deepEqual(split.lora.map(g => g.node), ['3']);
  assert.deepEqual(split.rest.map(g => [g.node, g.fields.map(x => x.name)]), [['1', ['steps']], ['3', ['tile']], ['2', ['scale', 'enabled', 'mode', 'steps']]]);
  assert.equal(split.rest[2], groups[0]);
});

test('typed LLM model names stay names', () => {
  const field = { name: 'model', type: 'text', format: 'model', value: 'a' };
  for (const ok of ['qwen3-vl:8b', 'hf.co/org/m:Q8_0']) assert.equal(tools.settingFits(field, ok), true);
  for (const bad of ['', '../x', 'http://x', '/x']) assert.equal(tools.settingFits(field, bad), false);
});
