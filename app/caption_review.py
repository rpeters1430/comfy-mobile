"""Split supported VLM caption workflows into preview and approved rendering graphs."""
import copy
try:
    from app.workflow_controls import caption_nodes
    from app.caption_safety import chain_end
except ImportError:
    from workflow_controls import caption_nodes
    from caption_safety import chain_end


class CaptionError(ValueError):
    pass


def link(value):
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int)


def capability(graph, info):
    nodes = caption_nodes(graph, info)
    if len(nodes) != 1:
        return {'supported': False, 'reason': 'Review needs exactly one caption node that runs'}
    key = nodes[0]
    outputs = info.get(graph[key]['class_type'], {}).get('output', [])
    if not outputs or outputs[0] != 'STRING':
        return {'supported': False, 'reason': 'Caption text output schema is unavailable.'}
    slots = [0] + ([1] if len(outputs) > 1 and outputs[1] == 'STRING' else [])
    consumers = [value[1] for node in graph.values() for value in node['inputs'].values() if link(value) and value[0] == key]
    if 0 not in consumers or any(slot not in slots for slot in consumers):
        return {'supported': False, 'reason': 'Caption dimensions or non-text outputs are used; review cannot safely bypass this node.'}
    preview = info.get('PreviewAny', {})
    if not preview.get('output_node') or 'source' not in preview.get('input', {}).get('required', {}):
        return {'supported': False, 'reason': 'Caption review needs the PreviewAny output node on ComfyUI.'}
    return {'supported': True, 'node': key, 'slots': slots}


def ancestors(graph, roots):
    keep, pending = set(), list(roots)
    while pending:
        key = pending.pop()
        if key in keep:
            continue
        if key not in graph:
            raise CaptionError('Caption graph contains a missing dependency')
        keep.add(key)
        pending.extend(v[0] for v in graph[key]['inputs'].values() if link(v))
    return {key: copy.deepcopy(node) for key, node in graph.items() if key in keep}


def caption_graph(graph, info):
    cap = capability(graph, info)
    if not cap['supported']:
        raise CaptionError(cap['reason'])
    # With caption_safety.guard applied, the cleaned text is what renders, so that is what review shows and edits.
    cleaned = chain_end(graph, cap['node'])
    result = ancestors(graph, [cleaned or cap['node']])
    # Reject unexpected upstream output/sampler branches rather than run expensive work in a preview.
    if any(node['class_type'] in ('KSampler', 'KSamplerAdvanced', 'SamplerCustom', 'SamplerCustomAdvanced')
           or (key != cap['node'] and info.get(node['class_type'], {}).get('output_node'))
           for key, node in result.items()):
        raise CaptionError('Caption depends on rendering or output nodes; preview is unsafe')
    for slot in cap['slots']:
        key = 'mobile_review_' + ('positive' if slot == 0 else 'negative')
        if key in graph: raise CaptionError('Reserved caption-review node ID is already used')
        source = [cleaned, 0] if slot == 0 and cleaned else [cap['node'], slot]
        result[key] = {'class_type': 'PreviewAny', 'inputs': {'source': source}}
    return result


TEXT_FIELDS = ('text', 'prompt', 'text_g', 'text_l')


def trigger_target(graph, info):
    """The one linked text output every sampler's positive prompt is encoded from, or None.

    Walks up from each `positive` input through conditioning nodes to the text encoders, so a caption that is
    combined with tagger or identifier output first (several caption-like nodes) still has a single target."""
    sources, seen = set(), set()
    pending = [v[0] for node in graph.values() for field, v in node['inputs'].items() if field == 'positive' and link(v)]
    while pending:
        key = pending.pop()
        if key in seen or key not in graph:
            continue
        seen.add(key)
        inputs = graph[key]['inputs']
        texts = [inputs[f] for f in TEXT_FIELDS if f in inputs]
        if texts:
            # An encoder's prompt text: `text` (CLIPTextEncode), `prompt` (Qwen Image and kin), or text_g/text_l
            # (CLIPTextEncodeSDXL) when both read the same link.
            same = all(t == texts[0] for t in texts) and link(texts[0])
            sources.add(tuple(texts[0]) if same else None)
            continue
        for v in inputs.values():
            if link(v) and v[0] in graph:
                outputs = info.get(graph[v[0]]['class_type'], {}).get('output', [])
                if v[1] < len(outputs) and outputs[v[1]] == 'CONDITIONING':
                    pending.append(v[0])
    if len(sources) != 1 or None in sources:
        return None
    return list(sources.pop())


def append_caption(graph, info, suffix):
    """Join LoRA trigger words onto the auto-caption inside ComfyUI, so they apply without a review step."""
    target = trigger_target(graph, info)
    if not target:
        raise CaptionError("This workflow's prompt text has no single source, so trigger words can't be added")
    if 'StringConcatenate' not in info:
        raise CaptionError('Adding trigger words needs the StringConcatenate node on ComfyUI')
    key = 'mobile_caption_triggers'
    if key in graph: raise CaptionError('Reserved caption node ID is already used')
    for node in graph.values():
        for field, value in node['inputs'].items():
            if link(value) and value == target:
                node['inputs'][field] = [key, 0]
    graph[key] = {'class_type': 'StringConcatenate', 'inputs': {'string_a': target, 'string_b': suffix, 'delimiter': ', '}}


def apply_review(graph, info, positive, negative):
    cap = capability(graph, info)
    if not cap['supported']:
        raise CaptionError(cap['reason'])
    result = copy.deepcopy(graph)
    for node in result.values():
        for field, value in node['inputs'].items():
            if link(value) and value[0] == cap['node']:
                node['inputs'][field] = positive if value[1] == 0 else negative
    roots = [key for key, node in result.items() if key != cap['node'] and info.get(node['class_type'], {}).get('output_node')]
    if not roots: raise CaptionError('Workflow has no render outputs')
    return ancestors(result, roots)
