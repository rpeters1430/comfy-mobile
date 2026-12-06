"""Name known anime/game characters in auto-caption workflows.

Two ways, chosen by what ComfyUI has installed:

* Booru tagger: a tagger trained on Danbooru's character tags looks at the same photo as the caption node, and the
  characters it is confident about go into the caption node's `character_name` input, so the caption refers to them
  by name ("Tifa Lockhart standing in…").
* WD14 tagger + Character Prompt From Tags: the WD14 tagger reads the photo and the character node picks the tags that
  name known characters; those names go in front of the prompt the workflow writes (the single text every sampler's
  positive prompt is encoded from, `caption_review.trigger_target`). Works with any caption node.

Added at run time, so PC workflows need no edit; a workflow that already wires or types a character name, or already
runs Character Prompt From Tags, is left alone.

It only recognises fictional characters from the tagger's tag list. It does not identify real people.
"""
if __package__:
    from app.workflow_controls import caption_nodes, active_nodes
    from app.caption_review import trigger_target
else:  # flat imports inside the Docker image
    from workflow_controls import caption_nodes, active_nodes
    from caption_review import trigger_target

LOADER, TAGGER = "Load Booru Tagger", "Booru Tagger"
# PixAI v1.0 (what the bundled workflows used) first: per-tag best thresholds and a large character list.
PREFERRED_MODELS = ("pixai-tagger-v1.0-fp16", "pixai-tagger-v1.0-fp32", "wd-eva02-large-tagger-v3", "wd-vit-large-tagger-v3")
# The bundled workflows' settings: a low general threshold (tags are not used) and a character threshold that,
# with PixAI's per-tag best thresholds, names clear likenesses and cosplay without guessing on every face.
SETTINGS = {"threshold": 0.35, "character_threshold": 0.45, "use_best_threshold": True, "trailing_comma": False,
            "sort_tags": False, "exclude_tags": "", "chunk_size": 0, "replace_underscore": True}
TAGGER_ID, LOADER_ID, PREVIEW_ID = "mobile_tagger", "mobile_tagger_model", "mobile_characters"
WD14, PICKER = "WD14Tagger|pysssss", "CharacterPromptFromTags"
WD14_MODELS = ("wd-eva02-large-tagger-v3", "wd-vit-large-tagger-v3", "wd-swinv2-tagger-v3", "wd-vit-tagger-v3")
# Only the character tags are used; 0.8 names clear likenesses and cosplay without guessing on every face.
WD14_SETTINGS = {"threshold": 0.35, "character_threshold": 0.8, "replace_underscore": True, "trailing_comma": False,
                 "exclude_tags": ""}
NAMES_ID, JOIN_ID, CLEAN_ID = "mobile_character_names", "mobile_characters_join", "mobile_characters_clean"
RESERVED = (TAGGER_ID, LOADER_ID, PREVIEW_ID, NAMES_ID, JOIN_ID, CLEAN_ID)


def _link(value):
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int)


def _combo(info, class_type, field):
    from_schema = (info.get(class_type, {}).get("input", {}).get("required") or {}).get(field)
    if not from_schema:
        return []
    head = from_schema[0]
    options = head if isinstance(head, list) else (from_schema[1].get("options") if len(from_schema) > 1 and isinstance(from_schema[1], dict) else None)
    return [o for o in options or [] if isinstance(o, str)]


def _models(info):
    return _combo(info, LOADER, "model_name")


def _slot(info):
    names = info.get(TAGGER, {}).get("output_name") or []
    return names.index("character_tags") if "character_tags" in names else None


def _booru_support(graph, info):
    nodes = [key for key in caption_nodes(graph, info)
             if "character_name" in (info.get(graph[key]["class_type"], {}).get("input", {}).get("required") or {})]
    if len(nodes) != 1:
        return None
    inputs = graph[nodes[0]]["inputs"]
    if not _link(inputs.get("image")):
        return {"supported": False, "reason": "The caption node has no input photo."}
    if _link(inputs.get("character_name")) or str(inputs.get("character_name") or "").strip():
        return {"supported": False, "reason": "This workflow already sets the character name itself."}
    model = next((m for m in PREFERRED_MODELS if m in _models(info)), _models(info)[0])
    return {"supported": True, "how": "booru", "node": nodes[0], "model": model}


def _photo(graph, info, node_id):
    """The linked IMAGE input of a node (the photo a caption node reads)."""
    schema = info.get(graph[node_id]["class_type"], {}).get("input", {})
    for field, definition in {**(schema.get("required") or {}), **(schema.get("optional") or {})}.items():
        value = graph[node_id]["inputs"].get(field)
        if isinstance(definition, list) and definition and definition[0] == "IMAGE" and _link(value):
            return value
    return None


def _wd14_support(graph, info):
    if WD14 not in info or PICKER not in info or "StringConcatenate" not in info or "RegexReplace" not in info:
        return {"supported": False, "reason": "Needs the Booru Tagger, or the WD14 tagger with Character Prompt From Tags, on ComfyUI."}
    active = active_nodes(graph, info)
    own = [k for k in active if graph[k]["class_type"] == PICKER]
    if own:
        title = (graph[own[0]].get("_meta") or {}).get("title") or PICKER
        return {"supported": False, "reason": f"This workflow already names characters itself ('{title}')."}
    captions = caption_nodes(graph, info)
    if len(captions) != 1:
        return {"supported": False, "reason": "Needs exactly one caption node that runs."}
    photo = _photo(graph, info, captions[0])
    if photo is None:
        return {"supported": False, "reason": "The caption node has no input photo."}
    target = trigger_target(graph, info)
    if not target:
        return {"supported": False, "reason": "The prompt text has no single source to put the names in front of."}
    models = _combo(info, WD14, "model")
    model = next((m for m in WD14_MODELS if m in models), models[0] if models else None)
    if model is None:
        return {"supported": False, "reason": "The WD14 tagger has no models."}
    return {"supported": True, "how": "wd14", "node": captions[0], "photo": photo, "target": target, "model": model}


def support(graph: dict, info: dict) -> dict:
    """Whether this workflow can name characters, how, and on which caption node."""
    if any(key in graph for key in RESERVED):
        return {"supported": False, "reason": "Reserved character tagger node ID is already used."}
    if TAGGER in info and _models(info) and _slot(info) is not None:
        found = _booru_support(graph, info)
        if found is not None:
            return found
    return _wd14_support(graph, info)


def _defaults(info, class_type, given, settings):
    schema = info[class_type].get("input", {})
    inputs = dict(given)
    for field, definition in {**(schema.get("required") or {}), **(schema.get("optional") or {})}.items():
        if field in inputs:
            continue
        if field in settings:
            inputs[field] = settings[field]
        elif isinstance(definition, list) and len(definition) > 1 and isinstance(definition[1], dict) and "default" in definition[1]:
            inputs[field] = definition[1]["default"]
    return inputs


def _add_wd14(graph, info, found):
    """WD14 tags -> character names -> in front of the prompt text, with a stray leading comma removed."""
    graph[TAGGER_ID] = {"class_type": WD14, "inputs": _defaults(info, WD14, {"image": found["photo"], "model": found["model"]}, WD14_SETTINGS)}
    graph[NAMES_ID] = {"class_type": PICKER, "inputs": _defaults(info, PICKER, {"tags": [TAGGER_ID, 0]}, {
        "character_weight": 1.0, "character_label": "", "prompt_start": "", "prompt_end": ""})}
    target = found["target"]
    consumers = [(node, field) for node in graph.values() for field, value in node["inputs"].items() if value == target]
    graph[JOIN_ID] = {"class_type": "StringConcatenate", "inputs": {"string_a": [NAMES_ID, 1], "string_b": target, "delimiter": ", "}}
    graph[CLEAN_ID] = {"class_type": "RegexReplace", "inputs": _defaults(info, "RegexReplace", {
        "string": [JOIN_ID, 0], "regex_pattern": r"^\s*,\s*", "replace": ""}, {})}
    for node, field in consumers:
        node["inputs"][field] = [CLEAN_ID, 0]


def add_tagger(graph: dict, info: dict) -> bool:
    """Wire a tagger's character names into the caption or prompt. False when the workflow can't take it."""
    found = support(graph, info)
    if not found["supported"]:
        return False
    if found["how"] == "wd14":
        _add_wd14(graph, info, found)
        return True
    caption = graph[found["node"]]["inputs"]
    graph[LOADER_ID] = {"class_type": LOADER, "inputs": {"model_name": found["model"]}}
    graph[TAGGER_ID] = {"class_type": TAGGER, "inputs": _defaults(info, TAGGER, {
        "tagger_model": [LOADER_ID, 0], "tagger_info": [LOADER_ID, 1], "image": caption["image"]}, SETTINGS)}
    caption["character_name"] = [TAGGER_ID, _slot(info)]
    return True


def add_preview(graph: dict, info: dict) -> None:
    """Show the recognised names on the job card, if the tagger is still part of this run's graph."""
    if "PreviewAny" not in info:
        return
    if NAMES_ID in graph:
        graph[PREVIEW_ID] = {"class_type": "PreviewAny", "inputs": {"source": [NAMES_ID, 1]}}
    elif TAGGER_ID in graph and graph[TAGGER_ID]["class_type"] == TAGGER:
        graph[PREVIEW_ID] = {"class_type": "PreviewAny", "inputs": {"source": [TAGGER_ID, _slot(info)]}}
