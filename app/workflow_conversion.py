"""Conservative LiteGraph UI -> ComfyUI API conversion.

Never guess subgraph wiring or widget values: unsupported graphs fail closed.
"""
import copy
import json

try:
    from app.workflow_markers import LABELS as MARKER_LABELS, role as marker_role
except ImportError:  # flat imports inside the Docker image
    from workflow_markers import LABELS as MARKER_LABELS, role as marker_role


class ConversionError(ValueError):
    pass


def _enum_options(definition):
    """Choices for a combo input: legacy `[[...]]` or V3 `["COMBO", {"options": [...]}]`."""
    if isinstance(definition[0], list):
        return definition[0]
    if definition[0] == "COMBO" and len(definition) > 1 and isinstance(definition[1], dict):
        return definition[1].get("options")
    return None


def normalize_object_info(object_info):
    """Give inputs that take several types their widget's type, in place, as ComfyUI's frontend does.

    A V3 MultiType input reads `["COMBO,STRING", {"widgetType": "COMBO", "options": [...]}]`: a dropdown that also takes
    a text link. WAS Node Suite v3 declares every model and LoRA dropdown this way. The frontend draws
    `widgetType ?? type`; with the type replaced here, the rest of the app sees an ordinary dropdown or number."""
    def walk(section):
        for definition in section.values() if isinstance(section, dict) else ():
            if not (isinstance(definition, list) and len(definition) > 1 and isinstance(definition[1], dict)):
                continue
            extra = definition[1]
            if isinstance(definition[0], str) and extra.get("widgetType") in (*WIDGET_TYPES, DYNAMIC_COMBO):
                definition[0] = extra["widgetType"]
            if definition[0] == DYNAMIC_COMBO:
                for option in extra.get("options") or []:
                    inputs = option.get("inputs") if isinstance(option, dict) else None
                    for part in inputs.values() if isinstance(inputs, dict) else ():
                        walk(part)

    for node in object_info.values() if isinstance(object_info, dict) else ():
        schema = node.get("input") if isinstance(node, dict) else None
        if isinstance(schema, dict):
            walk(schema.get("required"))
            walk(schema.get("optional"))
    return object_info


def _resolve_choice(value, options):
    """Map a bare or cross-OS model path onto ComfyUI's matching option."""
    if value in options or not isinstance(value, str) or "." not in value:
        return value
    norm = value.replace("\\", "/")
    for o in options:
        if isinstance(o, str) and o.replace("\\", "/") == norm:
            return o
    base = norm.rsplit("/", 1)[-1]
    matches = [o for o in options if isinstance(o, str) and o.replace("\\", "/").rsplit("/", 1)[-1] == base]
    return matches[0] if len(matches) == 1 else value


WIDGET_TYPES = ("STRING", "INT", "FLOAT", "BOOLEAN", "COMBO")
DYNAMIC_COMBO = "COMFY_DYNAMICCOMBO_V3"
AUTOGROW = "COMFY_AUTOGROW_V3"
# Modes of the randomize/fixed widget ComfyUI's frontend adds after a value with `control_after_generate`.
CONTROL_MODES = ("fixed", "increment", "decrement", "randomize", "increment-wrap")
SUBGRAPH_INPUT, SUBGRAPH_OUTPUT = "-10", "-20"
# Widgets added by a node's frontend script, absent from /object_info, in widgets_values order after the schema's.
FRONTEND_WIDGETS = {
    "Power Puter (rgthree)": ("outputs", "code"),
    "TriggerWord Toggle (LoraManager)": ("toggle_trigger_words", "orinalMessage"),
}
# Nodes whose extra saved values only show the last result (rgthree's comparer saves its A/B slider state,
# the WD14 tagger its last tags).
DISPLAY_WIDGETS = {"ShowText|pysssss", "Image Comparer (rgthree)", "WD14Tagger|pysssss"}
UPLOAD_OPTIONS = ("image_upload", "video_upload", "audio_upload")
# Canvas-only nodes that ComfyUI's frontend leaves out of the prompt (LiteGraph `isVirtualNode`). rgthree's group and
# node togglers only change other nodes' saved modes, which the converter already reads.
VIRTUAL_NODES = {"MarkdownNote", "Note", "Reroute",
                 "Fast Groups Bypasser (rgthree)", "Fast Groups Muter (rgthree)", "Fast Bypasser (rgthree)",
                 "Fast Muter (rgthree)", "Fast Actions Button (rgthree)", "Bookmark (rgthree)", "Label (rgthree)"}


def _frontend_widgets(kind, fields, leftover):
    """Map values saved for frontend-only widgets. Returns (values by key, values still unaccounted for)."""
    if kind in DISPLAY_WIDGETS:
        return {}, []
    if any(isinstance(d, list) and len(d) > 1 and isinstance(d[1], dict) and any(d[1].get(o) for o in UPLOAD_OPTIONS) for d in fields.values()):
        leftover = leftover[1:]  # the upload button's value
    if kind == "Power Lora Loader (rgthree)":
        # Its header, divider and Add button serialize too; only the lora_N rows reach the node.
        loras = [v for v in leftover if isinstance(v, dict) and "lora" in v]
        return {f"lora_{i}": v for i, v in enumerate(loras, 1)}, []
    names = FRONTEND_WIDGETS.get(kind, ())
    return dict(zip(names, leftover)), leftover[len(names):]


def _map_widgets(fields, values, widget_inputs=()):
    """Map widgets_values onto inputs in schema order.

    ComfyUI keeps a slot for every widget, even when it is linked (but `forceInput` inputs
    are sockets with no widget, so they have none), and serializes a
    control widget (randomize/fixed) after seed-like INTs. A V3 dynamic combo is followed
    by its chosen option's sub-widgets, sent to the API as `<combo>.<sub>` keys.
    Custom node widgets (e.g. LoraManager's AUTOCOMPLETE_TEXT_LORAS / LORAS) are included
    when the node's input entry marks them with a `widget` descriptor.
    Returns (values by key, schema of the chosen dynamic sub-inputs, their required keys, values no input took).
    """
    mapped, extra, required = {}, {}, []
    pos = 0

    def walk(definitions, prefix, nested):
        nonlocal pos
        for name, definition in definitions:
            if not (isinstance(definition, list) and definition):
                continue
            dtype = definition[0]
            if not (dtype in WIDGET_TYPES or dtype == DYNAMIC_COMBO or isinstance(dtype, list) or (not nested and name in widget_inputs)):
                continue
            options = definition[1] if len(definition) > 1 and isinstance(definition[1], dict) else {}
            if options.get("forceInput"):
                continue  # a socket only: the frontend gives it no widget, so it has no saved value
            if pos < len(values) and dtype == "AUTOCOMPLETE_TEXT_LORAS" and isinstance(values[pos], dict) and "textWidgetName" in values[pos]:
                pos += 1  # LoraManager serializes a leading config/version dict before its text widget
            if pos >= len(values):
                return
            key = prefix + name
            mapped[key] = values[pos]
            pos += 1
            if dtype == "INT" and options.get("control_after_generate", not nested and name in ("seed", "noise_seed")):
                pos += 1
            elif dtype != "INT" and options.get("control_after_generate") and pos < len(values) and values[pos] in CONTROL_MODES:
                # Files saved before the node had this option hold no control value, so only a real mode is skipped.
                # A dropdown's control is followed by a filter text (LoRA Manager's checkpoint loader).
                pos += 1 if dtype == "FLOAT" else 2
            if dtype == DYNAMIC_COMBO:
                chosen = next((o for o in options.get("options", []) if o.get("key") == mapped[key]), None)
                if chosen is None:
                    raise ConversionError(f"{key}: saved option {mapped[key]!r} is not available in ComfyUI")
                sub = chosen.get("inputs", {})
                for section in ("required", "optional"):
                    for sub_name, sub_def in sub.get(section, {}).items():
                        extra[f"{key}.{sub_name}"] = sub_def
                        if section == "required":
                            required.append(f"{key}.{sub_name}")
                walk(list(sub.get("required", {}).items()) + list(sub.get("optional", {}).items()), key + ".", True)

    walk(list(fields.items()), "", False)
    return mapped, extra, required, values[pos:]


def _parse_links(raw):
    links = {}
    for link in raw or []:
        if isinstance(link, list) and len(link) >= 5:
            links[link[0]] = (str(link[1]), int(link[2]), str(link[3]), int(link[4]))
        elif isinstance(link, dict):
            links[link["id"]] = (str(link["origin_id"]), int(link["origin_slot"]), str(link["target_id"]), int(link["target_slot"]))
    return links


def _repair_links(nodes, links):
    """Restore links missing from the links array when both ends still reference them.

    ComfyUI's link validator repairs this on load; only an unambiguous single origin and target is accepted.
    """
    origins, targets = {}, {}
    for node in nodes:
        for slot, out in enumerate(node.get("outputs") or []):
            for lid in out.get("links") or []:
                origins.setdefault(lid, []).append((str(node.get("id")), slot))
        for slot, item in enumerate(node.get("inputs") or []):
            if item.get("link") is not None:
                targets.setdefault(item["link"], []).append((str(node.get("id")), slot))
    for lid, ends in targets.items():
        if lid not in links and len(ends) == 1 and len(origins.get(lid, [])) == 1:
            links[lid] = (*origins[lid][0], *ends[0])
    return links


def _flatten(data):
    """Inline subgraph instances. Inner node IDs become `<instance>:<inner>`, as in ComfyUI's API format.

    Instance widgets_values line up with the subgraph's widget-type inputs in order; a value
    feeding an inner widget becomes an `__overrides` entry on that inner node. Nested subgraphs are
    expanded inside their definition first, so their IDs read `<outer>:<instance>:<inner>`.
    """
    nodes = copy.deepcopy(data["nodes"])
    links = _repair_links(nodes, _parse_links(data.get("links")))
    defs = {s["id"]: s for s in (data.get("definitions") or {}).get("subgraphs", []) if isinstance(s, dict) and "id" in s}
    if not defs:
        return nodes, links
    return _expand(nodes, links, defs, ())


def _definition(sg, defs, stack):
    """A subgraph's own nodes and links, with any subgraphs nested in it already expanded."""
    if sg["id"] in stack or len(stack) > 8:
        raise ConversionError(f"Subgraph {sg.get('name') or sg['id']!r} contains itself")
    nodes = copy.deepcopy(sg.get("nodes", []))
    links = _repair_links(nodes, _parse_links(sg.get("links")))
    if any(n.get("type") in defs for n in nodes):
        nodes, links = _expand(nodes, links, defs, stack + (sg["id"],))
    return nodes, links


def _expand(nodes, links, defs, stack):
    # A muted or bypassed instance is not expanded, as in ComfyUI's frontend (graphToPrompt skips the inner nodes of
    # a NEVER/BYPASS subgraph node). It stays as one node, so convert_ui drops it and resolve() treats links from it
    # like any muted (dropped) or bypassed (same-typed input passed through) node.
    expanded = [n for n in nodes if n.get("type") in defs and n.get("mode", 0) == 0]
    for inst in nodes:
        if inst.get("type") in defs and inst.get("mode", 0) not in (0, 2, 4):
            raise ConversionError(f"Unsupported mode {inst.get('mode')!r} on subgraph {inst['type']!r}")
    flat = [n for n in nodes if n not in expanded]
    outputs = {}  # (instance id, output slot) -> ("link", origin, slot)
    consumed = set()
    for inst in expanded:
        sg, iid = defs[inst["type"]], str(inst["id"])
        label = sg.get("name") or inst["type"]
        sg_inputs = sg.get("inputs", [])
        widget_inputs = [i for i in sg_inputs if i.get("type") in WIDGET_TYPES]
        values = inst.get("widgets_values", [])
        listed = {i.get("name"): i for i in inst.get("inputs", [])}
        if not values and widget_inputs and all(i.get("name") in listed and "widget" not in listed[i.get("name")]
                                                for i in widget_inputs):
            # Newer frontends list unpromoted inputs as plain sockets and save no values for them: an unconnected one
            # leaves the inner node's own widget value in place.
            widget_inputs, values = [], []
        if not isinstance(values, list) or len(values) != len(widget_inputs):
            raise ConversionError(f"Subgraph {label!r}: {len(values) if isinstance(values, list) else '?'} saved values for {len(widget_inputs)} widget inputs")
        literal = {i["name"]: v for i, v in zip(widget_inputs, values)}
        by_name = {i.get("name"): i for i in inst.get("inputs", [])}
        sources = []
        for sgi in sg_inputs:
            item = by_name.get(sgi.get("name"))
            if item and item.get("link") is not None:
                entry = links.get(item["link"])
                if not entry or entry[2] != iid:
                    raise ConversionError(f"Broken link on {iid}.{sgi.get('name')}")
                consumed.add(item["link"])
                sources.append(("link", entry[0], entry[1]))
            elif sgi.get("name") in literal:
                sources.append(("value", literal[sgi["name"]]))
            else:
                sources.append(None)
        inner = {}
        sg_nodes, sg_links = _definition(sg, defs, stack)
        for node in sg_nodes:
            node["id"] = f"{iid}:{node['id']}"
            inner[node["id"]] = node
            flat.append(node)
        for lid, (origin, oslot, target, tslot) in sg_links.items():
            key = (iid, lid)
            if target == SUBGRAPH_OUTPUT:
                if origin == SUBGRAPH_INPUT:
                    raise ConversionError(f"Subgraph {label!r} passes an input straight to an output")
                outputs[(iid, tslot)] = (f"{iid}:{origin}", oslot)
                continue
            dest = inner.get(f"{iid}:{target}")
            if dest is None or tslot >= len(dest.get("inputs", [])):
                raise ConversionError(f"Broken link inside subgraph {label!r}")
            slot = dest["inputs"][tslot]
            if origin == SUBGRAPH_INPUT:
                source = sources[oslot] if oslot < len(sources) else None
                if source and source[0] == "link":
                    links[key] = (source[1], source[2], dest["id"], tslot)
                    slot["link"] = key
                else:
                    slot["link"] = None
                    if source:
                        dest.setdefault("__overrides", {})[slot.get("name")] = source[1]
            else:
                links[key] = (f"{iid}:{origin}", oslot, dest["id"], tslot)
                slot["link"] = key
    for lid in consumed:
        links.pop(lid, None)
    instance_ids = {str(n.get("id")) for n in expanded}
    for lid, (origin, oslot, target, tslot) in list(links.items()):
        if origin in instance_ids:
            if (origin, oslot) not in outputs:
                raise ConversionError(f"Subgraph output {origin}.{oslot} is not connected inside the subgraph")
            links[lid] = (*outputs[(origin, oslot)], target, tslot)
    return flat, links


# LoRA loaders that are often left bypassed on the PC, so the phone can offer to switch them on.
BYPASSABLE_LORAS = {"LoraLoader", "LoraLoaderModelOnly", "Lora Loader", "Load Lora", "WASPowerLoraLoader",
                    "Power Lora Loader (rgthree)", "Lora Loader (LoraManager)"}
PASS_THROUGH = {"MODEL": "model", "CLIP": "clip"}


def _pass_through(node):
    """{output slot: input field} a bypassed LoRA loader passes along, or None when it is more than a plain link in the
    model chain (settings wired from elsewhere, other outputs in use)."""
    linked = {i.get("name") for i in node.get("inputs") or [] if i.get("link") is not None}
    if "model" not in linked or not linked <= set(PASS_THROUGH.values()):
        return None
    slots = {str(slot): PASS_THROUGH.get(out.get("type")) for slot, out in enumerate(node.get("outputs") or []) if out.get("links")}
    return slots if slots and set(slots.values()) <= linked else None


def drop_bypassed(graph):
    """Remove the LoRA loaders still marked as bypassed, wiring their inputs to whatever reads them. In place."""
    for node_id in [k for k, n in graph.items() if (n.get("_meta") or {}).get("bypassed")]:
        node = graph.pop(node_id)
        for other in graph.values():
            for field, value in other["inputs"].items():
                if isinstance(value, list) and len(value) == 2 and value[0] == node_id:
                    other["inputs"][field] = list(node["inputs"][node["_meta"]["bypassed"][str(value[1])]])
    return graph


def convert_ui(data, object_info, bypassed_loras=False):
    """Convert a UI graph to API format. With `bypassed_loras`, bypassed LoRA loaders stay in the graph marked
    `_meta.bypassed`; `drop_bypassed` must remove the ones nobody switched on before the graph is used."""
    if bypassed_loras:
        try:
            return _convert(data, object_info, True)
        except ConversionError:
            pass  # a bypassed node must never be what stops a workflow from running
    return _convert(data, object_info, False)


def _convert(data, object_info, bypassed_loras):
    if not isinstance(data.get("nodes"), list):
        return copy.deepcopy(data)
    data, _ = bind_prompt(data)
    nodes, links = _flatten(data)
    by_id = {str(n.get("id")): n for n in nodes}
    kept = {str(n["id"]): slots for n in nodes if bypassed_loras and n.get("mode") == 4 and n.get("type") in BYPASSABLE_LORAS
            and n["type"] in object_info and (slots := _pass_through(n))}

    def resolve(origin, slot, dtype, field):
        # Follow bypassed (mode 4) nodes the way ComfyUI does: pass through the
        # same-index input if its type matches, else the first input of that type.
        for _ in range(len(nodes) + 1):
            source = by_id.get(origin)
            if source is None:
                return origin, slot
            if source.get("type") == "Reroute":
                inputs = source.get("inputs", [])
                if inputs and inputs[0].get("link") is not None:
                    entry = links.get(inputs[0]["link"])
                    if entry:
                        origin, slot = entry[0], entry[1]
                        continue
                raise ConversionError(f"Reroute node {origin} is unconnected")
            if source.get("mode", 0) == 0 or origin in kept:
                return origin, slot
            if source.get("mode") == 2:
                return None  # ComfyUI drops inputs fed by muted nodes; required ones then fail below
            if source.get("mode") != 4:
                raise ConversionError(f"Unsupported mode {source.get('mode')!r} on node {origin}")
            candidates = [i for i in source.get("inputs", []) if i.get("link") is not None and i.get("type") == dtype]
            same = source.get("inputs", [])[slot] if slot < len(source.get("inputs", [])) else None
            chosen = same if same in candidates else candidates[0] if candidates else None
            if chosen is None:
                raise ConversionError(f"Bypassed node {origin} has no {dtype} input to pass through")
            entry = links.get(chosen["link"])
            if not entry:
                raise ConversionError(f"Broken link on {origin}.{chosen.get('name')}")
            origin, slot = entry[0], entry[1]
        raise ConversionError("Bypass chain does not terminate")

    result = {}
    edges = []
    for node in nodes:
        kind = node.get("type")
        if node.get("mode", 0) in (2, 4) and str(node.get("id")) not in kept:
            continue
        if kind in VIRTUAL_NODES:
            # Canvas-only nodes must not be used as active graph dependencies.
            if kind != "Reroute" and any(str(node.get("id")) == origin for origin, _, _, _ in links.values()):
                raise ConversionError(f"Connected canvas-only node {kind!r} requires manual conversion")
            continue
        if kind not in object_info:
            raise ConversionError(f"Unsupported node or unexpanded subgraph: {kind}")
        spec = object_info[kind].get("input", {})
        fields = {**spec.get("required", {}), **spec.get("optional", {})}
        inputs = {}
        dropped, linked = set(), set()
        display_only = False
        widget_values = node.get("widgets_values", [])
        required = list(spec.get("required", {}))
        if isinstance(widget_values, dict):
            widget_map = widget_values
        elif isinstance(widget_values, list):
            # Never drop or shift slots to make values fit.
            widget_inputs = {
                item.get("name")
                for item in node.get("inputs", [])
                if isinstance(item, dict) and item.get("widget") and item.get("name")
            }
            widget_map, dynamic_fields, dynamic_required, leftover = _map_widgets(fields, widget_values, widget_inputs)
            frontend, unmapped = _frontend_widgets(kind, fields, leftover)
            if any(v not in ("", [], {}, None) for v in unmapped):
                raise ConversionError(f"{kind} (node {node['id']}): {len(unmapped)} saved setting(s) the app can't map; this node needs support in the app")
            widget_map.update(frontend)
            fields = {**{k: ["*", {}] for k in frontend}, **fields, **dynamic_fields}
            required += dynamic_required
        else:
            widget_map = {}
        for item in node.get("inputs", []):
            field = item.get("name")
            lid = item.get("link")
            if lid is not None:
                entry = links.get(lid)
                if not entry or entry[2] != str(node["id"]):
                    raise ConversionError(f"Broken link on {node['id']}.{field}")
                source = resolve(entry[0], entry[1], item.get("type"), field)
                if source is None:
                    dropped.add(field)
                    continue
                inputs[field] = list(source)
                linked.add(field)
                edges.append(inputs[field][0])
        for field, value in node.get("__overrides", {}).items():
            definition = fields.get(field)
            # Sub-widgets were read for the saved option; a different one from outside can't be mapped.
            if isinstance(definition, list) and definition and definition[0] == DYNAMIC_COMBO and value != widget_map.get(field):
                raise ConversionError(f"{kind}.{field}: option set from outside the subgraph requires manual conversion")
            inputs.setdefault(field, value)
        for field in fields:
            if field not in inputs and field not in dropped and field in widget_map:
                inputs[field] = widget_map[field]
        for field in required:
            definition = fields.get(field)
            if isinstance(definition, list) and definition and definition[0] == AUTOGROW:
                template = definition[1].get("template", {}) if len(definition) > 1 and isinstance(definition[1], dict) else {}
                if sum(1 for k in inputs if k.startswith(field + ".")) < template.get("min", 0):
                    raise ConversionError(f"{kind}.{field}: needs at least {template.get('min')} connected inputs")
                continue
            if field in dropped:
                raise ConversionError(f"{kind}.{field}: required input comes from a muted node")
            if field not in inputs and isinstance(definition, list) and len(definition) > 1 and isinstance(definition[1], dict) and "default" in definition[1]:
                inputs[field] = definition[1]["default"]
            # A required socketless display widget (e.g. ImageCompare.compare_view) can't be supplied
            # from the API; drop the preview node. Anything depending on it fails the dangling-link check.
            if field not in inputs and isinstance(definition, list) and len(definition) > 1 and isinstance(definition[1], dict) and definition[1].get("socketless"):
                display_only = True
                continue
            if field not in inputs:
                raise ConversionError(f"Missing required value for {kind}.{field}")
        # Reject values which are provably incompatible with ComfyUI schema.
        for field, value in inputs.items():
            definition = fields.get(field)
            if not isinstance(definition, list) or not definition or isinstance(value, list):
                continue
            dtype = definition[0]
            choices = _enum_options(definition)
            if kind == "LoadImage" and field == "image":
                continue  # filled with an uploaded file at job time; see image_inputs()
            if choices is not None:
                value = inputs[field] = _resolve_choice(value, choices)
                # A switched-off row of a Power LoRA loader never loads its file, so a deleted one is fine.
                if value not in choices and str(node["id"]) not in kept and inputs.get(f"{field}_enabled") is not False and (choices or not (kind.startswith("Ollama") and field == "model")):
                    raise ConversionError(f"{kind}.{field}: saved value {value!r} is not available in ComfyUI")
            if dtype == "INT" and (isinstance(value, bool) or not isinstance(value, int)):
                raise ConversionError(f"{kind}.{field}: expected integer, got {value!r}")
            if dtype == "FLOAT" and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ConversionError(f"{kind}.{field}: expected number, got {value!r}")
        if display_only:
            continue
        # A bare list means a link to ComfyUI; list widget values are sent wrapped, as its frontend does.
        for field, value in inputs.items():
            if isinstance(value, list) and field not in linked:
                inputs[field] = {"__value__": value}
        result[str(node["id"])] = {"class_type": kind, "inputs": inputs}
        # As ComfyUI's own frontend sends it; the phone groups a node's settings under this title.
        if isinstance(node.get("title"), str) and node["title"].strip():
            result[str(node["id"])]["_meta"] = {"title": node["title"].strip()[:120]}
        if str(node["id"]) in kept:
            result[str(node["id"])].setdefault("_meta", {})["bypassed"] = kept[str(node["id"])]
    if not result:
        raise ConversionError("No executable nodes")
    # Never submit dangling connections.
    if any(origin not in result for origin in edges):
        raise ConversionError("Link references a skipped or missing node")
    # A bypassed loader in a branch that is itself switched off feeds nothing, so there is nothing to offer.
    while unused := [k for k in kept if k in result and not any(
            isinstance(v, list) and v[0] == k for n in result.values() for v in n["inputs"].values())]:
        for node_id in unused:
            del result[node_id]
    return result


TEXT_BOXES = ("PrimitiveString", "PrimitiveStringMultiline")
# Titles of text boxes that add to a prompt rather than being it (auto-caption workflows join these onto the caption).
ADDITION_WORDS = ("negative", "prefix", "trigger", "add to", "addition", "optional", "extra")


def _title(node):
    """A node's title, or its type and number (as ComfyUI's node ID badge shows it) when untitled."""
    return str(node.get("title") or f"{node.get('type')} #{node.get('id')}")


def _link_types(raw):
    """{link id: socket type} for a UI links array."""
    types = {}
    for link in raw or []:
        if isinstance(link, list) and len(link) >= 6:
            types[link[0]] = link[5]
        elif isinstance(link, dict) and "id" in link:
            types[link["id"]] = link.get("type")
    return types


def _joined_with_caption(node, data):
    """True when this text box's text is combined with text read from a photo (a caption) on its way to the model.

    Only text (STRING) links are followed, so a prompt fed to an image-editing encoder that also takes the photo
    is still the prompt.
    """
    links, types = _parse_links(data.get("links")), _link_types(data.get("links"))
    by_id = {str(n.get("id")): n for n in data["nodes"]}
    text_in, text_out = {}, {}
    for lid, (origin, _, target, _) in links.items():
        if types.get(lid) == "STRING":
            text_in.setdefault(target, []).append(origin)
            text_out.setdefault(origin, []).append(target)

    def reads_photo(n):
        return any(i.get("type") == "IMAGE" and i.get("link") is not None for i in n.get("inputs") or [])

    start = str(node.get("id"))
    downstream, stack = set(), list(text_out.get(start, []))
    while stack and len(downstream) < 200:
        cur = stack.pop()
        if cur not in downstream:
            downstream.add(cur)
            stack += text_out.get(cur, [])
    path = downstream | {start}
    for joint in downstream:
        seen, stack = set(path), [o for o in text_in.get(joint, []) if o not in path]
        while stack and len(seen) < 400:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            if cur in by_id and reads_photo(by_id[cur]):
                return True
            stack += text_in.get(cur, [])
    return False


def prompt_binding(data):
    """Where a typed prompt goes in a UI graph.

    Returns {"targets": [(node, widgets_values index)], "how": str, "notes": [str]}. A node titled `📱 Prompt`
    wins outright. Otherwise: an unlinked positive CLIPTextEncode, a text box titled "…prompt…", or a subgraph
    input named prompt. A linked text input is never a target, and neither is a text box that is joined onto a
    photo caption or titled as a negative/prefix/trigger/optional addition.
    """
    defs = {s["id"]: s for s in (data.get("definitions") or {}).get("subgraphs", []) if isinstance(s, dict) and "id" in s}
    active = [n for n in data["nodes"] if isinstance(n, dict) and n.get("mode", 0) == 0]
    notes = []
    marked = [n for n in active if marker_role(n.get("title")) == "prompt"]
    if marked:
        if len(marked) > 1:
            raise ConversionError(f"More than one node is titled '{MARKER_LABELS['prompt']}': "
                                  + ", ".join(str(n.get("id")) for n in marked))
        node = marked[0]
        field = "text" if node.get("type") == "CLIPTextEncode" else "value" if node.get("type") in TEXT_BOXES else None
        if field is None:
            raise ConversionError(f"'{MARKER_LABELS['prompt']}' must be a text box or CLIP Text Encode node, not {node.get('type')}")
        if any(i.get("name") == field and i.get("link") is not None for i in node.get("inputs") or []):
            raise ConversionError(f"'{MARKER_LABELS['prompt']}' (node {node.get('id')}) has its text linked from another node")
        if not isinstance(node.get("widgets_values"), list):
            raise ConversionError(f"'{MARKER_LABELS['prompt']}' (node {node.get('id')}) has no saved text")
        return {"targets": [(node, 0)], "how": "marker", "notes": notes}

    targets, how = [], "none"
    for node in active:
        if not isinstance(node.get("widgets_values"), list):
            continue
        mark = marker_role(node.get("title"))
        if mark in ("negative", "hide"):
            continue
        linked = {i.get("name") for i in node.get("inputs", []) if i.get("link") is not None}
        title = str(node.get("title") or "").lower()
        if node.get("type") == "CLIPTextEncode" and "text" not in linked:
            if "negative" not in title and "neg prompt" not in title:
                targets.append((node, 0))
        elif node.get("type") in TEXT_BOXES and "value" not in linked and "prompt" in title:
            if any(w in title for w in ADDITION_WORDS):
                notes.append(f"'{_title(node)}' is an optional addition, shown with the workflow's settings")
            elif _joined_with_caption(node, data):
                notes.append(f"'{_title(node)}' is joined onto the photo caption, so it is an optional setting, not the prompt")
            else:
                targets.append((node, 0))
        elif node.get("type") in defs:
            widget_inputs = [i for i in defs[node["type"]].get("inputs", []) if i.get("type") in WIDGET_TYPES]
            for index, sgi in enumerate(widget_inputs):
                names = {str(sgi.get("name", "")).lower(), str(sgi.get("label", "")).lower()}
                if sgi.get("type") == "STRING" and sgi.get("name") not in linked and names & {"prompt", "positive_prompt"}:
                    targets.append((node, index))
    if targets:
        how = "title"
    if len(targets) > 1:
        links_raw = _parse_links(data.get("links"))
        nodes_by_id = {str(n.get("id")): n for n in data["nodes"]}
        positive_targets = []
        for cand_node, index in targets:
            nid = str(cand_node.get("id"))
            target_socket_names = set()
            for origin_id, origin_slot, target_id, target_slot in links_raw.values():
                if origin_id == nid:
                    downstream_node = nodes_by_id.get(target_id)
                    if downstream_node:
                        inputs = downstream_node.get("inputs") or []
                        if target_slot < len(inputs):
                            target_socket_names.add(str(inputs[target_slot].get("name", "")).lower())
            if "positive" in target_socket_names and "negative" not in target_socket_names:
                positive_targets.append((cand_node, index))
        if len(positive_targets) == 1:
            return {"targets": positive_targets, "how": "positive", "notes": notes}
    return {"targets": targets, "how": how, "notes": notes}


def _prompt_targets(data):
    return prompt_binding(data)["targets"]


def bind_prompt(data):
    """Return a copy of a UI graph with `{{prompt}}` in its single prompt field, and whether it takes one.

    Graphs with no prompt field (e.g. auto-caption workflows) are valid and take no prompt.
    """
    data = copy.deepcopy(data)
    if "{{prompt}}" in json.dumps(data):
        return data, True
    targets = _prompt_targets(data)
    if len(targets) > 1:
        names = ", ".join(f"'{_title(node)}'" for node, _ in targets)
        raise ConversionError(f"Several nodes could be the prompt ({names}); title the right one "
                              f"'{MARKER_LABELS['prompt']}' in ComfyUI")
    if not targets:
        return data, False
    node, index = targets[0]
    if index >= len(node["widgets_values"]):
        raise ConversionError(f"Prompt field on node {node.get('id')} has no saved value slot")
    node["widgets_values"][index] = "{{prompt}}"
    return data, True


def image_inputs(graph):
    """LoadImage nodes a job must fill with uploaded files, in node order."""
    def order(key):
        return [int(p) if p.isdigit() else p for p in key.split(":")]
    return sorted((k for k, n in graph.items() if n.get("class_type") == "LoadImage"), key=order)
