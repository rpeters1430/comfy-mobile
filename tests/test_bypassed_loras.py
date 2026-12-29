"""LoRA loaders left bypassed on the PC: offered on the phone, and gone from the job unless switched on."""
import copy
import unittest

from app.workflow_controls import apply_controls, find_controls
from app.workflow_conversion import convert_ui, drop_bypassed
from app.workflow_reading import describe
from tests.test_multitype_inputs import CKPTS, LORAS, graph, info, node, was_ckpt


def schema():
    return {**info(), "LoraLoader": {"output": ["MODEL", "CLIP"], "input": {"required": {
        "model": ["MODEL"], "clip": ["CLIP"], "lora_name": [LORAS], "strength_model": ["FLOAT", {}], "strength_clip": ["FLOAT", {}]}}},
        "Encode": {"output": ["CONDITIONING"], "input": {"required": {"clip": ["CLIP"]}}}}


def link(name, lid):
    return {"name": name, "type": name.upper(), "link": lid}


def ui(*middle):
    """Checkpoint -> each (type, mode, widgets) -> Sampler and Encode."""
    nodes = [{"id": 1, "type": "CheckpointLoaderSimple", "widgets_values": [CKPTS[0]], "outputs": [
        {"type": "MODEL", "links": [10]}, {"type": "CLIP", "links": [20]}]}]
    links = []
    for i, (kind, mode, widgets) in enumerate(middle, 2):
        nodes.append({"id": i, "type": kind, "mode": mode, "title": f"L{i}", "widgets_values": widgets,
                      "inputs": [link("model", 8 + i), link("clip", 18 + i)],
                      "outputs": [{"type": "MODEL", "links": [9 + i]}, {"type": "CLIP", "links": [19 + i]}]})
        links += [[8 + i, i - 1, 0, i, 0, "MODEL"], [18 + i, i - 1, 1, i, 1, "CLIP"]]
    last = len(middle) + 1
    nodes += [{"id": 98, "type": "Encode", "inputs": [link("clip", 19 + last)]},
              {"id": 99, "type": "Sampler", "inputs": [link("model", 9 + last)]}]
    links += [[9 + last, last, 0, 99, 0, "MODEL"], [19 + last, last, 1, 98, 0, "CLIP"]]
    return {"nodes": nodes, "links": links}


class BypassedLoraTests(unittest.TestCase):
    def test_untouched_ones_convert_exactly_as_before(self):
        i = schema()
        data = ui(("LoraLoader", 4, ["None", 0.0, 0.0]), ("LoraLoader", 0, [LORAS[0], 1.0, 1.0]), ("LoraLoader", 4, ["gone.safetensors", 0.7, 0.7]))
        kept = convert_ui(data, i, bypassed_loras=True)
        self.assertEqual({"1", "2", "3", "4", "98", "99"}, set(kept))
        found = find_controls(kept, i)
        self.assertEqual([("2", True), ("3", False), ("4", True)], [(x["node"], x.get("bypassed", False)) for x in found["loras"]])
        self.assertIn("L2, L4", next(x["text"] for x in describe(None, kept, found, i) if x["label"] == "LoRAs"))
        self.assertEqual(convert_ui(data, i), drop_bypassed(kept))

    def test_switching_one_on(self):
        i = schema()
        g = convert_ui(ui(("LoraLoader", 4, ["None", 0.0, 0.0]), ("LoraLoader", 4, [LORAS[1], 0.7, 0.7])), i, bypassed_loras=True)
        apply_controls(g, i, {}, {"2": {"name": LORAS[0], "strength": 0.8}, "3": {"name": LORAS[0], "strength": 0}},
                       [{"name": LORAS[1], "strength": 0.5}])
        drop_bypassed(g)
        self.assertNotIn("3", g)
        self.assertEqual({"model": ["1", 0], "clip": ["1", 1], "lora_name": LORAS[0], "strength_model": 0.8, "strength_clip": 0.8}, g["2"]["inputs"])
        self.assertEqual(["2", 0], g["mobile_lora_1"]["inputs"]["model"])
        self.assertEqual((["mobile_lora_1", 0], ["2", 1]), (g["99"]["inputs"]["model"], g["98"]["inputs"]["clip"]))
        self.assertFalse(any("bypassed" in (n.get("_meta") or {}) for n in g.values()))

    def test_switching_on_a_row_leaves_its_neighbours_off(self):
        i = schema()
        rows = [{"on": True, "lora": name, "strength": 1} for name in LORAS]
        g = convert_ui(ui(("Power Lora Loader (rgthree)", 4, [{}, *rows])), i, bypassed_loras=True)
        self.assertEqual([False, False], [x["on"] for x in find_controls(g, i)["loras"]])
        apply_controls(g, i, {}, {"2@lora_2": {"name": LORAS[1], "strength": 0.6}}, [])
        self.assertEqual([(False, 1), (True, 0.6)], [(g["2"]["inputs"][f]["on"], g["2"]["inputs"][f]["strength"]) for f in ("lora_1", "lora_2")])

    def test_unusable_bypassed_loader_never_blocks_the_workflow(self):
        i = schema()
        data = ui(("LoraLoader", 4, [LORAS[0], "broken", 1.0]))
        self.assertEqual(convert_ui(data, i), convert_ui(data, i, bypassed_loras=True))


class ApiTests(unittest.TestCase):
    def test_offered_by_validate_and_only_queued_when_switched_on(self):
        import asyncio
        from unittest.mock import AsyncMock, patch
        import app.main as main
        i, data = schema(), ui(("LoraLoader", 4, ["None", 0.0, 0.0]))
        with (patch.object(main, "TOKEN", "t"), patch.object(main, "get_object_info", AsyncMock(return_value=i)),
              patch.object(main, "load_named_workflow", side_effect=lambda _: (copy.deepcopy(data), "a.json"))):
            result = asyncio.run(main.validate_workflow("a.json", "Bearer t"))
            self.assertTrue(result["runnable"])
            self.assertTrue(result["controls"]["loras"][0]["bypassed"])
            plain = asyncio.run(main.prepare_job(main.Job(workflow_id="a.json")))[0]
            self.assertEqual({"1", "98", "99"}, set(plain))
            on = asyncio.run(main.prepare_job(main.Job(workflow_id="a.json", loras={"2": {"name": LORAS[0], "strength": 1}},
                                                       extra_loras=[{"name": LORAS[1], "strength": 1, "target": "1"}])))[0]
            self.assertEqual((["mobile_lora_1", 0], ["2", 0]), (on["99"]["inputs"]["model"], on["mobile_lora_1"]["inputs"]["model"]))


class NoteAndTargetTests(unittest.TestCase):
    def test_empty_missing_and_linked_lora_nodes_are_explained(self):
        entry = {"name": "deleted", "strength": 1, "active": True}
        for inputs, text in (({}, "has no LoRAs in it yet"), ({"loras": {"__value__": [entry]}}, "can't find: deleted"),
                             ({"lora_stack": ["1", 0]}, "gets its LoRAs from another node")):
            g = graph(was_ckpt(), node("Lora Loader (LoraManager)", **inputs))
            note, = find_controls(g, info())["lora_notes"]
            self.assertIn(text, note["text"])
        g = graph(was_ckpt(), node("Lora Loader (LoraManager)", loras={"__value__": [{**entry, "name": "style"}]}))
        self.assertEqual([], find_controls(g, info())["lora_notes"])

    def test_loader_without_a_model_dropdown_still_takes_loras(self):
        g = graph(node("Odd Loader", slot="x"))
        self.assertEqual("1", find_controls(g, info())["lora_targets"][0]["node"])
        apply_controls(g, info(), {}, {}, [{"name": LORAS[0], "strength": 1}])
        self.assertEqual((["mobile_lora_1", 0], ["1", 0]), (g["99"]["inputs"]["model"], g["mobile_lora_1"]["inputs"]["model"]))


if __name__ == "__main__":
    unittest.main()
