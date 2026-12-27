import unittest

from app.workflow_controls import ControlError, apply_controls, find_controls

CKPTS = ["SDXL/a.safetensors", "SD15/b.safetensors"]
LORAS = ["SDXL/detail.safetensors", "SDXL/style.safetensors"]
STEPS = ["INT", {"min": 1, "max": 100}]
INFO = {
    "CheckpointLoaderSimple": {"output": ["MODEL", "CLIP", "VAE"], "input": {"required": {"ckpt_name": [CKPTS]}}},
    "UNETLoader": {"output": ["MODEL"], "input": {"required": {"unet_name": [["flux.safetensors"]]}}},
    "LoraLoaderModelOnly": {"output": ["MODEL"], "input": {"required": {"model": ["MODEL"], "lora_name": [LORAS]}}},
    "UnetLoaderGGUF": {"output": ["MODEL"], "input": {"required": {"unet_name": [["qwen-Q8.gguf", "flux-Q4.gguf"]]}}},
    "WrapperModelLoader": {"output": ["WRAPMODEL"], "input": {"required": {
        "model": [["wan/high.safetensors", "wan/low.safetensors"]], "base_precision": [["fp16", "bf16"]]}}},
    "Checkpoint Selector": {"output": ["*"], "input": {"required": {"name": [CKPTS]}}},
    "LTXVAudioVAELoader": {"output": ["VAE"], "input": {"required": {"ckpt_name": [CKPTS]}}},
    "RIFE VFI": {"output": ["IMAGE"], "input": {"required": {"ckpt_name": [["rife47.pth"]]}}},
    "UpscaleModelLoader": {"output": ["UPSCALE_MODEL"], "input": {"required": {"model_name": [["4x.pth"]]}}},
    "PatchedModel": {"output": ["MODEL"], "input": {"required": {"model": ["MODEL"], "patch_model": [["p.safetensors"]]}}},
    "LlamaSwapConnection": {"category": "llama-swap", "output": ["LLAMASWAP_CONNECTION"], "input": {"required": {
        "url": ["STRING", {}], "model": ["COMBO", {"options": ["joycaption", "qwen3-vl"]}], "api_key": ["STRING", {}]}}},
    "OllamaConnectivityV2": {"category": "Ollama", "output": ["OLLAMA_CONNECTIVITY"], "input": {"required": {
        "url": ["STRING", {}], "model": [[], {}], "keep_alive": ["INT", {"min": -1, "max": 120}]}}},
    "LLMDownloader": {"category": "LLM", "output": ["LLM"], "input": {"required": {"model": ["STRING", {}]}}},
    "CLIPLoader": {"output": ["CLIP"], "input": {"required": {"clip_name": [["qwen3vl.safetensors", "t5.safetensors"]]}}},
    "TextGenerate": {"output": ["STRING"], "input": {"required": {"clip": ["CLIP"]}}},
    "CLIPTextEncode": {"output": ["CONDITIONING"], "input": {"required": {"clip": ["CLIP"], "text": ["STRING", {"multiline": True}]}}},
    "KSampler (Pack)": {"output": ["LATENT"], "input": {"required": {"model": ["MODEL"], "steps": STEPS, "cfg": ["FLOAT", {}], "tile": ["INT", {}]}}},
    "PrimitiveInt": {"output": ["INT"], "input": {"required": {"value": ["INT", {}]}}},
    "FaceDetailer": {"output": ["IMAGE"], "input": {"required": {"steps": STEPS}}},
    "LoRA Stack": {"output": ["LORA_STACK"], "input": {"required": {"lora_1": [["None", *LORAS]], "weight_1": ["FLOAT", {}], "count": ["INT", {}]}}},
}


def node(cls, title=None, **inputs):
    return {"class_type": cls, "inputs": inputs, **({"_meta": {"title": title}} if title else {})}


def roles(graph):
    return {(g["node"], f["name"]): f.get("role") for g in find_controls(graph, INFO)["settings"] for f in g["fields"]}


class LoaderTests(unittest.TestCase):
    def test_custom_loader_is_a_full_model_picker_that_takes_loras(self):
        g = {"1": node("UnetLoaderGGUF", "Main", unet_name="qwen-Q8.gguf"), "2": node("KSampler (Pack)", model=["1", 0], steps=20, cfg=7.0)}
        found = find_controls(g, INFO)
        self.assertEqual([("1", "unet_name", "Main")], [(m["node"], m["field"], m["title"]) for m in found["models"]])
        self.assertTrue(found["can_add_lora"])
        apply_controls(g, INFO, {"1": "flux-Q4.gguf"}, {}, [{"name": LORAS[0], "strength": 1}])
        self.assertEqual("flux-Q4.gguf", g["1"]["inputs"]["unet_name"])
        self.assertEqual(["mobile_lora_1", 0], g["2"]["inputs"]["model"])

    def test_other_model_files_are_not_image_models(self):
        g = {"1": node("LTXVAudioVAELoader", ckpt_name=CKPTS[0]), "2": node("RIFE VFI", ckpt_name="rife47.pth"),
             "3": node("UpscaleModelLoader", model_name="4x.pth"), "4": node("PatchedModel", model=["9", 0], patch_model="p.safetensors")}
        self.assertEqual([], find_controls(g, INFO)["models"])
        self.assertNotIn("image_model", [r for k, r in roles(g).items() if k[0] != "4"])

    def test_loaders_without_a_plain_model_output_get_a_role(self):
        g = {"1": node("WrapperModelLoader", model="wan/high.safetensors", base_precision="fp16"), "2": node("Checkpoint Selector", name=CKPTS[0])}
        self.assertEqual({("1", "model"): "image_model", ("1", "base_precision"): None, ("2", "name"): "image_model"}, roles(g))
        self.assertEqual("SDXL", find_controls(g, INFO)["families"][CKPTS[0]])


class LlmTests(unittest.TestCase):
    def test_connection_node_model(self):
        g = {"1": node("LlamaSwapConnection", url="http://x", model="joycaption", api_key="k")}
        self.assertEqual({("1", "model"): "llm_model"}, roles(g))
        apply_controls(g, INFO, {}, {}, [], settings={"1": {"model": "qwen3-vl"}})
        self.assertEqual("qwen3-vl", g["1"]["inputs"]["model"])

    def test_model_list_filled_in_the_browser_is_typed(self):
        def graph():
            return {"1": node("OllamaConnectivityV2", url="http://x", model="llava:7b", keep_alive=5)}
        self.assertEqual("llm_model", roles(graph())[("1", "model")])
        g = graph()
        apply_controls(g, INFO, {}, {}, [], settings={"1": {"model": "hf.co/org/qwen3-vl:Q8_0"}})
        self.assertEqual("hf.co/org/qwen3-vl:Q8_0", g["1"]["inputs"]["model"])
        for bad in ("", "../x", "/etc/passwd", "http://evil/x", "a\nb", 5):
            with self.subTest(bad=bad), self.assertRaises(ControlError):
                apply_controls(graph(), INFO, {}, {}, [], settings={"1": {"model": bad}})

    def test_free_text_model_without_a_server_is_not_offered(self):
        self.assertEqual({}, roles({"1": node("LLMDownloader", model="org/repo")}))

    def test_text_encoder_used_only_to_write_text(self):
        g = {"1": node("CLIPLoader", clip_name="qwen3vl.safetensors"), "2": node("TextGenerate", clip=["1", 0])}
        self.assertEqual("llm_model", roles(g)[("1", "clip_name")])
        g["3"] = node("CLIPTextEncode", clip=["1", 0], text="x")
        self.assertIsNone(roles(g)[("1", "clip_name")])


class SamplerAndLoraTests(unittest.TestCase):
    def test_sampler_values(self):
        g = {"1": node("PrimitiveInt", "Steps", value=20), "2": node("KSampler (Pack)", steps=["1", 0], cfg=7.0, tile=1),
             "3": node("FaceDetailer", steps=20)}
        self.assertEqual({("1", "value"): "sampling", ("2", "cfg"): "sampling", ("2", "tile"): None, ("3", "steps"): None}, roles(g))

    def test_lora_stack(self):
        g = {"1": node("LoRA Stack", lora_1=LORAS[0], weight_1=1.0, count=1)}
        self.assertEqual({("1", "lora_1"): "lora", ("1", "weight_1"): "lora", ("1", "count"): None}, roles(g))
