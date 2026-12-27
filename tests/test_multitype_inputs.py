"""Loaders from WAS Node Suite v3, LoRA Manager and rgthree, with the schemas their source declares."""
import copy
import unittest

from app.settings_check import _chain
from app.workflow_controls import apply_controls, find_controls, run_details
from app.workflow_conversion import convert_ui, normalize_object_info
from app.workflow_reading import describe

CKPTS = ["SDXL/a.safetensors", "SDXL/b.safetensors"]
LORAS = ["SDXL/detail.safetensors", "SDXL/style.safetensors"]
WEIGHT = ["FLOAT,NUMBER,ARRAY", {"widgetType": "FLOAT", "default": 1.0, "min": -10.0, "max": 10.0}]


def rows(count):
    out = {}
    for i in range(1, count + 1):
        out[f"lora_{i}_enabled"] = ["BOOLEAN", {"default": True, "socketless": True}]
        out[f"lora_{i}"] = ["COMBO,STRING", {"widgetType": "COMBO", "options": ["None", *LORAS], "default": "None"}]
        out[f"lora_{i}_weight"] = copy.deepcopy(WEIGHT)
    return out


def info():
    return normalize_object_info({
        "CheckpointLoaderSimple": {"output": ["MODEL", "CLIP", "VAE"], "input": {"required": {"ckpt_name": [CKPTS]}}},
        "LoraLoaderModelOnly": {"output": ["MODEL"], "input": {"required": {
            "model": ["MODEL"], "lora_name": [LORAS], "strength_model": ["FLOAT", {}]}}},
        "Checkpoint Loader (Simple)": {"output": ["MODEL", "CLIP", "VAE", "STRING"], "input": {"required": {
            "ckpt_name": ["COMBO,STRING", {"widgetType": "COMBO", "options": CKPTS}]}}},
        "Lora Loader": {"output": ["MODEL", "CLIP", "STRING"], "input": {"required": {
            "model": ["MODEL"], "clip": ["CLIP"], "lora_name": ["COMBO,STRING", {"widgetType": "COMBO", "options": ["None", *LORAS]}],
            "strength_model": ["FLOAT", {}], "strength_clip": ["FLOAT", {}]}}},
        "WASPowerLoraLoader": {"output": ["MODEL", "CLIP", "LORA_STACK"], "input": {"optional": {
            "model": ["MODEL"], "clip": ["CLIP"], "fuse": ["BOOLEAN", {}], "strength": copy.deepcopy(WEIGHT), **rows(4)}}},
        "Checkpoint Loader (LoraManager)": {"output": ["MODEL", "CLIP", "VAE"], "input": {"required": {
            "ckpt_name": [CKPTS, {"control_after_generate": "fixed"}], "base_model": [["Any", "SDXL 1.0"], {"default": "Any"}]}}},
        "Lora Loader (LoraManager)": {"output": ["MODEL"], "input": {"required": {"model": ["MODEL"]}}},
        "Power Lora Loader (rgthree)": {"output": ["MODEL", "CLIP"], "input": {"required": {}, "optional": {"model": ["MODEL"]}}},
        "Odd Loader": {"output": ["MODEL"], "input": {"required": {"slot": ["MODEL_PICKER", {}]}}},
        "Sampler": {"output": ["LATENT"], "input": {"required": {"model": ["MODEL"]}}},
    })


def graph(loader, *middle):
    g = {"1": loader}
    for i, node in enumerate(middle, 2):
        node["inputs"]["model"] = [str(i - 1), 0]
        g[str(i)] = node
    g["99"] = {"class_type": "Sampler", "inputs": {"model": [str(len(middle) + 1), 0]}}
    return g


def node(cls, **inputs):
    return {"class_type": cls, "inputs": inputs}


def was_ckpt():
    return node("Checkpoint Loader (Simple)", ckpt_name=CKPTS[0])


class WasTests(unittest.TestCase):
    def test_checkpoint_and_power_lora_rows_from_a_saved_workflow(self):
        ui = {"nodes": [
            {"id": 1, "type": "Checkpoint Loader (Simple)", "widgets_values": [CKPTS[0]], "outputs": [{"type": "MODEL", "links": [1]}]},
            {"id": 2, "type": "WASPowerLoraLoader", "inputs": [{"name": "model", "type": "MODEL", "link": 1}],
             "outputs": [{"type": "MODEL", "links": [2]}],
             "widgets_values": [False, 1.0, True, LORAS[0], 0.8, False, "gone.safetensors", 0.5, False, LORAS[1], 0.6, True, "None", 1.0]},
            {"id": 3, "type": "Sampler", "inputs": [{"name": "model", "type": "MODEL", "link": 2}]}],
            "links": [[1, 1, 0, 2, 0, "MODEL"], [2, 2, 0, 3, 0, "MODEL"]]}
        i = info()
        g = convert_ui(ui, i)
        found = find_controls(g, i)
        self.assertEqual([("1", CKPTS[0], CKPTS)], [(m["node"], m["value"], m["options"]) for m in found["models"]])
        self.assertEqual([("2@lora_1", LORAS[0], 0.8, True), ("2@lora_3", LORAS[1], 0.6, False)],
                         [(x["node"], x["value"], x["strength"], x.get("on", True)) for x in found["loras"]])
        self.assertTrue(found["can_add_lora"])
        self.assertNotIn("model_source", found)
        # Neither the rows shown above nor the empty one is repeated among the generic settings.
        names = {f["name"] for grp in found["settings"] for f in grp["fields"]}
        self.assertFalse({"lora_1", "lora_1_weight", "lora_3_enabled", "lora_4", "lora_4_weight"} & names)
        apply_controls(g, i, {"1": CKPTS[1]}, {"2@lora_1": {"name": LORAS[0], "strength": 0},
                                               "2@lora_3": {"name": LORAS[0], "strength": 0.4}}, [])
        inputs = g["2"]["inputs"]
        self.assertEqual(CKPTS[1], g["1"]["inputs"]["ckpt_name"])
        self.assertEqual((False, 0.8), (inputs["lora_1_enabled"], inputs["lora_1_weight"]))
        self.assertEqual((True, LORAS[0], 0.4), (inputs["lora_3_enabled"], inputs["lora_3"], inputs["lora_3_weight"]))
        self.assertEqual((CKPTS[1], [(LORAS[0], 0.4)]), _chain(g, "3"))
        self.assertEqual([0, 0.4], [x["strength"] for x in run_details(g, i)["loras"]])

    def test_single_lora_loader(self):
        g = graph(was_ckpt(), node("Lora Loader", lora_name=LORAS[0], strength_model=1.0, strength_clip=1.0))
        apply_controls(g, info(), {}, {"2": {"name": LORAS[1], "strength": 0.5}}, [])
        self.assertEqual((LORAS[1], 0.5, 0.5), tuple(g["2"]["inputs"][k] for k in ("lora_name", "strength_model", "strength_clip")))

    def test_dynamic_combo_sub_inputs_are_normalized(self):
        i = normalize_object_info({"N": {"input": {"required": {"m": ["COMFY_DYNAMICCOMBO_V3", {"options": [
            {"key": "on", "inputs": {"required": {"f": ["COMBO,STRING", {"widgetType": "COMBO", "options": ["a"]}]}}}]}],
            "socket": ["IMAGE,MASK", {}]}}}})
        fields = i["N"]["input"]["required"]
        self.assertEqual("COMBO", fields["m"][1]["options"][0]["inputs"]["required"]["f"][0])
        self.assertEqual("IMAGE,MASK", fields["socket"][0])


class OtherPackTests(unittest.TestCase):
    def test_lora_manager_checkpoint_control_values_are_skipped(self):
        for values in ([CKPTS[0], "fixed", "", "SDXL 1.0"], [CKPTS[0], "SDXL 1.0"]):
            i = info()
            g = convert_ui({"nodes": [{"id": 1, "type": "Checkpoint Loader (LoraManager)", "widgets_values": values}], "links": []}, i)
            self.assertEqual({"ckpt_name": CKPTS[0], "base_model": "SDXL 1.0"}, g["1"]["inputs"])
            self.assertEqual("1", find_controls(g, i)["models"][0]["node"])

    def test_lora_manager_entries_that_are_off_can_be_turned_on(self):
        entry = {"name": "style", "strength": 0.7, "active": False}
        g = graph(was_ckpt(), node("Lora Loader (LoraManager)", loras={"__value__": [entry]}))
        lora, = find_controls(g, info())["loras"]
        self.assertEqual((0.7, False), (lora["strength"], lora["on"]))
        self.assertEqual([], _chain(g, "99")[1])
        apply_controls(g, info(), {}, {lora["node"]: {"name": lora["value"], "strength": 0.7}}, [])
        self.assertTrue(entry["active"])

    def test_rgthree_rows(self):
        g = graph(was_ckpt(), node("Power Lora Loader (rgthree)", lora_1={"on": True, "lora": "detail.safetensors", "strength": 1, "strengthTwo": 1},
                                   lora_2={"on": True, "lora": "None", "strength": 1}))
        lora, = find_controls(g, info())["loras"]
        self.assertEqual(("2@lora_1", LORAS[0]), (lora["node"], lora["value"]))
        apply_controls(g, info(), {}, {"2@lora_1": {"name": LORAS[1], "strength": 0.5}}, [])
        self.assertEqual({"on": True, "lora": LORAS[1], "strength": 0.5, "strengthTwo": 0.5}, g["2"]["inputs"]["lora_1"])

    def test_unreadable_loader_is_named(self):
        g = graph(node("Odd Loader", slot="x"), node("Lora Loader", lora_name=LORAS[0], strength_model=1.0, strength_clip=1.0))
        found = find_controls(g, info())
        self.assertEqual("Odd Loader", found["model_source"]["class"])
        line, = [x for x in describe(None, g, found, info()) if x["label"] == "Image model"]
        self.assertIn("slot (MODEL_PICKER)", line["text"])


if __name__ == "__main__":
    unittest.main()
