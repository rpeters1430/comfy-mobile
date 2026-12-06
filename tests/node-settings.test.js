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
