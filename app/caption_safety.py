"""Caption safety: safe defaults for auto-caption nodes, and a clean-up pass on the caption text inside ComfyUI.

Synced PC workflows are the source of truth and are never edited, but many shipped with the caption node asking for
explicit output and vulgar slang, so an ordinary photo came back as an explicit, profane prompt. Two layers fix that:

* `safe_defaults` runs on the converted graph before the phone sees its settings: explicit content becomes "SFW only",
  vulgar slang is switched off, and NSFW-only caption styles fall back to their plain twin. A workflow whose name says
  it is NSFW keeps its own settings, and anything picked on the phone still wins (it is applied afterwards).
* `guard` adds ComfyUI RegexReplace nodes after each caption's prompt output, so everything that uses the caption
  (the prompt encoder, caption review, trigger words) gets cleaned text: a looping model's repeated phrases collapse,
  "no watermark"-style items are dropped (diffusion models read them as "watermark"), and slang / explicit terms are
  removed when those settings are off. In SFW mode it also stops feeding Booru tagger tags into the caption, because
  the tagger's anime/NSFW tags steer the caption model towards describing exactly that.

`clean` runs the same steps in Python (tests, and anything that needs the text outside ComfyUI).
"""
import re

try:
    from app.workflow_controls import is_caption_node, _options
except ImportError:
    from workflow_controls import is_caption_node, _options

EXPLICIT_MODES = ('Uncensored / Explicit (Abliterated)',)
SAFE_MODE = 'SFW only'
# Workflows meant for adult output keep their PC settings; matched against the workflow's file name.
NSFW_NAME = re.compile(r'nsfw|snofs|explicit|uncensored|hentai|lewd|porn|xxx|r18', re.I)
# Caption styles that only exist to ask for explicit text, and the plain style used instead (when the node has it).
SAFE_STYLE = {
    'NSFW Explicit Diffusion Prompt': 'Stable Diffusion Prompt',
    'Wan 2.2 / LTX-2.5 NSFW Video Motion': 'Animation / Video Prompt',
    'Rule34 tag list': 'Danbooru tag list',
}
STYLE_FIELDS = ('caption_type', 'prompt_style', 'preset')
TAG_INPUTS = ('wd14_tags', 'booru_tags')  # tagger output that guides / enriches the caption

# ---- clean-up steps: (pattern, replacement), applied in order with Python's re.sub (as RegexReplace does) ----
_ITEM_END = r'(?=[,;.]|$)'
# A model stuck in a loop repeats a run of comma items ("no text, no logo, no text, no logo, …") or whole sentences.
LOOP = [
    (r'((?:[^,]{1,160},\s*){1,12}?)\1+', r'\1'),
    (r'((?:[^.!?]{8,300}[.!?]\s*){1,4}?)\1+', r'\1'),
]
# "no watermark", "without text": a diffusion model sees the noun, not the "no", so these add what they forbid.
NEGATED = [(r'(?i)(^|[,;])\s*(?:no|without|not any)\s+[^,;.]*' + _ITEM_END, r'\1')]
SLANG = [(r'(?i)\b(?:fuck\w*|f\*+k\w*|shit\w*|sluts?|slutty|whores?|whorish|bitch\w*|cunts?|horny|skank\w*|'
          r'tits|titties|boobs|bimbo\w*|cum\w*slut\w*)\b\s*', '')]
EXPLICIT = [(r'(?i)(^|[,;.])[^,;.]*\b(?:nsfw|explicit|vulgar|nude|nudity|naked|topless|bottomless|nipples?|areolae?|'
             r'genitals?|penis|vagina|pussy|cum|semen|sex|sexual\w*|sexy|porn\w*|erotic\w*|lewd|seductive|horny|'
             r'cleavage|breasts?|underboob|sideboob|no bra|braless|lingerie|clothes pull|shirt pull|undress\w*|'
             r'orgasm\w*|masturbat\w*|fellatio|aroused|arousal)\b[^,;.]*' + _ITEM_END, r'\1')]
TIDY = [
    (r'\s*([,;])(?:\s*[,;])+', r'\1'),     # empty items left behind
    (r',\s*\.', '.'),
    (r'^[\s,;]+|[\s,;]+$', ''),            # leading / trailing separators
    (r'[ \t]{2,}', ' '),
]


def steps(slang_off: bool, sfw: bool) -> list[tuple[str, str]]:
    return LOOP + NEGATED + (SLANG if slang_off else []) + (EXPLICIT if sfw else []) + TIDY


def clean(text: str, slang_off: bool = True, sfw: bool = True) -> str:
    for pattern, replacement in steps(slang_off, sfw):
        text = re.sub(pattern, replacement, text)
    return text


def _link(value):
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int)


def nsfw_workflow(name: str | None) -> bool:
    return bool(name and NSFW_NAME.search(name.rsplit('/', 1)[-1]))


def safe_defaults(graph: dict, info: dict, name: str | None = None) -> dict:
    """Switch caption nodes to safe settings in place. Returns {node: [human-readable change, …]} for the phone."""
    if nsfw_workflow(name):
        return {}
    changes = {}
    for key, node in graph.items():
        if not is_caption_node(node['class_type'], info):
            continue
        inputs, done = node['inputs'], []
        mode = inputs.get('content_mode')
        if mode in EXPLICIT_MODES and SAFE_MODE in _options(info, node['class_type'], 'content_mode'):
            inputs['content_mode'] = SAFE_MODE
            done.append('content set to SFW only')
        if inputs.get('vulgar_slang') is True:
            inputs['vulgar_slang'] = False
            done.append('vulgar slang off')
        for field in STYLE_FIELDS:
            safe = SAFE_STYLE.get(inputs.get(field))
            if safe and safe in _options(info, node['class_type'], field):
                inputs[field] = safe
                done.append(f'caption style set to {safe}')
        if done:
            changes[key] = done
    return changes


def _consumers(graph, target):
    return [(key, field) for key, node in graph.items() for field, value in node['inputs'].items() if value == target]


def chain_end(graph: dict, caption_node: str) -> str | None:
    """The last clean-up node added after a caption node by `guard`, if any."""
    end, key = None, f'mobile_caption_clean_{caption_node}_0'
    while key in graph:
        end = key
        index = int(key.rsplit('_', 1)[1]) + 1
        key = f'mobile_caption_clean_{caption_node}_{index}'
    return end


def guard(graph: dict, info: dict) -> list[str]:
    """Clean every caption's prompt text inside ComfyUI. Returns the caption nodes that were guarded."""
    if 'RegexReplace' not in info:
        return []  # older ComfyUI: captions still run, just uncleaned
    guarded = []
    for key in [k for k, n in list(graph.items()) if is_caption_node(n['class_type'], info)]:
        node = graph[key]
        if not _consumers(graph, [key, 0]) or chain_end(graph, key):
            continue
        inputs = node['inputs']
        sfw = inputs.get('content_mode') == SAFE_MODE
        if sfw:
            for field in TAG_INPUTS:
                if _link(inputs.get(field)):
                    del inputs[field]
        consumers = _consumers(graph, [key, 0])
        source = [key, 0]
        for index, (pattern, replacement) in enumerate(steps(inputs.get('vulgar_slang') is not True, sfw)):
            node_id = f'mobile_caption_clean_{key}_{index}'
            graph[node_id] = {'class_type': 'RegexReplace', '_meta': {'title': 'Caption clean-up (phone)'},
                              'inputs': {'string': source, 'regex_pattern': pattern, 'replace': replacement,
                                         'case_insensitive': False, 'multiline': False, 'dotall': False, 'count': 0}}
            source = [node_id, 0]
        for consumer, field in consumers:
            graph[consumer]['inputs'][field] = source
        guarded.append(key)
    return guarded
