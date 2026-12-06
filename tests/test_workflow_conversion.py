import json
import unittest
from app.workflow_conversion import bind_prompt, convert_ui, image_inputs, ConversionError


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.schema = {
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True}], "clip": ["CLIP", {}]}}},
            "SaveImage": {"input": {"required": {"images": ["IMAGE", {}], "filename_prefix": ["STRING", {"default": "ComfyUI"}]}}},
        }

    def test_connected_graph_and_prompt(self):
        graph = {"nodes": [
            {"id": 1, "type": "CLIPTextEncode", "title": "Positive Prompt",
             "inputs": [{"name": "clip", "link": 5}], "widgets_values": ["a castle"]},
            {"id": 2, "type": "SaveImage", "inputs": [{"name": "images", "link": 6}],
             "widgets_values": ["test"]},
            {"id": 3, "type": "MarkdownNote", "inputs": []},
        ], "links": [[5, 9, 0, 1, 0, "CLIP"], [6, 8, 0, 2, 0, "IMAGE"]]}
        with self.assertRaises(ConversionError):
            convert_ui(graph, self.schema)

    def test_rgthree_canvas_only_nodes_are_skipped(self):
        # Fast Groups Bypasser only toggles other nodes' modes, which are saved on those nodes.
        graph = {"nodes": [
            {"id": 1, "type": "Fast Groups Bypasser (rgthree)", "inputs": [], "outputs": [{"name": "OPT_CONNECTION", "links": None}],
             "properties": {"matchTitle": "Optional:"}},
            {"id": 2, "type": "Bookmark (rgthree)", "widgets_values": ["1", 1]},
            {"id": 3, "type": "SaveImage", "inputs": [{"name": "images", "link": 6}], "widgets_values": ["test"]},
            {"id": 5, "type": "LoadImageOutput", "outputs": [{"name": "IMAGE", "links": [6]}]},
        ], "links": [[6, 5, 0, 3, 0, "IMAGE"]]}
        self.schema["LoadImageOutput"] = {"input": {"required": {}}, "output": ["IMAGE"]}
        out = convert_ui(graph, self.schema)
        self.assertEqual({"3", "5"}, set(out))

    def test_rgthree_image_comparer_slider_state_ignored(self):
        self.schema["Image Comparer (rgthree)"] = {"input": {"required": {}, "optional": {"image_a": ["IMAGE"], "image_b": ["IMAGE"]}},
                                                   "output": ["IMAGE"], "output_node": True}
        self.schema["LoadImageOutput"] = {"input": {"required": {}}, "output": ["IMAGE"]}
        graph = {"nodes": [
            {"id": 1, "type": "LoadImageOutput", "outputs": [{"name": "IMAGE", "links": [6]}]},
            {"id": 2, "type": "Image Comparer (rgthree)", "inputs": [{"name": "image_a", "link": 6}, {"name": "image_b", "link": None}],
             "widgets_values": [[{"name": "A", "selected": True, "url": ""}, {"name": "B", "selected": True, "url": ""}]]},
        ], "links": [[6, 1, 0, 2, 0, "IMAGE"]]}
        out = convert_ui(graph, self.schema)
        self.assertEqual({"image_a": ["1", 0]}, out["2"]["inputs"])

    def test_connected_canvas_only_node_rejected(self):
        graph = {"nodes": [
            {"id": 1, "type": "Fast Muter (rgthree)", "outputs": [{"name": "OPT_CONNECTION", "links": [6]}]},
            {"id": 3, "type": "SaveImage", "inputs": [{"name": "images", "link": 6}], "widgets_values": ["test"]},
        ], "links": [[6, 1, 0, 3, 0, "*"]]}
        with self.assertRaisesRegex(ConversionError, "canvas-only"):
            convert_ui(graph, self.schema)

    def test_saveimage_widget_not_mapped_to_image_link(self):
        schema = {"SaveImage": {"input": {"required": {
            "images": ["IMAGE", {}], "filename_prefix": ["STRING", {"default": "ComfyUI"}]}}}}
        graph = {"nodes": [
            {"id": 1, "type": "SaveImage", "inputs": [{"name": "images", "link": 4}],
             "widgets_values": ["MyImage"]},
            {"id": 2, "type": "SaveImage", "inputs": [{"name": "images", "link": 5}],
             "widgets_values": []},
        ], "links": [[4, 3, 0, 1, 0, "IMAGE"], [5, 3, 0, 2, 0, "IMAGE"]]}
        # Missing upstream producer is intentionally rejected, after widget conversion.
        with self.assertRaisesRegex(ConversionError, "Link references"):
            convert_ui(graph, schema)

    def test_linked_widget_keeps_its_slot(self):
        schema = {
            "EmptyLatentImage": {"input": {"required": {
                "width": ["INT", {"default": 512}], "height": ["INT", {"default": 512}],
                "batch_size": ["INT", {"default": 1}]}}},
            "PrimitiveInt": {"input": {"required": {"value": ["INT", {}]}}},
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "EmptyLatentImage", "widgets_values": [1024, 1024, 1],
             "inputs": [{"name": "width", "widget": {"name": "width"}, "link": 7},
                        {"name": "batch_size", "widget": {"name": "batch_size"}, "link": None}]},
            {"id": 2, "type": "PrimitiveInt", "inputs": [], "widgets_values": [832]},
            {"id": 3, "type": "CLIPTextEncode", "inputs": [], "widgets_values": ["{{prompt}}"]},
        ], "links": [[7, 2, 0, 1, 0, "INT"]]}
        inputs = convert_ui(graph, schema)["1"]["inputs"]
        self.assertEqual(inputs, {"width": ["2", 0], "height": 1024, "batch_size": 1})

    def test_control_widget_after_seed_like_ints(self):
        schema = {
            "KSamplerAdvanced": {"input": {"required": {
                "add_noise": [["enable", "disable"], {}],
                "noise_seed": ["INT", {"default": 0, "control_after_generate": True}],
                "steps": ["INT", {"default": 20}]}}},
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "KSamplerAdvanced", "inputs": [], "widgets_values": ["enable", 42, "randomize", 30]},
            {"id": 2, "type": "CLIPTextEncode", "inputs": [], "widgets_values": ["{{prompt}}"]},
        ]}
        self.assertEqual(convert_ui(graph, schema)["1"]["inputs"],
                         {"add_noise": "enable", "noise_seed": 42, "steps": 30})

    def test_force_input_has_no_widget_slot(self):
        schema = {
            "Captioner": {"input": {"required": {"length": [["short", "long"], {}]}, "optional": {
                "lighting": ["BOOLEAN", {}], "character_name": ["STRING", {"forceInput": True}],
                "watermark": ["BOOLEAN", {}], "ollama_url": ["STRING", {}]}}},
            "PrimitiveString": {"input": {"required": {"value": ["STRING", {}]}}},
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "Captioner", "inputs": [{"name": "character_name", "link": 7}],
             "widgets_values": ["long", True, False, "http://host:11434"]},
            {"id": 2, "type": "PrimitiveString", "inputs": [], "widgets_values": ["Ann"]},
            {"id": 3, "type": "CLIPTextEncode", "inputs": [], "widgets_values": ["{{prompt}}"]},
        ], "links": [[7, 2, 0, 1, 0, "STRING"]]}
        self.assertEqual(convert_ui(graph, schema)["1"]["inputs"],
                         {"character_name": ["2", 0], "length": "long", "lighting": True,
                          "watermark": False, "ollama_url": "http://host:11434"})

    def test_linked_prompt_text_not_overwritten(self):
        schema = {
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
            "PrimitiveString": {"input": {"required": {"value": ["STRING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "PrimitiveString", "inputs": [], "widgets_values": ["caption"]},
            {"id": 2, "type": "CLIPTextEncode", "title": "Positive", "widgets_values": [""],
             "inputs": [{"name": "text", "widget": {"name": "text"}, "link": 3}]},
        ], "links": [[3, 1, 0, 2, 0, "STRING"]]}
        # An auto-caption graph takes no typed prompt; its link must survive.
        result = convert_ui(graph, schema)
        self.assertEqual(result["2"]["inputs"]["text"], ["1", 0])
        self.assertNotIn("{{prompt}}", json.dumps(result))

    def test_bypassed_node_passes_matching_input_through(self):
        schema = {
            "Loader": {"input": {"required": {}}},
            "Lora": {"input": {"required": {"model": ["MODEL", {}], "lora_name": [["a.safetensors"], {}]}}},
            "Sampler": {"input": {"required": {"model": ["MODEL", {}], "text": ["STRING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "Loader", "inputs": []},
            # Bypassed with a value that would otherwise fail the enum check.
            {"id": 2, "type": "Lora", "mode": 4, "widgets_values": ["None"],
             "inputs": [{"name": "model", "type": "MODEL", "link": 10}]},
            {"id": 3, "type": "Sampler", "widgets_values": ["{{prompt}}"],
             "inputs": [{"name": "model", "type": "MODEL", "link": 11}]},
        ], "links": [[10, 1, 0, 2, 0, "MODEL"], [11, 2, 0, 3, 0, "MODEL"]]}
        result = convert_ui(graph, schema)
        self.assertNotIn("2", result)
        self.assertEqual(result["3"]["inputs"]["model"], ["1", 0])

    def test_input_from_muted_node_rejected(self):
        schema = {"Loader": {"input": {"required": {}}},
                  "Sampler": {"input": {"required": {"model": ["MODEL", {}]}}}}
        graph = {"nodes": [
            {"id": 1, "type": "Loader", "mode": 2, "inputs": []},
            {"id": 2, "type": "Sampler", "inputs": [{"name": "model", "type": "MODEL", "link": 5}]},
        ], "links": [[5, 1, 0, 2, 0, "MODEL"]]}
        with self.assertRaisesRegex(ConversionError, "muted"):
            convert_ui(graph, schema)

    def test_v3_combo_and_model_subfolder(self):
        schema = {
            "Selector": {"input": {"required": {
                "aspect_ratio": ["COMBO", {"options": ["1:1", "16:9"]}],
                "megapixels": ["FLOAT", {}]}}},
            "Ckpt": {"input": {"required": {"ckpt_name": [["SDXL\\model.safetensors", "Pony\\other.safetensors"], {}]}}},
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "Selector", "inputs": [], "widgets_values": ["16:9", 1.5]},
            {"id": 2, "type": "Ckpt", "inputs": [], "widgets_values": ["model.safetensors"]},
            {"id": 3, "type": "CLIPTextEncode", "inputs": [], "widgets_values": ["{{prompt}}"]},
        ]}
        result = convert_ui(graph, schema)
        self.assertEqual(result["1"]["inputs"], {"aspect_ratio": "16:9", "megapixels": 1.5})
        self.assertEqual(result["2"]["inputs"]["ckpt_name"], "SDXL\\model.safetensors")

    def subgraph_workflow(self):
        """Outer Loader -> subgraph(model link, prompt widget, steps widget) -> Save."""
        sub = {
            "id": "sub-uuid", "name": "Generate",
            "inputs": [{"name": "model", "type": "MODEL"},
                       {"name": "prompt", "type": "STRING", "label": "positive_prompt"},
                       {"name": "steps", "type": "INT"}],
            "outputs": [{"name": "IMAGE", "type": "IMAGE"}],
            "nodes": [
                {"id": 1, "type": "Encode", "widgets_values": ["inner default"],
                 "inputs": [{"name": "text", "type": "STRING", "widget": {"name": "text"}, "link": 21}],
                 "outputs": [{"name": "COND", "type": "COND", "links": [23]}]},
                {"id": 2, "type": "Sample", "widgets_values": [5],
                 "inputs": [{"name": "model", "type": "MODEL", "link": 20}, {"name": "cond", "type": "COND", "link": 23},
                            {"name": "steps", "type": "INT", "widget": {"name": "steps"}, "link": 22}],
                 "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [24]}]},
            ],
            "links": [
                {"id": 20, "origin_id": -10, "origin_slot": 0, "target_id": 2, "target_slot": 0, "type": "MODEL"},
                {"id": 21, "origin_id": -10, "origin_slot": 1, "target_id": 1, "target_slot": 0, "type": "STRING"},
                {"id": 22, "origin_id": -10, "origin_slot": 2, "target_id": 2, "target_slot": 2, "type": "INT"},
                {"id": 23, "origin_id": 1, "origin_slot": 0, "target_id": 2, "target_slot": 1, "type": "COND"},
                {"id": 24, "origin_id": 2, "origin_slot": 0, "target_id": -20, "target_slot": 0, "type": "IMAGE"},
            ],
        }
        schema = {
            "Loader": {"input": {"required": {}}},
            "Encode": {"input": {"required": {"text": ["STRING", {}]}}},
            "Sample": {"input": {"required": {"model": ["MODEL", {}], "cond": ["COND", {}], "steps": ["INT", {}]}}},
            "Save": {"input": {"required": {"images": ["IMAGE", {}]}}},
        }
        graph = {"nodes": [
            {"id": 5, "type": "Loader", "inputs": [], "outputs": [{"name": "MODEL", "type": "MODEL", "links": [1]}]},
            # Outer link ids deliberately reuse inner ones to prove they are namespaced.
            {"id": 9, "type": "sub-uuid", "widgets_values": ["a fox", 30],
             "inputs": [{"name": "model", "type": "MODEL", "link": 1},
                        {"name": "prompt", "type": "STRING", "widget": {"name": "prompt"}, "link": None}],
             "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [20]}]},
            {"id": 7, "type": "Save", "inputs": [{"name": "images", "type": "IMAGE", "link": 20}]},
        ], "links": [[1, 5, 0, 9, 0, "MODEL"], [20, 9, 0, 7, 0, "IMAGE"]],
            "definitions": {"subgraphs": [sub]}}
        return graph, schema

    def test_subgraph_expanded_with_namespaced_ids(self):
        graph, schema = self.subgraph_workflow()
        result = convert_ui(graph, schema)
        self.assertEqual(set(result), {"5", "9:1", "9:2", "7"})
        self.assertEqual(result["9:2"]["inputs"], {"model": ["5", 0], "cond": ["9:1", 0], "steps": 30})
        self.assertEqual(result["7"]["inputs"]["images"], ["9:2", 0])
        # The subgraph's prompt input is the single prompt field.
        self.assertEqual(result["9:1"]["inputs"]["text"], "{{prompt}}")

    def test_subgraph_value_count_mismatch_rejected(self):
        graph, schema = self.subgraph_workflow()
        graph["nodes"][1]["widgets_values"] = ["a fox"]
        with self.assertRaisesRegex(ConversionError, "saved values"):
            convert_ui(graph, schema)

    def test_bypassed_subgraph_passes_its_input_through(self):
        graph, schema = self.subgraph_workflow()
        # Loader's MODEL -> bypassed subgraph -> a MODEL consumer: the frontend skips the inner nodes and passes MODEL on.
        graph["nodes"][1]["mode"] = 4
        graph["nodes"][1]["outputs"] = [{"name": "MODEL", "type": "MODEL", "links": [20]}]
        graph["nodes"][2] = {"id": 7, "type": "Use", "inputs": [{"name": "model", "type": "MODEL", "link": 20}]}
        graph["links"][1] = [20, 9, 0, 7, 0, "MODEL"]
        schema["Use"] = {"input": {"required": {"model": ["MODEL", {}]}}}
        result = convert_ui(graph, schema)
        self.assertEqual(set(result), {"5", "7"})
        self.assertEqual(result["7"]["inputs"]["model"], ["5", 0])

    def test_muted_subgraph_is_dropped_with_what_it_feeds(self):
        graph, schema = self.subgraph_workflow()
        graph["nodes"][1]["mode"] = 2
        schema["Save"] = {"input": {"optional": {"images": ["IMAGE", {}]}}}
        result = convert_ui(graph, schema)
        self.assertEqual(set(result), {"5", "7"})
        self.assertNotIn("images", result["7"]["inputs"])

    def test_nested_subgraph_expands_with_nested_ids(self):
        graph, schema = self.subgraph_workflow()
        inner = graph["definitions"]["subgraphs"][0]
        outer = {
            "id": "outer-uuid", "name": "Wrapper",
            "inputs": [{"name": "model", "type": "MODEL"}], "outputs": [{"name": "IMAGE", "type": "IMAGE"}],
            "nodes": [{"id": 3, "type": "sub-uuid", "widgets_values": ["a cat", 12],
                       "inputs": [{"name": "model", "type": "MODEL", "link": 30}],
                       "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [31]}]}],
            "links": [{"id": 30, "origin_id": -10, "origin_slot": 0, "target_id": 3, "target_slot": 0, "type": "MODEL"},
                      {"id": 31, "origin_id": 3, "origin_slot": 0, "target_id": -20, "target_slot": 0, "type": "IMAGE"}],
        }
        graph["definitions"]["subgraphs"] = [inner, outer]
        graph["nodes"][1] = {"id": 9, "type": "outer-uuid", "widgets_values": [],
                             "inputs": [{"name": "model", "type": "MODEL", "link": 1}],
                             "outputs": [{"name": "IMAGE", "type": "IMAGE", "links": [20]}]}
        result = convert_ui(graph, schema)
        self.assertEqual(set(result), {"5", "9:3:1", "9:3:2", "7"})
        self.assertEqual(result["9:3:2"]["inputs"], {"model": ["5", 0], "cond": ["9:3:1", 0], "steps": 12})
        self.assertEqual(result["7"]["inputs"]["images"], ["9:3:2", 0])

    def test_subgraph_that_contains_itself_is_rejected(self):
        graph, schema = self.subgraph_workflow()
        sub = graph["definitions"]["subgraphs"][0]
        sub["nodes"].append({"id": 4, "type": "sub-uuid", "widgets_values": ["x", 1], "inputs": [], "outputs": []})
        with self.assertRaisesRegex(ConversionError, "contains itself"):
            convert_ui(graph, schema)

    def test_unpromoted_subgraph_inputs_keep_inner_values(self):
        graph, schema = self.subgraph_workflow()
        # Newer frontends list every input as a plain socket and save no values for unpromoted ones.
        graph["nodes"][1]["widgets_values"] = None
        graph["nodes"][1]["inputs"] = [{"name": "model", "type": "MODEL", "link": 1},
                                       {"name": "prompt", "type": "STRING", "link": None},
                                       {"name": "steps", "type": "INT", "link": None}]
        result = convert_ui(graph, schema)
        self.assertEqual(result["9:2"]["inputs"]["steps"], 5)
        self.assertEqual(result["9:1"]["inputs"]["text"], "inner default")

    def test_dynamic_combo_sub_widgets(self):
        schema = {
            "SaveImageAdvanced": {"input": {"required": {
                "images": ["IMAGE", {}], "filename_prefix": ["STRING", {}],
                "format": ["COMFY_DYNAMICCOMBO_V3", {"options": [
                    {"key": "png", "inputs": {"required": {"bit_depth": ["COMBO", {"options": ["8-bit", "16-bit"]}]}}},
                    {"key": "webp", "inputs": {"required": {"quality": ["INT", {}]}}}]}]}}},
            "Loader": {"input": {"required": {}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "Loader", "inputs": []},
            {"id": 2, "type": "SaveImageAdvanced", "widgets_values": ["out", "png", "16-bit"],
             "inputs": [{"name": "images", "type": "IMAGE", "link": 3}]},
        ], "links": [[3, 1, 0, 2, 0, "IMAGE"]]}
        self.assertEqual(convert_ui(graph, schema)["2"]["inputs"],
                         {"images": ["1", 0], "filename_prefix": "out", "format": "png", "format.bit_depth": "16-bit"})
        graph["nodes"][1]["widgets_values"] = ["out", "tiff", "x"]
        with self.assertRaisesRegex(ConversionError, "tiff"):
            convert_ui(graph, schema)

    def test_autogrow_minimum_and_muted_source_dropped(self):
        schema = {
            "Img": {"input": {"required": {}}},
            "Batch": {"input": {"required": {"images": ["COMFY_AUTOGROW_V3", {"template": {
                "input": {"required": {"image": ["IMAGE", {}]}}, "names": ["image1", "image2"], "min": 1}}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "Img", "inputs": []},
            {"id": 2, "type": "Img", "mode": 2, "inputs": []},
            {"id": 3, "type": "Batch", "inputs": [{"name": "images.image1", "type": "IMAGE", "link": 4},
                                                  {"name": "images.image2", "type": "IMAGE", "link": 5}]},
        ], "links": [[4, 1, 0, 3, 0, "IMAGE"], [5, 2, 0, 3, 1, "IMAGE"]]}
        self.assertEqual(convert_ui(graph, schema)["3"]["inputs"], {"images.image1": ["1", 0]})
        graph["nodes"][0]["mode"] = 2
        with self.assertRaisesRegex(ConversionError, "at least 1"):
            convert_ui(graph, schema)

    def test_link_missing_from_array_repaired_when_both_ends_agree(self):
        schema = {"Loader": {"input": {"required": {}}},
                  "Sampler": {"input": {"required": {"model": ["MODEL", {}]}}}}
        graph = {"nodes": [
            {"id": 1, "type": "Loader", "inputs": [], "outputs": [{"name": "MODEL", "type": "MODEL", "links": [8]}]},
            {"id": 2, "type": "Sampler", "inputs": [{"name": "model", "type": "MODEL", "link": 8}]},
        ], "links": []}
        self.assertEqual(convert_ui(graph, schema)["2"]["inputs"]["model"], ["1", 0])
        graph["nodes"][0]["outputs"][0]["links"] = []
        with self.assertRaisesRegex(ConversionError, "Broken link"):
            convert_ui(graph, schema)

    def test_prompt_bound_to_titled_primitive_not_prefix(self):
        schema = {"PrimitiveStringMultiline": {"input": {"required": {"value": ["STRING", {}]}}}}
        graph = {"nodes": [
            {"id": 1, "type": "PrimitiveStringMultiline", "title": "Prompt", "inputs": [], "widgets_values": ["saved"]},
            {"id": 2, "type": "PrimitiveStringMultiline", "title": "Positive Prompt Prefix / Triggers",
             "inputs": [], "widgets_values": ["style"]},
        ]}
        result = convert_ui(graph, schema)
        self.assertEqual(result["1"]["inputs"]["value"], "{{prompt}}")
        self.assertEqual(result["2"]["inputs"]["value"], "style")

    def test_optional_addition_to_caption_is_not_the_prompt(self):
        # Image-to-prompt-to-image: extra words joined onto a caption leave the workflow auto-caption.
        graph = {"nodes": [{"id": 1, "type": "PrimitiveStringMultiline", "title": "Add to prompt (optional)",
                            "inputs": [], "widgets_values": [""]}]}
        data, takes = bind_prompt(graph)
        self.assertFalse(takes)
        self.assertEqual(data["nodes"][0]["widgets_values"], [""])

    def test_preview_node_with_display_only_widget_dropped(self):
        schema = {"Img": {"input": {"required": {}}},
                  "ImageCompare": {"input": {"required": {"compare_view": ["IMAGECOMPARE", {"socketless": True}]},
                                             "optional": {"image_a": ["IMAGE", {}]}}}}
        graph = {"nodes": [
            {"id": 1, "type": "Img", "inputs": []},
            {"id": 2, "type": "ImageCompare", "widgets_values": [], "inputs": [{"name": "image_a", "type": "IMAGE", "link": 3}]},
        ], "links": [[3, 1, 0, 2, 0, "IMAGE"]]}
        self.assertEqual(set(convert_ui(graph, schema)), {"1"})

    def test_list_widget_value_is_wrapped_not_sent_as_link(self):
        schema = {"Boxes": {"input": {"required": {"width": ["INT", {}],
                                                   "editor_state": ["BOUNDING_BOXES", {"default": []}]}}}}
        graph = {"nodes": [{"id": 1, "type": "Boxes", "inputs": [], "widgets_values": [512]}]}
        self.assertEqual(convert_ui(graph, schema)["1"]["inputs"], {"width": 512, "editor_state": {"__value__": []}})

    def test_load_image_is_a_runtime_input(self):
        schema = {"LoadImage": {"input": {"required": {"image": [["present.png"], {"image_upload": True}]}}}}
        graph = {"nodes": [
            {"id": 10, "type": "LoadImage", "inputs": [], "widgets_values": ["missing_sample.png", "image"]},
            {"id": 3, "type": "LoadImage", "inputs": [], "widgets_values": ["present.png", "image"]},
        ]}
        result = convert_ui(graph, schema)
        self.assertEqual(image_inputs(result), ["3", "10"])

    def test_unknown_subgraph_rejected(self):
        with self.assertRaisesRegex(ConversionError, "unexpanded subgraph"):
            convert_ui({"nodes": [{"id": 1, "type": "abc-uuid"}]}, self.schema)

    def test_single_prompt(self):
        schema = {"CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True}]}}}}
        graph = {"nodes": [{"id": 1, "type": "CLIPTextEncode", "title": "Positive Prompt",
                            "inputs": [], "widgets_values": ["original"]}]}
        self.assertEqual(convert_ui(graph, schema)["1"]["inputs"]["text"], "{{prompt}}")

    def test_ambiguous_prompts_fail(self):
        schema = {"CLIPTextEncode": {"input": {"required": {"text": ["STRING", {"multiline": True}]}}}}
        graph = {"nodes": [{"id": 1, "type": "CLIPTextEncode", "widgets_values": ["a"]},
                           {"id": 2, "type": "CLIPTextEncode", "widgets_values": ["b"]}]}
        with self.assertRaisesRegex(ConversionError, "Several nodes could be the prompt"):
            convert_ui(graph, schema)

    def test_reroute_node_passes_through(self):
        schema = {
            "Loader": {"input": {"required": {}}},
            "Reroute": {"input": {"required": {}}},
            "Sampler": {"input": {"required": {"model": ["MODEL", {}]}}},
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "Loader", "inputs": []},
            {"id": 2, "type": "Reroute", "inputs": [{"name": "*", "type": "MODEL", "link": 10}]},
            {"id": 3, "type": "Sampler", "inputs": [{"name": "model", "type": "MODEL", "link": 11}]},
            {"id": 4, "type": "CLIPTextEncode", "inputs": [], "widgets_values": ["test"]},
        ], "links": [[10, 1, 0, 2, 0, "MODEL"], [11, 2, 0, 3, 0, "MODEL"]]}
        result = convert_ui(graph, schema)
        self.assertNotIn("2", result)
        self.assertEqual(result["3"]["inputs"]["model"], ["1", 0])

    def test_prompt_disambiguated_by_downstream_positive_socket(self):
        schema = {
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}},
            "KSampler": {"input": {"required": {
                "positive": ["CONDITIONING", {}],
                "negative": ["CONDITIONING", {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "CLIPTextEncode", "title": "CLIPTextEncode", "inputs": [], "widgets_values": ["good stuff"]},
            {"id": 2, "type": "CLIPTextEncode", "title": "CLIPTextEncode", "inputs": [], "widgets_values": ["bad stuff"]},
            {"id": 3, "type": "KSampler", "inputs": [
                {"name": "positive", "type": "CONDITIONING", "link": 21},
                {"name": "negative", "type": "CONDITIONING", "link": 22}]},
        ], "links": [
            [21, 1, 0, 3, 0, "CONDITIONING"],
            [22, 2, 0, 3, 1, "CONDITIONING"],
        ]}
        result = convert_ui(graph, schema)
        self.assertEqual(result["1"]["inputs"]["text"], "{{prompt}}")
        self.assertEqual(result["2"]["inputs"]["text"], "bad stuff")

    def test_cross_os_subfolder_path_resolves_before_basename_ambiguity(self):
        schema = {
            "CheckpointLoaderSimple": {"input": {"required": {
                "ckpt_name": [["SDXL/model.safetensors", "other/model.safetensors"], {}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "CheckpointLoaderSimple", "inputs": [], "widgets_values": ["SDXL\\model.safetensors"]},
        ], "links": []}
        result = convert_ui(graph, schema)
        self.assertEqual(result["1"]["inputs"]["ckpt_name"], "SDXL/model.safetensors")

    def test_loramanager_custom_widgets_and_header_dict(self):
        schema = {
            "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [["model.safetensors"], {}]}}},
            "Lora Loader (LoraManager)": {"input": {"required": {
                "model": ["MODEL"],
                "text": ["AUTOCOMPLETE_TEXT_LORAS", {}],
                "loras": ["LORAS", {}],
            }, "optional": {}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "CheckpointLoaderSimple", "inputs": [], "widgets_values": ["model.safetensors"]},
            {"id": 2, "type": "Lora Loader (LoraManager)", "inputs": [
                {"name": "model", "type": "MODEL", "link": 1},
                {"name": "text", "type": "AUTOCOMPLETE_TEXT_LORAS", "widget": {"name": "text"}, "link": None},
                {"name": "loras", "type": "LORAS", "widget": {"name": "loras"}, "link": None},
                {"name": "clip", "type": "CLIP", "link": 2},
            ], "widgets_values": [{"version": 1, "textWidgetName": "text"}, "<lora:detail:0.6>", [{"name": "detail", "strength": 0.6}]]},
        ], "links": [
            [1, 1, 0, 2, 0, "MODEL"],
            [2, 1, 1, 2, 3, "CLIP"],
        ]}
        result = convert_ui(graph, schema)
        self.assertEqual(result["2"]["inputs"]["text"], "<lora:detail:0.6>")
        self.assertEqual(result["2"]["inputs"]["loras"], {"__value__": [{"name": "detail", "strength": 0.6}]})

    def test_power_puter_frontend_widgets(self):
        schema = {"Power Puter (rgthree)": {"input": {"required": {}, "optional": {}}}}
        graph = {"nodes": [{"id": 1, "type": "Power Puter (rgthree)", "inputs": [{"name": "a", "type": "*", "link": None}],
                            "widgets_values": [{"outputs": ["STRING"]}, "purge_vram(True)"]}]}
        self.assertEqual(convert_ui(graph, schema)["1"]["inputs"], {"outputs": {"outputs": ["STRING"]}, "code": "purge_vram(True)"})

    def test_unmapped_widget_values_rejected(self):
        schema = {"Mystery": {"input": {"required": {"steps": ["INT", {}]}}}}
        graph = {"nodes": [{"id": 7, "type": "Mystery", "inputs": [], "widgets_values": [20, "frontend only"]}]}
        with self.assertRaisesRegex(ConversionError, "Mystery \\(node 7\\)"):
            convert_ui(graph, schema)
        graph["nodes"][0]["widgets_values"] = [20, "", []]
        self.assertEqual(convert_ui(graph, schema)["7"]["inputs"], {"steps": 20})

    def test_upload_button_and_display_text_ignored(self):
        schema = {
            "LoadImage": {"input": {"required": {"image": [["a.png"], {"image_upload": True}]}}},
            "ShowText|pysssss": {"input": {"required": {"text": ["STRING", {"forceInput": True}]}}},
        }
        graph = {"nodes": [
            {"id": 1, "type": "LoadImage", "inputs": [], "widgets_values": ["a.png", "image"]},
            {"id": 2, "type": "ShowText|pysssss", "inputs": [{"name": "text", "link": 3}], "widgets_values": ["old caption"]},
            {"id": 4, "type": "Mystery", "inputs": []},
        ], "links": [[3, 4, 0, 2, 0, "STRING"]]}
        schema["Mystery"] = {"input": {"required": {}}, "output": ["STRING"]}
        result = convert_ui(graph, schema)
        self.assertEqual(result["1"]["inputs"], {"image": "a.png"})
        self.assertEqual(result["2"]["inputs"], {"text": ["4", 0]})

    def test_wd14_tagger_last_tags_ignored(self):
        schema = {"WD14Tagger|pysssss": {"input": {"required": {
            "image": ["IMAGE"], "model": [["wd-vit-tagger-v3"], {}], "threshold": ["FLOAT", {}],
            "character_threshold": ["FLOAT", {}], "replace_underscore": ["BOOLEAN", {}],
            "trailing_comma": ["BOOLEAN", {}], "exclude_tags": ["STRING", {}]}}}}
        schema["Source"] = {"input": {"required": {}}, "output": ["IMAGE"]}
        graph = {"nodes": [{"id": 1, "type": "Source", "inputs": []},
                           {"id": 16, "type": "WD14Tagger|pysssss", "inputs": [{"name": "image", "link": 2}],
                            "widgets_values": ["wd-vit-tagger-v3", 0.48, 0.85, True, False, "3d", "1girl, solo"]}],
                 "links": [[2, 1, 0, 16, 0, "IMAGE"]]}
        self.assertEqual(convert_ui(graph, schema)["16"]["inputs"], {
            "image": ["1", 0], "model": "wd-vit-tagger-v3", "threshold": 0.48, "character_threshold": 0.85,
            "replace_underscore": True, "trailing_comma": False, "exclude_tags": "3d"})

    def test_power_lora_loader_rows(self):
        schema = {"Power Lora Loader (rgthree)": {"input": {"required": {}, "optional": {"model": ["MODEL"], "clip": ["CLIP"]}}}}
        row = {"on": True, "lora": "detail.safetensors", "strength": 0.6}
        graph = {"nodes": [{"id": 1, "type": "Power Lora Loader (rgthree)", "inputs": [],
                            "widgets_values": [{}, {"type": "PowerLoraLoaderHeaderWidget"}, row, {}, ""]}]}
        self.assertEqual(convert_ui(graph, schema)["1"]["inputs"], {"lora_1": row})

    def test_trigger_word_toggle_state(self):
        schema = {"TriggerWord Toggle (LoraManager)": {"input": {"required": {
            "group_mode": ["BOOLEAN", {}], "default_active": ["BOOLEAN", {}], "allow_strength_adjustment": ["BOOLEAN", {}]}}}}
        toggles = [{"text": "tifa", "active": False}]
        graph = {"nodes": [{"id": 1, "type": "TriggerWord Toggle (LoraManager)", "inputs": [],
                            "widgets_values": [True, True, False, toggles, "tifa"]}]}
        inputs = convert_ui(graph, schema)["1"]["inputs"]
        self.assertEqual(inputs["toggle_trigger_words"], {"__value__": toggles})
        self.assertEqual(inputs["orinalMessage"], "tifa")

    def test_ollama_empty_model_choices_allowed_while_loader_empty_choices_rejected(self):
        schema = {
            "OllamaConnectivityV2": {"input": {"required": {
                "url": ["STRING", {"default": "http://127.0.0.1:11434"}],
                "model": [[], {}],
            }}},
            "UNETLoader": {"input": {"required": {"unet_name": [[], {}]}}},
        }
        ollama_graph = {"nodes": [
            {"id": 1, "type": "OllamaConnectivityV2", "inputs": [], "widgets_values": ["http://127.0.0.1:11434", "joycaption-beta:latest"]},
        ], "links": []}
        result = convert_ui(ollama_graph, schema)
        self.assertEqual(result["1"]["inputs"]["model"], "joycaption-beta:latest")

        unet_graph = {"nodes": [
            {"id": 1, "type": "UNETLoader", "inputs": [], "widgets_values": ["missing.safetensors"]},
        ], "links": []}
        with self.assertRaises(ConversionError):
            convert_ui(unet_graph, schema)


if __name__ == "__main__":
    unittest.main()
