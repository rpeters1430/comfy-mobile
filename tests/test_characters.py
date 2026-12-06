import unittest

from app import characters
from app.caption_review import apply_review, caption_graph

INFO = {
    "JoyCaptionOllamaPrompt": {"category": "text/joycaption", "output": ["STRING", "STRING", "STRING"], "input": {"required": {
        "image": ["IMAGE", {}], "character_name": ["STRING", {"default": ""}]}}},
    "Load Booru Tagger": {"output": ["TAGGER_MODEL", "TAGGER_INFO", "FLOAT", "FLOAT"], "input": {"required": {
        "model_name": ["COMBO", {"options": ["wd-vit-tagger-v3", "pixai-tagger-v1.0-fp16"]}]}}},
    "Booru Tagger": {"output": ["STRING"] * 4, "output_name": ["tags", "general_tags", "rating", "character_tags"], "input": {"required": {
        "tagger_model": ["TAGGER_MODEL", {}], "tagger_info": ["TAGGER_INFO", {}], "image": ["IMAGE", {}],
        "threshold": ["FLOAT", {"default": 0.35}], "character_threshold": ["FLOAT", {"default": 0.85}],
        "chunk_size": ["INT", {"default": 0}], "brand_new_option": ["BOOLEAN", {"default": True}]}}},
    "PreviewAny": {"output_node": True, "input": {"required": {"source": ["*", {}]}}},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}], "clip": ["CLIP", {}]}}},
    "SaveImage": {"output_node": True, "input": {"required": {"images": ["IMAGE", {}]}}},
}


def graph(name=""):
    return {"1": {"class_type": "LoadImage", "inputs": {"image": "mobile_x.png"}},
            "25": {"class_type": "JoyCaptionOllamaPrompt", "inputs": {"image": ["1", 0], "character_name": name}},
            "12": {"class_type": "CLIPTextEncode", "inputs": {"text": ["25", 0], "clip": ["7", 1]}},
            "7": {"class_type": "CheckpointLoaderSimple", "inputs": {}},
            "21": {"class_type": "SaveImage", "inputs": {"images": ["12", 0]}}}


class CharacterTests(unittest.TestCase):
    def test_tagger_names_characters_in_the_caption(self):
        g = graph()
        self.assertEqual({"supported": True, "how": "booru", "node": "25", "model": "pixai-tagger-v1.0-fp16"}, characters.support(g, INFO))
        self.assertTrue(characters.add_tagger(g, INFO))
        self.assertEqual(["mobile_tagger", 3], g["25"]["inputs"]["character_name"])
        tagger = g["mobile_tagger"]["inputs"]
        self.assertEqual((["1", 0], 0.45, True), (tagger["image"], tagger["character_threshold"], tagger["brand_new_option"]))
        characters.add_preview(g, INFO)
        self.assertEqual(["mobile_tagger", 3], g["mobile_characters"]["inputs"]["source"])

    def test_a_name_set_in_the_workflow_is_kept(self):
        for name in ("Tifa Lockhart", ["9", 0]):
            with self.subTest(name=name):
                g = graph(name)
                self.assertFalse(characters.support(g, INFO)["supported"])
                self.assertFalse(characters.add_tagger(g, INFO))
                self.assertEqual(name, g["25"]["inputs"]["character_name"])

    def test_unsupported_without_tagger_nodes(self):
        info = {k: v for k, v in INFO.items() if k != "Booru Tagger"}
        self.assertFalse(characters.support(graph(), info)["supported"])

    def test_caption_preview_keeps_tagger_and_approved_caption_drops_it(self):
        g = graph()
        characters.add_tagger(g, INFO)
        preview = caption_graph(g, INFO)
        self.assertIn("mobile_tagger", preview)
        approved = apply_review(g, INFO, "Tifa Lockhart smiling", "")
        self.assertNotIn("mobile_tagger", approved)
        characters.add_preview(approved, INFO)
        self.assertNotIn("mobile_characters", approved)


if __name__ == "__main__":
    unittest.main()


WD14_INFO = {
    "LlamaSwapGenerate": {"category": "llama-swap/VLM", "output": ["STRING", "STRING"], "input": {
        "required": {"prompt": ["STRING", {}]}, "optional": {"images": ["IMAGE", {}]}}},
    "WD14Tagger|pysssss": {"output": ["STRING"], "input": {"required": {
        "image": ["IMAGE"], "model": [["wd-v1-4-moat-tagger-v2", "wd-eva02-large-tagger-v3"], {}],
        "threshold": ["FLOAT", {"default": 0.35}], "character_threshold": ["FLOAT", {"default": 0.85}],
        "replace_underscore": ["BOOLEAN", {"default": False}], "trailing_comma": ["BOOLEAN", {"default": False}],
        "exclude_tags": ["STRING", {"default": ""}]}}},
    "CharacterPromptFromTags": {"output": ["STRING", "STRING"], "output_name": ["prompt", "character"], "input": {
        "required": {"tags": ["STRING", {"forceInput": True}], "character_weight": ["FLOAT", {"default": 1.2}],
                     "character_label": ["STRING", {"default": "video game character"}],
                     "prompt_start": ["STRING", {"default": "masterpiece"}], "prompt_end": ["STRING", {"default": ""}]}}},
    "StringConcatenate": {"output": ["STRING"], "input": {"required": {"string_a": ["STRING", {}], "string_b": ["STRING", {}], "delimiter": ["STRING", {}]}}},
    "RegexReplace": {"output": ["STRING"], "input": {"required": {"string": ["STRING", {}], "regex_pattern": ["STRING", {}], "replace": ["STRING", {}]},
                                                     "optional": {"count": ["INT", {"default": 0}]}}},
    "PreviewAny": {"output_node": True, "input": {"required": {"source": ["*", {}]}}},
    "CLIPTextEncode": {"output": ["CONDITIONING"], "input": {"required": {"text": ["STRING", {}], "clip": ["CLIP", {}]}}},
    "KSampler": {"output": ["LATENT"], "input": {"required": {"positive": ["CONDITIONING", {}]}}},
    "SaveImage": {"output_node": True, "input": {"required": {"images": ["IMAGE", {}]}}},
}


def wd14_graph():
    return {"1": {"class_type": "LoadImage", "inputs": {"image": "mobile_x.png"}},
            "3": {"class_type": "LlamaSwapGenerate", "inputs": {"prompt": "describe", "images": ["1", 0]}},
            "12": {"class_type": "CLIPTextEncode", "inputs": {"text": ["3", 0], "clip": ["7", 1]}},
            "13": {"class_type": "KSampler", "inputs": {"positive": ["12", 0]}},
            "7": {"class_type": "CheckpointLoaderSimple", "inputs": {}},
            "21": {"class_type": "SaveImage", "inputs": {"images": ["13", 0]}}}


class Wd14CharacterTests(unittest.TestCase):
    def test_names_go_in_front_of_the_prompt_text(self):
        g = wd14_graph()
        found = characters.support(g, WD14_INFO)
        self.assertEqual(("wd14", "3", "wd-eva02-large-tagger-v3"), (found["how"], found["node"], found["model"]))
        self.assertTrue(characters.add_tagger(g, WD14_INFO))
        self.assertEqual(["mobile_characters_clean", 0], g["12"]["inputs"]["text"])
        self.assertEqual({"string_a": ["mobile_character_names", 1], "string_b": ["3", 0], "delimiter": ", "},
                         g["mobile_characters_join"]["inputs"])
        self.assertEqual(["1", 0], g["mobile_tagger"]["inputs"]["image"])
        self.assertEqual(0.8, g["mobile_tagger"]["inputs"]["character_threshold"])
        names = g["mobile_character_names"]["inputs"]
        self.assertEqual(("", "", ""), (names["character_label"], names["prompt_start"], names["prompt_end"]))
        characters.add_preview(g, WD14_INFO)
        self.assertEqual(["mobile_character_names", 1], g["mobile_characters"]["inputs"]["source"])

    def test_workflow_that_already_picks_characters_is_left_alone(self):
        g = wd14_graph()
        g["30"] = {"class_type": "CharacterPromptFromTags", "inputs": {"tags": ["1", 0]}, "_meta": {"title": "Known characters"}}
        g["31"] = {"class_type": "PreviewAny", "inputs": {"source": ["30", 1]}}
        found = characters.support(g, WD14_INFO)
        self.assertFalse(found["supported"])
        self.assertIn("Known characters", found["reason"])

    def test_needs_the_nodes_and_a_photo(self):
        info = {k: v for k, v in WD14_INFO.items() if k != "CharacterPromptFromTags"}
        self.assertFalse(characters.support(wd14_graph(), info)["supported"])
        g = wd14_graph()
        del g["3"]["inputs"]["images"]
        self.assertIn("photo", characters.support(g, WD14_INFO)["reason"])
