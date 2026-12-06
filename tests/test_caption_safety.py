import asyncio
import copy
import json
import re
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app import caption_review as review
from app import caption_safety as safety

ROOT = Path(__file__).resolve().parents[1]
LIVE_INFO = ROOT / 'fixtures/object_info.local.json'


def _live_info():
    """The gitignored live /object_info snapshot, if it is present and has the caption node the fixture uses."""
    try:
        info = json.loads(LIVE_INFO.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return info if 'Qwen3VLAbliteratedPromptPair' in info else None
EXPLICIT = 'Uncensored / Explicit (Abliterated)'
# The caption that started this: a looping, profane, explicit prompt for an ordinary photo of a woman in a grey shirt.
BAD = ('fucking slut, extreme close-up, medium shot, portrait, high detail, centered subject, shallow depth of field, '
       'soft indoor lighting, nsfw, vulgar, explicit, sweaty hair, grey v-neck shirt, exaggerated cleavage, intense gaze, '
       'realistic skin texture, fucking dirty, slutty, horny, seductive, photorealistic, natural skin tones, glossy lips, '
       + 'no watermark, no text, no logo, no branding, no copyright, ' * 25
       + '1girl, solo, breasts, looking at viewer, black hair, cleavage, upper body, no bra, clothes pull, grey shirt, scoop neck')

INFO = {
    'LoadImage': {'output': ['IMAGE']},
    'Booru Tagger': {'output': ['STRING', 'STRING', 'STRING', 'STRING']},
    'Qwen3VLAbliteratedPromptPair': {'output': ['STRING', 'STRING', 'INT', 'INT'], 'input': {'required': {
        'caption_type': [['Stable Diffusion Prompt', 'NSFW Explicit Diffusion Prompt', 'Animation / Video Prompt',
                          'Wan 2.2 / LTX-2.5 NSFW Video Motion']]},
        'optional': {'content_mode': [[EXPLICIT, 'Auto', 'SFW only']], 'vulgar_slang': ['BOOLEAN']}}},
    'StringConcatenate': {'output': ['STRING']},
    'RegexReplace': {'output': ['STRING']},
    'PreviewAny': {'output_node': True, 'input': {'required': {'source': ['*']}}},
    'SaveImage': {'output_node': True},
    'KSampler': {}, 'CheckpointLoaderSimple': {}, 'CLIPTextEncode': {},
}


def graph(mode=EXPLICIT, slang=True, style='Stable Diffusion Prompt'):
    return {
        '1': {'class_type': 'LoadImage', 'inputs': {'image': 'mobile_' + 'a' * 32 + '.png'}},
        '15': {'class_type': 'Booru Tagger', 'inputs': {'image': ['1', 0]}},
        '2': {'class_type': 'Qwen3VLAbliteratedPromptPair', 'inputs': {
            'image': ['1', 0], 'caption_type': style, 'content_mode': mode, 'vulgar_slang': slang,
            'wd14_tags': ['15', 1], 'character_name': ['15', 3]}},
        '25': {'class_type': 'StringConcatenate', 'inputs': {'string_a': '', 'string_b': ['2', 0], 'delimiter': ''}},
        '3': {'class_type': 'CheckpointLoaderSimple', 'inputs': {'ckpt_name': 'model'}},
        '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['3', 1], 'text': ['25', 0]}},
        '5': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['3', 1], 'text': ['2', 1]}},
        '7': {'class_type': 'KSampler', 'inputs': {'positive': ['4', 0], 'negative': ['5', 0], 'model': ['3', 0]}},
        '9': {'class_type': 'SaveImage', 'inputs': {'images': ['7', 0]}},
    }


def run_chain(g, end, text):
    """What ComfyUI computes: each RegexReplace runs re.sub on its input (flags all off, count 0 = all)."""
    chain, key = [], end
    while key.startswith('mobile_caption_clean_'):
        chain.append(g[key]['inputs'])
        key = g[key]['inputs']['string'][0]
    for step in reversed(chain):
        flags = re.I if step['case_insensitive'] else 0
        text = re.sub(step['regex_pattern'], step['replace'], text, count=step['count'], flags=flags)
    return text


class CleanTests(unittest.TestCase):
    def test_bad_caption_loses_loop_slang_explicit_and_negated_items_but_keeps_the_description(self):
        out = safety.clean(BAD)
        for gone in ('fucking', 'slut', 'nsfw', 'explicit', 'cleavage', 'breasts', 'horny', 'seductive', 'no bra',
                     'clothes pull', 'no watermark', 'no logo'):
            self.assertNotIn(gone, out.lower(), gone)
        for kept in ('extreme close-up', 'soft indoor lighting', 'grey v-neck shirt', 'intense gaze', 'black hair', 'scoop neck'):
            self.assertIn(kept, out)
        self.assertNotRegex(out, r'^[,\s]|[,\s]$|,\s*,')

    def test_loops_collapse_in_tag_lists_and_prose(self):
        self.assertEqual('red car, blue sky, sunset', safety.clean('red car, blue sky, red car, blue sky, red car, blue sky, sunset'))
        self.assertEqual('A man reads. He smiles. Soft light.',
                         safety.clean('A man reads. He smiles. He smiles. He smiles. Soft light.'))

    def test_settings_choose_which_filters_run(self):
        self.assertEqual('nude woman, bedroom', safety.clean('fucking nude woman, bedroom', slang_off=True, sfw=False))
        self.assertIn('fucking', safety.clean('fucking nude woman, bedroom', slang_off=False, sfw=False))
        self.assertEqual('bedroom', safety.clean('nude woman, bedroom', slang_off=False, sfw=True))

    def test_ordinary_captions_are_untouched(self):
        text = 'A smiling woman in a grey shirt sits in a sunlit cafe, shallow depth of field, warm tones.'
        self.assertEqual(text, safety.clean(text))
        self.assertEqual('Nobody is sure, a notable view', safety.clean('Nobody is sure, a notable view'))


class DefaultsTests(unittest.TestCase):
    def test_explicit_settings_become_safe(self):
        g = graph(style='NSFW Explicit Diffusion Prompt')
        changes = safety.safe_defaults(g, INFO, 'synced/02_SDXL_Image_to_Prompt_to_Image.json')
        self.assertEqual(('SFW only', False, 'Stable Diffusion Prompt'),
                         (g['2']['inputs']['content_mode'], g['2']['inputs']['vulgar_slang'], g['2']['inputs']['caption_type']))
        self.assertEqual(['content set to SFW only', 'vulgar slang off', 'caption style set to Stable Diffusion Prompt'], changes['2'])

    def test_workflows_named_nsfw_keep_their_settings(self):
        for name in ('synced/09_Wan2.2_Remix_NSFW_I2V_AutoCaption.json', 'synced/16_Krea2_Raw_SNOFS_Image_to_Prompt.json'):
            g = graph(style='Wan 2.2 / LTX-2.5 NSFW Video Motion')
            self.assertEqual({}, safety.safe_defaults(g, INFO, name))
            self.assertEqual((EXPLICIT, True), (g['2']['inputs']['content_mode'], g['2']['inputs']['vulgar_slang']))
        self.assertFalse(safety.nsfw_workflow('synced/nsfw-folder/02_SDXL.json'), 'only the file name counts')

    def test_already_safe_or_auto_settings_are_left_alone(self):
        g = graph(mode='Auto', slang=False)
        self.assertEqual({}, safety.safe_defaults(g, INFO, 'synced/x.json'))
        self.assertEqual('Auto', g['2']['inputs']['content_mode'])


class GuardTests(unittest.TestCase):
    def test_every_use_of_the_caption_gets_the_cleaned_text(self):
        g = graph(mode='SFW only', slang=False)
        self.assertEqual(['2'], safety.guard(g, INFO))
        end = safety.chain_end(g, '2')
        self.assertEqual([end, 0], g['25']['inputs']['string_b'])
        self.assertEqual(['2', 1], g['5']['inputs']['text'], 'the negative prompt is not rewritten')
        self.assertEqual(['2', 0], g['mobile_caption_clean_2_0']['inputs']['string'])
        self.assertEqual(safety.clean(BAD), run_chain(g, end, BAD), 'the graph computes exactly what clean() does')

    def test_sfw_stops_feeding_tagger_tags_but_keeps_character_names(self):
        g = graph(mode='SFW only')
        safety.guard(g, INFO)
        self.assertNotIn('wd14_tags', g['2']['inputs'])
        self.assertEqual(['15', 3], g['2']['inputs']['character_name'])
        explicit = graph(mode=EXPLICIT, slang=True)
        safety.guard(explicit, INFO)
        self.assertEqual(['15', 1], explicit['2']['inputs']['wd14_tags'], 'chosen explicit mode keeps the tags')
        end = safety.chain_end(explicit, '2')
        self.assertIn('nude woman', run_chain(explicit, end, 'fucking nude woman, no text, a, b, a, b'))
        self.assertIn('fucking', run_chain(explicit, end, 'fucking nude woman'), 'slang chosen on is kept')

    def test_guard_is_idempotent_and_skips_without_regexreplace(self):
        g = graph(mode='SFW only')
        safety.guard(g, INFO)
        before = copy.deepcopy(g)
        self.assertEqual([], safety.guard(g, INFO))
        self.assertEqual(before, g)
        bare = graph(mode='SFW only')
        self.assertEqual([], safety.guard(bare, {k: v for k, v in INFO.items() if k != 'RegexReplace'}))
        self.assertEqual(['2', 0], bare['25']['inputs']['string_b'])

    def test_caption_review_previews_the_cleaned_caption(self):
        g = graph(mode='SFW only')
        safety.guard(g, INFO)
        preview = review.caption_graph(g, INFO)
        end = safety.chain_end(g, '2')
        self.assertEqual([end, 0], preview['mobile_review_positive']['inputs']['source'])
        self.assertEqual(['2', 1], preview['mobile_review_negative']['inputs']['source'])
        self.assertIn('mobile_caption_clean_2_0', preview)
        self.assertNotIn('7', preview, 'no diffusion in a caption preview')
        # Approving uses the reviewed text as typed and drops the caption node and its clean-up.
        rendered = review.apply_review(graph(mode='SFW only'), INFO, 'approved words', 'bad hands')
        self.assertEqual('approved words', rendered['25']['inputs']['string_b'])
        self.assertNotIn('2', rendered)


@unittest.skipUnless(_live_info(), 'needs fixtures/object_info.local.json from a ComfyUI with Qwen3VLAbliteratedPromptPair')
class EndToEndTests(unittest.TestCase):
    """Workflow 02 as it was synced from the PC (explicit + vulgar slang), against the live ComfyUI schema fixture."""

    @classmethod
    def setUpClass(cls):
        cls.info = _live_info()
        workflow = json.loads((ROOT / 'tests/fixtures/sdxl_qwen_caption_workflow.json').read_text(encoding='utf-8'))
        caption = next(n for n in workflow['nodes'] if n['type'] == 'Qwen3VLAbliteratedPromptPair')
        values = caption['widgets_values']
        values[values.index('SFW only')] = EXPLICIT
        values[values.index(EXPLICIT) + 1] = True  # vulgar slang on, as the PC copy had it
        cls.workflow = workflow

    def setUp(self):
        import app.main as main
        self.main = main
        self.patches = [patch.object(main, 'get_object_info', AsyncMock(return_value=self.info)),
                        patch.object(main, 'load_named_workflow',
                                     lambda wid: (copy.deepcopy(self.workflow), 'synced/02_SDXL_Image_to_Prompt_to_Image.json'))]
        for p in self.patches: p.start()
        self.token, main.TOKEN = main.TOKEN, 'secret123'

    def tearDown(self):
        for p in self.patches: p.stop()
        self.main.TOKEN = self.token

    def caption_node(self, g):
        return next(k for k, n in g.items() if n['class_type'] == 'Qwen3VLAbliteratedPromptPair')

    def test_phone_is_shown_safe_settings_and_why(self):
        from fastapi.testclient import TestClient
        r = TestClient(self.main.app).get('/api/workflows/synced/02.json/validate', headers={'Authorization': 'Bearer secret123'})
        self.assertEqual(200, r.status_code, r.text)
        cap = r.json()['controls']['captions'][0]
        self.assertEqual(('SFW only', False), (cap['values']['content_mode'], cap['values']['vulgar_slang']))
        self.assertIn('content set to SFW only', cap['safety'])

    def test_job_runs_safe_and_cleaned_unless_the_phone_opts_in(self):
        job = self.main.Job(workflow_id='synced/02.json', images=['mobile_' + 'b' * 32 + '.png'])
        g = asyncio.run(self.main.prepare_job(job))[0]
        key = self.caption_node(g)
        self.assertEqual(('SFW only', False), (g[key]['inputs']['content_mode'], g[key]['inputs']['vulgar_slang']))
        end = safety.chain_end(g, key)
        self.assertIsNotNone(end, 'the caption is cleaned before it is used')
        users = [field for n in g.values() for field, v in n['inputs'].items() if v == [key, 0]]
        self.assertEqual(['string'], users, 'only the first clean-up step reads the raw caption')
        # Explicit content picked on the phone is an opt-in for this run.
        opt_in = self.main.Job(workflow_id='synced/02.json', images=['mobile_' + 'b' * 32 + '.png'],
                               caption={key: {'content_mode': EXPLICIT}})
        g2 = asyncio.run(self.main.prepare_job(opt_in))[0]
        self.assertEqual((EXPLICIT, False), (g2[key]['inputs']['content_mode'], g2[key]['inputs']['vulgar_slang']))

    def test_caption_review_of_the_real_workflow_shows_cleaned_text(self):
        job = self.main.Job(workflow_id='synced/02.json', stage='caption', images=['mobile_' + 'b' * 32 + '.png'])
        g = asyncio.run(self.main.prepare_job(job))[0]
        source = g['mobile_review_positive']['inputs']['source'][0]
        self.assertTrue(source.startswith('mobile_caption_clean_'), source)
        self.assertFalse(any(n['class_type'] in ('KSampler', 'SaveImage') for n in g.values()))


if __name__ == '__main__':
    unittest.main()
