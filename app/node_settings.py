"""Every plain setting of every node in a converted workflow, so nodes added or changed on the PC reach the phone
without code changes. Values are checked against ComfyUI's own schema (type, min/max, options) when a job applies them.

Fields the dedicated controls own (models, LoRAs, samplers, size, captions, video, prompts) are left to those
controls, and plumbing fields (seeds, file paths, URLs, devices) are never offered."""
import math
import re

try:
    from app import field_roles
    from app.workflow_markers import MARK, role as marker_role
except ImportError:  # flat imports inside the Docker image
    import field_roles
    from workflow_markers import MARK, role as marker_role

# Seeds follow the phone's seed box; file names, folders and addresses stay as the workflow author set them.
SKIP_FIELD = re.compile(r"(^|_)(seed|noise_seed|control_after_generate|url|host|port|path|dir|directory|folder|"
                        r"filename|prefix|device|api_key|token)(_|$)", re.I)
SKIP_CLASSES = {"LoadImage", "LoadImageMask", "SaveImage", "PreviewImage", "PreviewAny"}
# Plumbing nodes whose settings are rarely changed from the phone: listed under "Advanced" instead of with the rest.
ADVANCED_CLASSES = {"SAMLoader", "UltralyticsDetectorProvider", "VAEDecodeTiled", "VAEEncodeTiled", "RegexReplace",
                    "PrepImageForClipVision", "IPAdapterUnifiedLoader", "LlamaSwapConnection", "OllamaConnectivity",
                    "CLIPLoader", "DualCLIPLoader", "VAELoader", "CLIPVisionLoader", "easy cleanGpuUsed",
                    "StringConcatenate", "ImageResize+", "ImageScaleToTotalPixels", "Logic NOT", "QwenImage21Cache"}
# A node titled with this marker is pinned to the top of the phone's settings list (`📱 Hide` hides it instead).
PIN = MARK
MAX_TEXT = 10000
MAX_OPTIONS = 2000
# A model name on an LLM server ("qwen3-vl:8b", "hf.co/org/model:Q8_0"): never an address or a path outside it.
SERVER_MODEL = re.compile(r"(?!.*(\.\.|//))[\w][\w.:/@+() -]{0,199}")


class SettingsError(ValueError):
    pass


def _definition(object_info, class_type, field):
    schema = object_info.get(class_type, {}).get("input", {})
    return (schema.get("required") or {}).get(field) or (schema.get("optional") or {}).get(field)


def _kind(definition):
    """(type, extra) for a schema entry: int, float, bool, combo, text; None for sockets and unknown types."""
    if not isinstance(definition, list) or not definition:
        return None, {}
    head = definition[0]
    extra = definition[1] if len(definition) > 1 and isinstance(definition[1], dict) else {}
    if extra.get("forceInput"):
        return None, extra
    if isinstance(head, list):
        return "combo", {**extra, "options": head}
    return {"INT": "int", "FLOAT": "float", "BOOLEAN": "bool", "STRING": "text", "COMBO": "combo"}.get(head), extra


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _field(class_type, name, value, definition, role=None):
    kind, extra = _kind(definition)
    if kind is None or isinstance(value, (list, dict)):
        return None
    if role == "llm_model" and (kind == "text" or not extra.get("options")):
        # Ollama-type nodes fill their model list in the browser, so the schema has none to pick from.
        if not isinstance(value, str) or (value and not SERVER_MODEL.fullmatch(value)):
            return None
        return {"name": name, "type": "text", "value": value, "format": "model"}
    out = {"name": name, "type": kind, "value": value}
    if isinstance(extra.get("tooltip"), str):
        out["tip"] = extra["tooltip"][:300]
    if kind in ("int", "float"):
        if not _number(value) or (kind == "int" and value != int(value)):
            return None
        for key in ("min", "max", "step"):
            if _number(extra.get(key)) and abs(extra[key]) < 1e15:
                out[key] = extra[key]
        if extra.get("round") is not None and _number(extra.get("round")) and kind == "float" and "step" not in out:
            out["step"] = extra["round"]
    elif kind == "bool":
        if not isinstance(value, bool):
            return None
    elif kind == "combo":
        options = extra.get("options")
        if not isinstance(value, str) or not isinstance(options, list) or not options or len(options) > MAX_OPTIONS:
            return None
        out["options"] = [o for o in options if isinstance(o, str)]
    elif kind == "text":
        # Only paragraph text (and string primitives); one-line strings are mostly names and paths.
        primitive = class_type in ("PrimitiveString", "PrimitiveStringMultiline")
        if not isinstance(value, str) or "{{prompt}}" in value or len(value) > MAX_TEXT or not (extra.get("multiline") or primitive):
            return None
        out["multiline"] = True
    return out


def _order(node_id):
    return [int(p) if p.isdigit() else 0 for p in node_id.split(":")]


def find(graph: dict, object_info: dict, owned: set, loras=(), idle=()) -> list:
    """Groups of {node, class, title, pinned, fields} for every node with settings the phone may change. A field that
    picks a model or tunes a sampler carries a `role` (field_roles), unless its node is `idle` and never runs."""
    groups, files, loras = [], field_roles.image_files(object_info), set(loras)
    for node_id, node in graph.items():
        class_type = node.get("class_type")
        if class_type in SKIP_CLASSES or node_id.startswith("mobile_"):
            continue
        if marker_role((node.get("_meta") or {}).get("title")) == "hide":
            continue
        fields, schema_advanced = [], []
        for name, value in node.get("inputs", {}).items():
            if (node_id, name) in owned or (node_id, "*") in owned:
                continue
            definition = _definition(object_info, class_type, name)
            role = field_roles.role(graph, object_info, node_id, name, files, loras) if definition else None
            # Some loaders call their model dropdown "model_path"; its choices are still ComfyUI's own list.
            if SKIP_FIELD.search(name) and not (role in ("image_model", "llm_model") and _kind(definition)[1].get("options")):
                continue
            found = _field(class_type, name, value, definition, role) if definition else None
            if found:
                if role and node_id not in idle:
                    found["role"] = role
                fields.append(found)
                schema_advanced.append(isinstance(definition, list) and len(definition) > 1
                                       and isinstance(definition[1], dict) and definition[1].get("advanced") is True)
        if not fields:
            continue
        title = (node.get("_meta") or {}).get("title") or object_info.get(class_type, {}).get("display_name") or class_type
        pinned = title.startswith(PIN)
        # A text box titled like a file name or folder ("Filename Prefix") is plumbing too, like the SKIP_FIELD fields.
        plumbing_title = class_type.startswith("PrimitiveString") and SKIP_FIELD.search(re.sub(r"\W+", "_", title))
        advanced = not pinned and (class_type in ADVANCED_CLASSES or all(schema_advanced) or bool(plumbing_title))
        groups.append({"node": node_id, "class": class_type, "title": title.removeprefix(PIN).strip() or class_type,
                       "pinned": pinned, "advanced": advanced, "fields": fields})
    return sorted(groups, key=lambda g: (not g["pinned"], _order(g["node"])))


def apply(graph: dict, groups: list, changes: dict) -> None:
    """Apply {node: {field: value}} in place; only fields find() offered, within the schema's limits."""
    by_node = {g["node"]: {f["name"]: f for f in g["fields"]} for g in groups}
    for node_id, values in changes.items():
        fields = by_node.get(node_id)
        if fields is None:
            raise SettingsError(f"Node {node_id} has no settings that can change in this workflow")
        if not isinstance(values, dict):
            raise SettingsError(f"Settings for node {node_id} must be an object")
        for name, value in values.items():
            field = fields.get(name)
            if field is None:
                raise SettingsError(f"{name} cannot be changed on node {node_id}")
            graph[node_id]["inputs"][name] = _check(field, value, node_id)


def _check(field, value, node_id):
    name, kind = field["name"], field["type"]
    where = f"{name} on node {node_id}"
    if kind in ("int", "float"):
        if not _number(value):
            raise SettingsError(f"{where} must be a number")
        if kind == "int":
            if value != int(value):
                raise SettingsError(f"{where} must be a whole number")
            value = int(value)
        else:
            value = float(value)
        if ("min" in field and value < field["min"]) or ("max" in field and value > field["max"]):
            raise SettingsError(f"{where} must be between {field.get('min', '-∞')} and {field.get('max', '∞')}")
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise SettingsError(f"{where} must be on or off")
        return value
    if kind == "combo":
        if value not in field["options"]:
            raise SettingsError(f"Unknown {name.replace('_', ' ')} on node {node_id}: {value}")
        return value
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise SettingsError(f"{where} must be text of at most {MAX_TEXT} characters")
    if "{{prompt}}" in value:
        raise SettingsError(f"{where} cannot contain the prompt placeholder")
    if field.get("format") == "model" and not SERVER_MODEL.fullmatch(value):
        raise SettingsError(f"{where} must be a model name")
    return value
