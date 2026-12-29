"""A plain-language account of how the app reads a workflow, shown on the phone.

When a workflow changes on the PC and the phone does something unexpected, this says which node the app took as
the prompt, the photo, the caption and so on, and which `📱` title in ComfyUI changes it, so a workflow change
is fixed by renaming a node rather than by changing the app.
"""
import json
import re

try:
    from app.workflow_conversion import prompt_binding, ConversionError
    from app.workflow_markers import LABELS, role as marker_role
except ImportError:  # flat imports inside the Docker image
    from workflow_conversion import prompt_binding, ConversionError
    from workflow_markers import LABELS, role as marker_role

TIP = f"Title a node '{LABELS['prompt']}', '{LABELS['negative']}' or '{LABELS['hide']}' in ComfyUI to set its role."


def _title(graph, node_id):
    node = graph.get(node_id) or {}
    return (node.get("_meta") or {}).get("title") or node.get("class_type") or node_id


def _line(label, text, level="ok"):
    return {"label": label, "text": text, "level": level}


def _prompt(ui, graph, images):
    if ui is None:
        takes = any("{{prompt}}" in v for n in graph.values() for v in n["inputs"].values() if isinstance(v, str))
        return [_line("Prompt", "Your typed prompt replaces {{prompt}} in the workflow." if takes
                      else "This workflow takes no typed prompt.", "ok" if takes else "info")]
    if "{{prompt}}" in json.dumps(ui):
        return [_line("Prompt", "Your typed prompt replaces {{prompt}} in the workflow.")]
    try:
        binding = prompt_binding(ui)
    except ConversionError as exc:
        return [_line("Prompt", str(exc), "error")]
    lines = []
    targets = binding["targets"]
    if len(targets) == 1:
        node = targets[0][0]
        title = str(node.get("title") or node.get("type"))
        if binding["how"] == "marker":
            lines.append(_line("Prompt", f"Your typed prompt goes into '{title}' (set by its title)."))
        else:
            lines.append(_line("Prompt", f"Your typed prompt goes into '{title}' (guessed). Title it "
                               f"'{LABELS['prompt']}' if that is wrong.", "info"))
    elif len(targets) > 1:
        names = ", ".join(f"'{n.get('title') or n.get('type')} #{n.get('id')}'" if not n.get('title') else f"'{n['title']}'"
                          for n, _ in targets)
        lines.append(_line("Prompt", f"Several nodes could be the prompt ({names}). Title the right one "
                           f"'{LABELS['prompt']}' in ComfyUI.", "error"))
    elif images:
        lines.append(_line("Prompt", "No typed prompt: the workflow writes its own from the photo.", "info"))
    else:
        lines.append(_line("Prompt", "No typed prompt found. If the workflow should take one, title its text box "
                           f"'{LABELS['prompt']}' in ComfyUI.", "warn"))
    lines += [_line("Prompt", note, "info") for note in binding["notes"]]
    return lines


def _reads_photo(graph, node_id, object_info):
    schema = object_info.get(graph[node_id]["class_type"], {}).get("input", {})
    fields = {**(schema.get("required") or {}), **(schema.get("optional") or {})}
    return any(isinstance(d, list) and d and d[0] == "IMAGE" and isinstance(graph[node_id]["inputs"].get(f), list)
               for f, d in fields.items())


def describe(ui, graph, controls, object_info, extras=None):
    """Lines of {label, text, level} for a converted workflow. `ui` is the original UI graph, or None for API format."""
    extras = extras or {}
    images = sorted((k for k, n in graph.items() if n.get("class_type") == "LoadImage"),
                    key=lambda k: [int(p) if p.isdigit() else 0 for p in k.split(":")])
    lines = _prompt(ui, graph, images)
    if images:
        names = ", ".join(f"'{_title(graph, k)}'" for k in images)
        lines.append(_line("Photos", f"Takes {len(images)} photo{'s' if len(images) > 1 else ''} from the phone: {names}."))
    for cap in controls.get("captions") or []:
        if cap["node"] in graph and _reads_photo(graph, cap["node"], object_info):
            lines.append(_line("Caption", f"'{_title(graph, cap['node'])}' writes the prompt from the photo."))
        else:
            lines.append(_line("AI text", f"'{_title(graph, cap['node'])}' rewrites the prompt with an AI model."))
    negative = controls.get("negative_prompt")
    if negative:
        how = "set by its title" if negative.get("how") == "marker" else "feeds the sampler's negative input"
        lines.append(_line("Negative", f"'{_title(graph, negative['node'])}' is the negative prompt ({how})."))
    elif controls.get("samplers"):
        lines.append(_line("Negative", "No single negative prompt text found, so it is not editable here. Title it "
                           f"'{LABELS['negative']}' to change that.", "info"))
    roles = [f.get("role") for g in controls.get("settings") or [] for f in g["fields"]]
    llms = roles.count("llm_model") + sum("model" in cap.get("options", {}) for cap in controls.get("captions") or [])
    picks = [f"{len(controls.get('models') or []) + roles.count('image_model')} image model", f"{llms} LLM", f"{len(controls.get('loras') or [])} LoRA",
             f"{len(controls.get('samplers') or [])} sampler"]
    lines.append(_line("Controls", ", ".join(p + ("" if p.startswith("1 ") else "s") for p in picks)
                       + (", image size" if controls.get("size") else "") + (", video" if controls.get("video") else "")
                       + (", face detailer" if controls.get("detailers") else "") + "."))
    source = controls.get("model_source")
    if source:
        lines.append(_line("Image model", f"Loaded by '{source['title']}' ({source['class']}), which has no model dropdown the app "
                           f"can read. Its inputs: {', '.join(source['fields']) or 'none'}.", "warn"))
    off = [x.get("title") or _title(graph, x["node"]) for x in controls.get("loras") or [] if x.get("bypassed")]
    if off:
        lines.append(_line("LoRAs", f"Bypassed in ComfyUI, can be switched on here: {', '.join(dict.fromkeys(off))}."))
    lines += [_line("LoRAs", f"'{n['title']}' {n['text']}.", "warn" if "can't" in n["text"] else "info")
              for n in controls.get("lora_notes") or []]
    hidden = [k for k, n in graph.items() if marker_role((n.get("_meta") or {}).get("title")) == "hide"]
    settings = controls.get("settings") or []
    text = f"{len(settings)} other node{'s' if len(settings) != 1 else ''} with settings you can change"
    lines.append(_line("Settings", text + (f"; {len(hidden)} hidden by '{LABELS['hide']}'." if hidden else ".")))
    if extras.get("trigger_words"):
        lines.append(_line("LoRA words", "Trigger words of LoRAs you pick are added to the workflow's own prompt."))
    review = extras.get("caption_review") or {}
    if images and review:
        lines.append(_line("Review", "You can preview and edit the caption before rendering." if review.get("supported")
                           else f"Caption preview unavailable: {review.get('reason') or 'unsupported workflow'}.",
                           "ok" if review.get("supported") else "info"))
    return lines


HINTS = (
    (re.compile(r"Missing ComfyUI node type", re.I),
     "Install the missing custom node on the PC (ComfyUI Manager), or remove it from the workflow."),
    (re.compile(r"Bypassed or muted subgraph", re.I),
     "Un-bypass the subgraph in ComfyUI, or delete it if it is unused."),
    (re.compile(r"Nested subgraph", re.I), "Unpack the inner subgraph in ComfyUI (right-click → Unpack Subgraph)."),
    (re.compile(r"could be the prompt|unique positive prompt", re.I),
     f"Title the node your prompt should go into '{LABELS['prompt']}'."),
    (re.compile(r"Unsupported node", re.I),
     "Install the missing custom node on the PC (ComfyUI Manager), or remove it from the workflow."),
    (re.compile(r"is not available in ComfyUI", re.I),
     "A model or file this workflow uses is not installed on the PC: pick an installed one in ComfyUI and save."),
    (re.compile(r"can't map|saved values for|expected (integer|number)", re.I),
     "Open the workflow in ComfyUI and save it again so its saved values match the installed nodes. If this "
     "stays, that node needs support in the app."),
    (re.compile(r"Broken link|missing node|not connected|unconnected", re.I),
     "Reconnect or delete the broken link in ComfyUI and save."),
)


def hints(errors):
    """What to change in ComfyUI for each kind of error, once each."""
    out = []
    for error in errors or []:
        for pattern, hint in HINTS:
            if pattern.search(str(error)) and hint not in out:
                out.append(hint)
                break
    return out
