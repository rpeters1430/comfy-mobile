"""`📱` role titles, structure-based prompt detection and the phone's "how the app reads this workflow" list."""
import unittest

from app.workflow_controls import apply_controls, find_controls
from app.workflow_conversion import ConversionError, bind_prompt, prompt_binding
from app.workflow_markers import role
from app import node_settings, workflow_reading

TEXT = {"input": {"required": {"value": ["STRING", {"multiline": True}]}}}
INFO = {
    "PrimitiveStringMultiline": TEXT, "PrimitiveString": TEXT,
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True}], "clip": ["CLIP", {}]}}},
    "KSampler": {"input": {"required": {"steps": ["INT", {"min": 1, "max": 150}]}}},
    "Upscaler": {"input": {"required": {"scale": ["FLOAT", {"min": 1, "max": 4}]}}},
}


def box(node_id, title, text="", **extra):
    return {"id": node_id, "type": "PrimitiveStringMultiline", "title": title, "mode": 0,
            "inputs": [{"name": "value", "type": "STRING", "link": None}], "widgets_values": [text], **extra}


def caption_graph(title):
    """Photo → captioner, joined with a text box by a concat node, then encoded."""
    return {"nodes": [
        {"id": 1, "type": "LoadImage", "inputs": [], "widgets_values": ["x.png", "image"]},
        {"id": 2, "type": "Captioner", "widgets_values": [],
         "inputs": [{"name": "images", "type": "IMAGE", "link": 10}]},
        box(3, title),
        {"id": 4, "type": "StringConcatenate", "widgets_values": ["", "", ","],
         "inputs": [{"name": "string_a", "type": "STRING", "link": 11}, {"name": "string_b", "type": "STRING", "link": 12}]},
        {"id": 5, "type": "CLIPTextEncode", "widgets_values": [""],
         "inputs": [{"name": "text", "type": "STRING", "link": 13}]},
    ], "links": [[10, 1, 0, 2, 0, "IMAGE"], [11, 2, 0, 4, 0, "STRING"], [12, 3, 0, 4, 1, "STRING"],
                 [13, 4, 0, 5, 1, "STRING"]]}


class MarkerTests(unittest.TestCase):
    def test_role_needs_the_exact_word(self):
        self.assertEqual(role("📱 Prompt"), "prompt")
        self.assertEqual(role(" 📱  negative  prompt "), "negative")
        self.assertEqual(role("📱 Hide"), "hide")
        self.assertIsNone(role("📱 Prompt style"))  # still just a pinned setting
        self.assertIsNone(role("Prompt"))

    def test_marked_prompt_wins_over_guesses(self):
        graph = {"nodes": [box(1, "Prompt", "a"), box(2, "📱 Prompt", "b"),
                           {"id": 3, "type": "CLIPTextEncode", "title": "Positive", "inputs": [], "widgets_values": ["c"]}]}
        data, takes = bind_prompt(graph)
        self.assertTrue(takes)
        self.assertEqual([n["widgets_values"][0] for n in data["nodes"]], ["a", "{{prompt}}", "c"])
        self.assertEqual(prompt_binding(graph)["how"], "marker")

    def test_marked_prompt_must_be_a_free_text_box(self):
        linked = box(1, "📱 Prompt", inputs=[{"name": "value", "type": "STRING", "link": 5}])
        with self.assertRaisesRegex(ConversionError, "linked"):
            bind_prompt({"nodes": [linked]})
        with self.assertRaisesRegex(ConversionError, "More than one"):
            bind_prompt({"nodes": [box(1, "📱 Prompt"), box(2, "📱 prompt")]})

    def test_marked_negative_and_hidden_are_not_the_prompt(self):
        graph = {"nodes": [box(1, "📱 Negative"), box(2, "📱 Hide"), box(3, "Your prompt")]}
        self.assertEqual([n["id"] for n, _ in prompt_binding(graph)["targets"]], [3])

    def test_ambiguity_names_the_nodes_and_the_fix(self):
        with self.assertRaisesRegex(ConversionError, "'Prompt A', 'Prompt B'.*📱 Prompt"):
            bind_prompt({"nodes": [box(1, "Prompt A"), box(2, "Prompt B")]})


class StructureTests(unittest.TestCase):
    def test_text_joined_onto_a_caption_is_not_the_prompt_whatever_its_title(self):
        binding = prompt_binding(caption_graph("My prompt"))
        self.assertEqual(binding["targets"], [])
        self.assertIn("joined onto the photo caption", binding["notes"][0])

    def test_text_joined_with_other_text_is_still_the_prompt(self):
        graph = caption_graph("My prompt")
        graph["nodes"][1]["inputs"][0]["link"] = None  # the captioner no longer reads the photo
        self.assertEqual([n["id"] for n, _ in prompt_binding(graph)["targets"]], [3])

    def test_prompt_fed_to_an_encoder_that_also_takes_the_photo_is_the_prompt(self):
        graph = {"nodes": [
            {"id": 1, "type": "LoadImage", "inputs": [], "widgets_values": ["x.png", "image"]},
            box(2, "Edit prompt"),
            {"id": 3, "type": "TextEncodeEdit", "widgets_values": [],
             "inputs": [{"name": "image", "type": "IMAGE", "link": 10}, {"name": "prompt", "type": "STRING", "link": 11}]},
        ], "links": [[10, 1, 0, 3, 0, "IMAGE"], [11, 2, 0, 3, 1, "STRING"]]}
        self.assertEqual([n["id"] for n, _ in prompt_binding(graph)["targets"]], [2])


class NegativeTests(unittest.TestCase):
    def test_negative_from_a_linked_text_box_is_editable(self):
        graph = {
            "2": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": "blurry"}, "_meta": {"title": "Neg text"}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ["2", 0]}},
            "4": {"class_type": "KSampler", "inputs": {"negative": ["3", 0], "steps": 20}},
        }
        found = find_controls(graph, INFO)
        self.assertEqual((found["negative_prompt"]["node"], found["negative_prompt"]["field"]), ("2", "value"))
        self.assertNotIn("2", [g["node"] for g in found["settings"]])
        apply_controls(graph, INFO, {}, {}, [], negative_prompt="ugly")
        self.assertEqual(graph["2"]["inputs"]["value"], "ugly")

    def test_marked_negative_wins_when_samplers_disagree(self):
        graph = {
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "a"}, "_meta": {"title": "📱 Negative"}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "b"}},
            "4": {"class_type": "KSampler", "inputs": {"negative": ["2", 0]}},
            "5": {"class_type": "KSampler", "inputs": {"negative": ["3", 0]}},
        }
        found = find_controls(graph, INFO)
        self.assertEqual(found["negative_prompt"]["node"], "2")
        self.assertEqual(found["negative_prompt"]["how"], "marker")


class HideTests(unittest.TestCase):
    def test_hidden_node_settings_stay_off_the_phone(self):
        graph = {"1": {"class_type": "Upscaler", "inputs": {"scale": 2.0}, "_meta": {"title": "📱 Hide"}},
                 "2": {"class_type": "Upscaler", "inputs": {"scale": 2.0}, "_meta": {"title": "📱 Upscale"}}}
        groups = node_settings.find(graph, INFO, set())
        self.assertEqual([(g["node"], g["title"], g["pinned"]) for g in groups], [("2", "Upscale", True)])


class ReadingTests(unittest.TestCase):
    def test_auto_caption_workflow_is_explained(self):
        ui = caption_graph("Add to prompt (optional)")
        graph = {"1": {"class_type": "LoadImage", "inputs": {"image": "x.png"}, "_meta": {"title": "Input image"}}}
        controls = {"captions": [], "samplers": [], "models": [], "loras": [], "settings": []}
        lines = workflow_reading.describe(ui, graph, controls, INFO)
        text = " | ".join(f"{l['label']}: {l['text']}" for l in lines)
        self.assertIn("No typed prompt: the workflow writes its own from the photo", text)
        self.assertIn("'Add to prompt (optional)' is an optional addition", text)
        self.assertIn("Takes 1 photo from the phone: 'Input image'", text)
        self.assertFalse([l for l in lines if l["level"] in ("warn", "error")])

    def test_guessed_prompt_suggests_the_marker(self):
        ui = {"nodes": [box(1, "Your prompt")]}
        lines = workflow_reading.describe(ui, {}, {"samplers": []}, INFO)
        self.assertIn("(guessed)", lines[0]["text"])
        self.assertIn("📱 Prompt", lines[0]["text"])

    def test_hints_explain_how_to_fix_errors(self):
        hints = workflow_reading.hints(["Missing ComfyUI node type: Foo", "Missing ComfyUI node type: Bar",
                                        "Bypassed or muted subgraph 'X' requires manual conversion"])
        self.assertEqual(len(hints), 2)
        self.assertIn("custom node", hints[0])
        self.assertIn("Un-bypass", hints[1])


if __name__ == "__main__":
    unittest.main()
