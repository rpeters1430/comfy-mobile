"""What a workflow setting is for, read from ComfyUI's schema, so custom loaders and samplers land next to the
standard ones on the phone instead of in the long "Other" list.

A role only decides where a setting is shown; its value is still checked against the node's own options."""
import re

try:
    from app.workflow_conversion import _enum_options
except ImportError:  # flat imports inside the Docker image
    from workflow_conversion import _enum_options

LLM_CLASS = re.compile(r"caption|ollama|vlm|llava|florence|llama|llm|lm_?studio|lemonade|openai|qwen[\d._]*_?vl|"
                       r"text_?gen|prompt_?gen|image_?to_?prompt", re.I)
LLM_FIELD = re.compile(r"(^|_)(model|llm|vlm|gguf)(_|$)", re.I)
IMAGE_FIELD = re.compile(r"(^|_)(ckpt|checkpoint|unet|diffusion|transformer|gguf|model)(_|$)", re.I)
IMAGE_CLASS = re.compile(r"load|checkpoint|ckpt|unet|diffusion", re.I)
# Fields next to a model name that are not the model, and loaders of everything that isn't the image model.
NOT_A_NAME = re.compile(r"(^|_)(type|dtype|precision|device|mode|keep|unload|offload|quantization|attention|"
                        r"vae|clip|encoder|lora|mmproj|sampling|strength|weight)(_|$)", re.I)
SUPPORT_CLASS = re.compile(r"vae|clip|text_?encoder|upscal|control_?net|detect|\bsam(?!p)|segm|depth|rife|vfi|preproc|"
                           r"ip_?adapter|rmbg|rembg|birefnet|insight|(?<!hugging)face|pulid|audio|tagger|lora", re.I)
MODEL_FILE = re.compile(r"\.(safetensors|sft|ckpt|gguf|pth?|bin)$", re.I)
SAMPLING_FIELDS = {"steps", "cfg", "sampler_name", "scheduler", "denoise", "guidance"}
SAMPLING_CLASS = re.compile(r"sampl|scheduler|guid|sigma", re.I)
STANDARD_LOADERS = (("CheckpointLoaderSimple", "ckpt_name"), ("UNETLoader", "unet_name"))
SERVER_FIELD = re.compile(r"(^|_)(url|host)(_|$)", re.I)


def schema_inputs(object_info, class_type):
    schema = (object_info.get(class_type) or {}).get("input") or {}
    return {**(schema.get("required") or {}), **(schema.get("optional") or {})}


def _type(definition):
    return definition[0] if isinstance(definition, list) and definition else None


def options(object_info, class_type, field):
    definition = schema_inputs(object_info, class_type).get(field)
    return list(_enum_options(definition) or []) if isinstance(definition, list) and definition else []


def _partner(object_info, class_type):
    return str((object_info.get(class_type) or {}).get("category", "")).startswith("partner/")


def image_files(object_info):
    """Every checkpoint and diffusion model ComfyUI's own loaders list."""
    return {o for cls, field in STANDARD_LOADERS for o in options(object_info, cls, field) if isinstance(o, str)}


def is_llm(object_info, class_type):
    category = str((object_info.get(class_type) or {}).get("category", ""))
    return not _partner(object_info, class_type) and bool(LLM_CLASS.search(f"{class_type} {category}"))


def _is_image_field(class_type, name, value, choices, files):
    if NOT_A_NAME.search(name) or not isinstance(value, str) or not choices:
        return False
    if value in files:
        return True
    return bool(IMAGE_CLASS.search(class_type) and IMAGE_FIELD.search(name)
                and (MODEL_FILE.search(value) or any(isinstance(o, str) and MODEL_FILE.search(o) for o in choices)))


def loader_field(object_info, node, files):
    """The model-name field of a node that loads an image model, or None.

    Any node whose first output is a MODEL and that takes no MODEL in is a loader, whatever pack it comes from (GGUF,
    LoRA Manager, Efficiency…), so the phone can treat it like ComfyUI's own and chain LoRAs after it."""
    class_type, inputs = node["class_type"], node["inputs"]
    for standard, field in STANDARD_LOADERS:
        if class_type == standard:
            return field if isinstance(inputs.get(field), str) else None
    schema = schema_inputs(object_info, class_type)
    outputs = (object_info.get(class_type) or {}).get("output") or []
    if not outputs or outputs[0] != "MODEL" or any(_type(d) == "MODEL" for d in schema.values()) or _partner(object_info, class_type):
        return None
    found = [f for f in schema if _is_image_field(class_type, f, inputs.get(f), options(object_info, class_type, f), files)]
    return found[0] if len(found) == 1 else None


def _feeds(graph, node_id):
    """(class, field) of everything that reads a node's outputs."""
    return [(n["class_type"], field) for n in graph.values() for field, value in n["inputs"].items()
            if isinstance(value, list) and len(value) == 2 and value[0] == node_id]


def server_model(object_info, class_type, name):
    """Whether a free-text or empty-list field names a model on an LLM server the node connects to. Only nodes with a
    server address count: elsewhere such a text may be a download location, which the phone must not set."""
    return (is_llm(object_info, class_type) and bool(LLM_FIELD.search(name)) and not NOT_A_NAME.search(name)
            and any(SERVER_FIELD.search(f) for f in schema_inputs(object_info, class_type)))


def role(graph, object_info, node_id, name, files, loras):
    """'image_model', 'llm_model', 'lora', 'sampling' or None for one unlinked widget."""
    node = graph[node_id]
    class_type, value = node["class_type"], node["inputs"].get(name)
    if _partner(object_info, class_type):
        return None
    choices = options(object_info, class_type, name)
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if choices and isinstance(value, str):
        if "lora" in name.lower() and any(o in loras for o in choices):
            return "lora"
        if is_llm(object_info, class_type) and LLM_FIELD.search(name) and not NOT_A_NAME.search(name):
            return "llm_model"
        # A text encoder loaded only to write text (ComfyUI's TextGenerate) is the workflow's LLM.
        if name == "clip_name":
            readers = [cls for cls, _ in _feeds(graph, node_id)]
            return "llm_model" if readers and all(is_llm(object_info, cls) for cls in readers) else None
        if not SUPPORT_CLASS.search(class_type) and _is_image_field(class_type, name, value, choices, files):
            return "image_model"
    if isinstance(value, str) and not choices and server_model(object_info, class_type, name):
        return "llm_model"
    if number and re.search(r"strength|weight|(^|_)wt(_|$)", name, re.I) and "lora" in class_type.lower():
        return "lora"
    if number or choices:
        if name in SAMPLING_FIELDS and SAMPLING_CLASS.search(class_type):
            return "sampling"
        # A number or dropdown node wired into a sampler ("Steps", "CFG") is that sampler's setting.
        if not any(isinstance(v, list) for v in node["inputs"].values()):
            readers = _feeds(graph, node_id)
            if readers and len(node["inputs"]) == 1 and all(f in SAMPLING_FIELDS and SAMPLING_CLASS.search(c) for c, f in readers):
                return "sampling"
    return None
