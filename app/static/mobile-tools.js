/* Shared data helpers, also exercised by Node tests. */
(function (root) {
  function nasJob(record) {
    const p = record.params || {};
    const { workflow_id, prompt, images, seed, stage, review, ...settings } = p;
    return { id: record.id, workflow: record.workflow, created: record.created * 1000,
      prompt: prompt ?? record.prompt ?? '', workflowId: workflow_id, images: images || [], seed,
      stage: stage || 'render', review, controls: settings, details: record.details || null,
      favorite: Boolean(record.favorite), finished: !['pending', 'unknown'].includes(record.status), done: record.status === 'success' };
  }
  function mergeHistory(local, remote) {
    const jobs = new Map(local.map(job => [job.id, job]));
    for (const job of remote) {
      const localJob = jobs.get(job.id);
      const merged = { ...localJob, ...job };
      if (localJob?.workflowId && !job.workflowId) {
        for (const key of ['workflowId', 'images', 'prompt', 'seed', 'stage', 'review', 'controls']) merged[key] = localJob[key];
      }
      jobs.set(job.id, merged);
    }
    return [...jobs.values()].sort((a, b) => b.created - a.created || a.id.localeCompare(b.id));
  }
  // The job to rerun with an AI image review's fixes: added prompt and negative words, and base-sampler steps/CFG.
  // A workflow that writes its own prompt gets the words joined onto its caption inside ComfyUI (caption_suffix).
  function withVisionFixes(job, fixes) {
    const join = (a, b) => [a, b].map(t => (t || '').trim().replace(/^[,\s]+|[,\s]+$/g, '')).filter(Boolean).join(', ');
    const { negative_prompt: savedNegative, ...controls } = structuredClone(job.controls || {});
    const next = { ...job, id: undefined, controls, review: job.review ? { ...job.review } : job.review ?? null,
      negative_prompt: job.negative_prompt ?? savedNegative ?? null };
    if (fixes.prompt) {
      if (next.review) next.review.positive = join(next.review.positive, fixes.prompt);
      else if ((job.prompt || '').trim()) next.prompt = join(job.prompt, fixes.prompt);
      else controls.caption_suffix = join(controls.caption_suffix, fixes.prompt);
    }
    // Only a negative prompt the workflow exposes can grow; otherwise the server would ignore it.
    const negative = next.negative_prompt ?? job.details?.negative_prompt;
    if (fixes.negative && next.review) next.review.negative = join(next.review.negative, fixes.negative);
    else if (fixes.negative && negative != null) next.negative_prompt = join(negative, fixes.negative);
    const base = visionBaseSampler(job);
    if (base && (fixes.steps != null || fixes.cfg != null)) {
      const values = { ...(controls.sampling?.[base.node] || {}) };
      if (fixes.steps != null) values.steps = fixes.steps;
      if (fixes.cfg != null) values.cfg = fixes.cfg;
      controls.sampling = { ...(controls.sampling || {}), [base.node]: values };
    }
    return next;
  }
  // The full-denoise sampler the review's steps/CFG apply to, with its effective values for this job.
  function visionBaseSampler(job) {
    const base = (job.details?.samplers || []).find(s => s.role === 'base' && 'steps' in (s.values || {}) && 'cfg' in s.values);
    return base && { node: base.node, values: { ...base.values, ...(job.controls?.sampling?.[base.node] || {}) } };
  }
  function captionText(outputs) {
    const text = node => outputs.filter(o => o.kind === 'text' && o.node === node).map(o => o.text).join('\n');
    return { positive: text('mobile_review_positive'), negative: text('mobile_review_negative') };
  }
  function presetJob(workflowId, prompt, seed, controls, choices, payload) {
    const job = { ...payload, workflow_id: workflowId, prompt, seed };
    if (!controls || !choices) return job;
    job.models = Object.fromEntries(controls.models.map(m => [m.node, choices.models[m.node]]));
    job.loras = Object.fromEntries(controls.loras.map(l => {
      const x = choices.loras[l.node];
      return [l.node, { name: x.name, strength: x.on ? x.strength : 0 }];
    }));
    job.sampling = structuredClone(choices.sampling || {});
    job.caption = structuredClone(choices.caption || {});
    // Every exposed video value, so validation checks what loading the preset restores.
    if (controls.video && choices.video && Object.keys(choices.video).length) job.video = { ...choices.video };
    return job;
  }
  function preferredWorkflows(workflows) {
    const synced = workflows.filter(w => w.id.startsWith('synced/'));
    return synced.length ? synced : workflows;
  }
  function photoDetails(job, item, resolution) {
    const details = job.details || {}, settings = job.controls || {};
    const models = details.models?.map(m => `${m.value} (node ${m.node})`).join('\n')
      || Object.values(settings.models || {}).join('\n');
    const loras = details.loras?.map(l => `${l.value} · ${l.strength}`).join('\n')
      || [...Object.values(settings.loras || {}), ...(settings.extra_loras || [])].map(l => `${l.name} · ${l.strength}`).join('\n');
    const sampling = details.samplers?.map(s => `Node ${s.node}: ${JSON.stringify(s.values)}`).join('\n')
      || Object.entries(settings.sampling || {}).map(([key, value]) => `Node ${key}: ${JSON.stringify(value)}`).join('\n');
    return [['Workflow', job.workflow || job.workflowId || 'Not recorded'],
      ['Created', job.created ? new Date(job.created).toLocaleString() : 'Not recorded'],
      ['Seed', job.seed == null ? 'Not recorded' : String(job.seed)],
      ['File', item?.filename || 'Loading…'], ['Resolution', resolution || 'Loading…'],
      ['Prompt', job.review?.positive || job.prompt || 'No typed prompt recorded'],
      ['Negative prompt', job.review?.negative ?? 'Not recorded'],
      ['Models', models || 'Not recorded'], ['LoRAs', loras || 'Not recorded'],
      ...(settings.auto_loras ? [['Auto LoRAs', settings.auto_loras.replace(/^Auto LoRAs: /, '')]] : []),
      ['Sampling', sampling || 'Not recorded'],
      ...(Object.keys(settings.settings || {}).length ? [['Workflow settings changed', Object.entries(settings.settings)
        .map(([node, values]) => `Node ${node}: ` + Object.entries(values).map(([f, v]) => `${fieldLabel(f)} ${v}`).join(', ')).join('\n')]] : []),
      ['Output fit', settings.fit?.aspect ? `Center-cropped to ${settings.fit.aspect.join(':')}` : settings.fit ? `${settings.fit.width} × ${settings.fit.height}` : 'Workflow default'],
      ...(details.adviser ? [['Settings review', details.adviser.review_id], ['Approved changes', details.adviser.changes.map(p => p.label + ': ' + p.evidence.map(e => e.quote).join('; ')).join('\n')]] : []),
      ['Job ID', job.id || 'Not recorded']];
  }
  // Model/LoRA picker groups: by model family (server-supplied), the base model's family first, and the same
  // file kept in two folders listed once, preferring the copy inside a folder. `only` (LoRA pickers) leaves out
  // files known to be for another family than `base`, except the current pick; unknown families stay.
  function modelGroups(options, families, base, keep, only = false) {
    const parts = o => String(o).split(/[\\/]/);
    const stem = o => parts(o).pop().replace(/\.(safetensors|ckpt|pt|gguf)$/i, '');
    const fam = o => families[o] || '';
    // Same filename anywhere is the same file; keep the current pick, else the copy whose family is known, else the deeper path.
    const better = (o, prev) => o === keep || (prev !== keep && (!!fam(o) - !!fam(prev) || parts(o).length - parts(prev).length) > 0);
    const seen = new Map();
    for (const o of options) {
      const key = stem(o).toLowerCase();
      if (!seen.has(key) || better(o, seen.get(key))) seen.set(key, o);
    }
    const groups = new Map();
    for (const o of options) {
      if (seen.get(stem(o).toLowerCase()) !== o) continue;
      if (only && base && fam(o) && fam(o) !== base && o !== keep) continue;
      const folder = parts(o).length > 1 ? parts(o)[0] : '';
      const text = stem(o).replace(/_/g, ' ') + (folder && folder.toLowerCase() !== fam(o).toLowerCase() ? ` · ${folder}` : '');
      if (!groups.has(fam(o))) groups.set(fam(o), []);
      groups.get(fam(o)).push({ value: o, text });
    }
    const rank = f => f === base ? 0 : f ? 1 : 2;
    return [...groups.keys()].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b)).map(f => ({
      label: f === base && f ? `✓ ${f}` : f || 'Unknown family',
      items: groups.get(f).sort((a, b) => a.text.localeCompare(b.text, undefined, { sensitivity: 'base' }))
    }));
  }
  function choicesFromJob(job) {
    const c = job?.controls || {};
    const loras = Object.fromEntries(Object.entries(c.loras || {}).map(([node, l]) => [
      node, { name: l.name, strength: l.strength || 1, on: l.on !== undefined ? l.on : l.strength !== 0 }
    ]));
    return {
      models: { ...(c.models || {}) },
      loras,
      extra: [...(c.extra || c.extra_loras || [])],
      sampling: structuredClone(c.sampling || {}),
      caption: structuredClone(c.caption || {}),
      settings: structuredClone(c.settings || {}),
      characters: Boolean(c.characters),  // Run again keeps what the job did
      ...(c.size ? { adviserSize: { ...c.size } } : {}),
      upscaler: c.fit?.upscaler || '',
      skipDetailers: Boolean(c.skipDetailers ?? c.skip_detailers),
      ...(c.video ? { video: { ...c.video } } : {}),
      triggers: c.caption_suffix ? c.caption_suffix.split(',').map(t => t.trim()).filter(Boolean) : []
    };
  }
  // Wildcards, expanded on the phone once per run: {a|b|c} picks one option (innermost first, so they nest) and
  // __name__ picks one line of the shared snippet with that name (a one-line snippet is inserted as is). Snippets
  // may use other snippets, up to 5 deep. Braces without a | (and unknown names) are left alone.
  const SNIPPET_REF = /__([A-Za-z0-9][A-Za-z0-9_-]{0,39})__/g;
  const CHOICE = /\{([^{}]*\|[^{}]*)\}/;
  function hasWildcards(text) { return CHOICE.test(text || '') || new RegExp(SNIPPET_REF.source).test(text || ''); }
  function expandPrompt(text, snippets = [], rand = Math.random) {
    const byName = new Map(snippets.map(s => [s.name.toLowerCase(), s.text]));
    const pick = list => list[Math.min(list.length - 1, Math.floor(rand() * list.length))];
    let out = String(text || '');
    for (let depth = 0; depth < 5 && new RegExp(SNIPPET_REF.source).test(out); depth++) {
      out = out.replace(SNIPPET_REF, (whole, name) => {
        const body = byName.get(name.toLowerCase());
        if (body == null) return whole;
        const lines = body.split('\n').map(l => l.trim()).filter(Boolean);
        return lines.length > 1 ? pick(lines) : lines[0] || '';
      });
    }
    for (let guard = 0; guard < 200 && CHOICE.test(out); guard++) {
      out = out.replace(CHOICE, (_, inner) => pick(inner.split('|')).trim());
    }
    return out;
  }
  // Server-sent events from fetch(): complete `data:` messages in buffer and the incomplete rest.
  function sseEvents(buffer) {
    const parts = buffer.replace(/\r\n/g, '\n').split('\n\n');
    const rest = parts.pop();
    const events = [];
    for (const part of parts) {
      const data = part.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trimStart()).join('\n');
      if (!data) continue;
      try { events.push(JSON.parse(data)); } catch (e) {}
    }
    return { events, rest };
  }
  // The gallery filters, for jobs kept only on this device (NAS jobs are filtered by the server).
  function galleryMatches(job, filters = {}) {
    if (filters.favorite && !job.favorite) return false;
    if (filters.workflow && job.workflow !== filters.workflow) return false;
    const words = String(filters.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return true;
    const text = [job.workflow, job.prompt, job.review?.positive, job.seed].filter(x => x != null).join(' ').toLowerCase();
    return words.every(w => text.includes(w));
  }
  // A readable name for a node setting: "include_lighting" -> "Lighting", "exclude_text" -> "No text".
  function fieldLabel(name) {
    const words = String(name).replace(/^include_/, '').replace(/^exclude_/, 'no_').replace(/[_.]+/g, ' ').trim();
    return words.charAt(0).toUpperCase() + words.slice(1);
  }
  // A single-field primitive boolean (PrimitiveBoolean / Logic Boolean Primitive) is a standalone Yes/No switch.
  function isStandaloneSwitch(group, field) {
    return field?.type === 'bool' && group?.fields?.length === 1 && /^(value|boolean)$/i.test(String(field?.name || ''));
  }
  // Prefer the node title over a generic "Value"/"Boolean" label on single-field primitives.
  function settingLabel(group, field) {
    if (group?.fields?.length === 1 && /^(value|boolean)$/i.test(String(field?.name || '')) && group.title) {
      return group.title;
    }
    return fieldLabel(field?.name ?? '');
  }
  // A saved node setting is only restored while it still fits the workflow's current schema.
  function settingFits(field, value) {
    if (field.type === 'int' || field.type === 'float') {
      return typeof value === 'number' && Number.isFinite(value) && (field.type === 'float' || Number.isInteger(value))
        && !(field.min != null && value < field.min) && !(field.max != null && value > field.max);
    }
    if (field.type === 'bool') return typeof value === 'boolean';
    if (field.type === 'combo') return field.options.includes(value);
    if (field.format === 'model') return typeof value === 'string' && /^(?!.*(\.\.|\/\/))\w[\w.:/@+() -]{0,199}$/.test(value);
    return typeof value === 'string' && value.length <= 10000 && !value.includes('{{prompt}}');
  }
  function restoreSettings(groups, saved) {
    const out = {};
    for (const group of groups || []) {
      out[group.node] = {};
      for (const field of group.fields) {
        const value = saved?.[group.node]?.[field.name];
        out[group.node][field.name] = value !== undefined && settingFits(field, value) ? value : field.value;
      }
    }
    return out;
  }
  function settingsPayload(groups, values) {
    const out = {};
    for (const group of groups || []) {
      const changes = {};
      for (const field of group.fields) {
        const value = values?.[group.node]?.[field.name];
        if (value !== undefined && value !== field.value) changes[field.name] = value;
      }
      if (Object.keys(changes).length) out[group.node] = changes;
    }
    return out;
  }
  // Everything the phone can change in a workflow, as key -> label, so an update on the PC can say what changed.
  function controlKeys(controls) {
    const keys = {};
    const short = name => String(name).split(/[\\/]/).pop().replace(/\.(safetensors|ckpt|pt|pth|bin)$/i, '');
    for (const m of controls?.models || []) keys[`model:${m.node}`] = m.field === 'unet_name' ? 'Diffusion model picker' : 'Checkpoint picker';
    for (const l of controls?.loras || []) keys[`lora:${l.node}`] = l.value === 'None' ? 'LoRA loader' : `LoRA ${short(l.value)}`;
    for (const smp of controls?.samplers || []) for (const f of Object.keys(smp.values)) keys[`sampler:${smp.node}:${f}`] = `Sampler ${fieldLabel(f).toLowerCase()}`;
    for (const cap of controls?.captions || []) for (const f of Object.keys(cap.values)) keys[`caption:${cap.node}:${f}`] = `Caption: ${fieldLabel(f)}`;
    for (const g of controls?.settings || []) for (const f of g.fields) {
      const label = settingLabel(g, f);
      keys[`setting:${g.node}:${f.name}`] = label === g.title ? g.title : `${g.title}: ${label}`;
    }
    for (const d of controls?.detailers || []) keys[`detailer:${d}`] = 'Skip face detailer';
    if (controls?.size) keys.size = 'Image size';
    if (controls?.video) keys.video = 'Video length and size';
    if (controls?.negative_prompt) keys.negative = 'Negative prompt';
    if (controls?.can_add_lora || controls?.lora_targets?.length) keys.extra_loras = 'Extra LoRAs';
    return keys;
  }
  // What appeared and disappeared since the phone last opened this workflow; null the first time.
  function controlChanges(previous, current) {
    if (!previous || typeof previous !== 'object') return null;
    const added = Object.keys(current).filter(k => !(k in previous));
    const removed = Object.keys(previous).filter(k => !(k in current));
    if (!added.length && !removed.length) return null;
    return { added, removed, addedLabels: added.map(k => current[k]), removedLabels: removed.map(k => previous[k]) };
  }
  // Fast / Balanced / Best quality presets on top of the workflow's own sampler defaults (roadmap #4). Balanced is the
  // workflow as saved; Fast cuts steps to ~60% and skips detailers, Best raises them to ~140%. Speed models (turbo,
  // lightning, LCM, DMD, "8step"...) are tuned for a fixed step count, so only the detailer choice changes for them.
  const SPEED_MODEL = /turbo|lightning|lightx2v|hyper|lcm|dmd|schnell|distill|flash|\d+[-_ ]?steps?/i;
  const QUALITY = { fast: 0.6, balanced: 1, best: 1.4 };
  function qualitySampling(samplers, level, modelNames = []) {
    const factor = QUALITY[level];
    if (!factor) return null;
    const speed = modelNames.some(name => SPEED_MODEL.test(String(name || '').split(/[\\/]/).pop()));
    const sampling = {};
    for (const smp of samplers || []) {
      const values = { ...smp.values };
      if (!speed && Number.isInteger(values.steps)) {
        const floor = smp.role === 'base' ? 15 : 6;  // settings_check warns below 15 on a full pass
        values.steps = factor === 1 ? smp.values.steps : Math.min(60, Math.max(Math.min(floor, smp.values.steps), Math.round(smp.values.steps * factor)));
      }
      sampling[smp.node] = values;
    }
    return { sampling, skipDetailers: level === 'fast' };
  }
  // Which quality chip the current sampler values and detailer choice match, if any.
  function qualityLevel(samplers, sampling, skipDetailers, modelNames = []) {
    return Object.keys(QUALITY).find(level => {
      const preset = qualitySampling(samplers, level, modelNames);
      return preset.skipDetailers === !!skipDetailers && (samplers || []).every(smp =>
        Object.entries(preset.sampling[smp.node]).every(([field, value]) => sampling?.[smp.node]?.[field] === value));
    }) || '';
  }
  // Splits the settings groups by what the server says each field is for: model pickers and sampler values go to their
  // own sections, and only what is left stays in "Other". Pinned nodes stay whole, except their model pickers.
  function splitSettings(groups) {
    const out = { image: [], llm: [], lora: [], sampling: [], rest: [] };
    for (const group of groups || []) {
      const take = roles => group.fields.filter(f => roles.includes(f.role));
      for (const field of take(['image_model'])) out.image.push({ group, field });
      for (const field of take(['llm_model'])) out.llm.push({ group, field });
      const moved = ['image_model', 'llm_model'];
      if (!group.pinned) {
        for (const role of ['lora', 'sampling']) {
          const fields = take([role]);
          if (fields.length) out[role].push({ ...group, part: role, fields });
          moved.push(role);
        }
      }
      const fields = group.fields.filter(f => !moved.includes(f.role));
      // Labels depend on how many fields the node has, so a node left whole keeps its own object.
      if (fields.length) out.rest.push(fields.length === group.fields.length ? group : { ...group, fields });
    }
    return out;
  }
  // Which model loader an added LoRA is for. Wan has a high and a low noise model, and its LoRAs come in matching pairs.
  function loraTarget(name, targets, current) {
    const noise = text => {
      const words = String(text || '').toLowerCase().split(/[^a-z]+/).filter(w => /^(high|low)(noise|lighting)?$/.test(w)).map(w => w.startsWith('high') ? 'high' : 'low');
      return new Set(words).size === 1 ? words[0] : '';
    };
    const wanted = noise(name);
    const match = wanted && targets.filter(t => (noise(t.value) || noise(t.title)) === wanted);
    if (match?.length === 1) return match[0].node;
    return targets.some(t => t.node === current) ? current : targets[0]?.node;
  }
  function matchesControlQuery(text, query) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return true;
    const hay = String(text || '').toLowerCase();
    return q.split(/\s+/).every(term => hay.includes(term));
  }
  const api = { nasJob, mergeHistory, captionText, withVisionFixes, visionBaseSampler, presetJob, preferredWorkflows, photoDetails, modelGroups, choicesFromJob,
    hasWildcards, expandPrompt, sseEvents, galleryMatches, fieldLabel, isStandaloneSwitch, settingLabel, settingFits, restoreSettings, settingsPayload,
    controlKeys, controlChanges, qualitySampling, qualityLevel, matchesControlQuery, splitSettings, loraTarget };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MobileTools = api;
})(globalThis);
