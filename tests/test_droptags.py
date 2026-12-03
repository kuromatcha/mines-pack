"""Run directly with Python; no ComfyUI imports needed."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("droptags", Path(__file__).parents[1] / "droptags.py")
droptags = importlib.util.module_from_spec(spec)
spec.loader.exec_module(droptags)


def drop(text, tags):
    return droptags.MinesDropTags().drop(text, tags)[0]


class DropTagsTests(unittest.TestCase):
    def test_nothing_to_drop_leaves_text_untouched(self):
        text = " a,, b ,\n\nc. "
        self.assertEqual(drop(text, ""), text)
        self.assertEqual(drop(text, " , \n"), text)

    def test_first_middle_last(self):
        self.assertEqual(drop("a, b, c", "a"), "b, c")
        self.assertEqual(drop("a, b, c", "b"), "a, c")
        self.assertEqual(drop("a, b, c", "c"), "a, b")

    def test_several_tags_any_case(self):
        self.assertEqual(drop("a, Shiny  Skin, c, d", "shiny skin,\nD"), "a, c")

    def test_whole_tags_only(self):
        self.assertEqual(drop("evil smile, smile", "smile"), "evil smile")

    def test_weight_and_escapes(self):
        self.assertEqual(drop("a, (censor:1.2), b", "censor"), "a, b")
        self.assertEqual(drop(r"a, artist \(style\)", "artist (style)"), "a")

    def test_weighted_group_is_not_split(self):
        self.assertEqual(drop("(a, b:1.2), c", "b"), "(a, b:1.2), c")

    def test_lines_and_periods(self):
        self.assertEqual(drop("a, white background.\n\nLeft view", "white background"), "a.\n\nLeft view")
        self.assertEqual(drop("a\nb,\nc", "b"), "a\nc")


class FakeClip:
    def __init__(self):
        self.encoded = []

    def tokenize(self, text):
        return text

    def encode_from_tokens_scheduled(self, tokens):
        self.encoded.append(tokens)
        return tokens


class PromptPassesTests(unittest.TestCase):
    inputs = dict(drop_tags="b", drop_first_pass=False, drop_hires=True, drop_face=True, drop_hands=False,
                  quality="q,", style_1="s", style_2="t", prompt="a, b", negative_prompt=" b, bad, ",
                  hires_style=1, face_style=2, hand_style=2)

    def test_each_pass_has_its_own_switch_and_style(self):
        texts = droptags.MinesPromptPasses.build_texts(**self.inputs)
        self.assertEqual(texts, ("q, s, a, b", "q, s, a", "q, t, a", "q, t, a, b", "b, bad"))

    def test_identical_passes_encode_once(self):
        clip = FakeClip()
        result = droptags.MinesPromptPasses().encode(clip, **{**self.inputs, "drop_tags": ""})
        self.assertEqual(len(result), 5)
        self.assertEqual(clip.encoded, ["q, s, a, b", "q, t, a, b", "b, bad"])

    def test_inputs_match_the_signature(self):
        names = list(droptags.MinesPromptPasses.INPUT_TYPES()["required"])
        self.assertEqual(names[0], "clip")
        droptags.MinesPromptPasses.build_texts(**{name: self.inputs[name] for name in names[1:]})


class SplitPromptTests(unittest.TestCase):
    inputs = PromptPassesTests.inputs

    def positive_inputs(self):
        return {k: v for k, v in self.inputs.items() if k != "negative_prompt"}

    def test_positive_matches_the_combined_node(self):
        combined = droptags.MinesPromptPasses.build_texts(**self.inputs)
        self.assertEqual(droptags.MinesPromptPositive.build_texts(**self.positive_inputs()), combined[:4])

    def test_positive_has_four_outputs_and_no_negative_input(self):
        node = droptags.MinesPromptPositive
        self.assertNotIn("negative_prompt", node.INPUT_TYPES()["required"])
        self.assertEqual(len(node.RETURN_TYPES), 4)
        clip = FakeClip()
        self.assertEqual(len(node().encode(clip, **{**self.positive_inputs(), "drop_tags": ""})), 4)
        self.assertEqual(clip.encoded, ["q, s, a, b", "q, t, a, b"])

    def negative_inputs(self, **over):
        base = dict(drop_tags="", drop_first_pass=False, drop_hires=False, drop_face=False, drop_hands=False,
                    negative_prompt=" b, bad, ")
        return {**base, **over}

    def test_negative_without_drops_matches_the_combined_node(self):
        texts = droptags.MinesPromptNegative.build_texts(**self.negative_inputs())
        self.assertEqual(texts, ("b, bad",) * 4)
        self.assertEqual(texts[0], droptags.MinesPromptPasses.build_texts(**self.inputs)[4])

    def test_negative_drops_per_pass(self):
        texts = droptags.MinesPromptNegative.build_texts(
            **self.negative_inputs(drop_tags="b", drop_hires=True, drop_hands=True))
        self.assertEqual(texts, ("b, bad", "bad", "b, bad", "bad"))

    def test_negative_identical_passes_encode_once(self):
        clip = FakeClip()
        result = droptags.MinesPromptNegative().encode(clip, **self.negative_inputs(drop_tags="b", drop_hires=True))
        self.assertEqual(len(result), 4)
        self.assertEqual(clip.encoded, ["b, bad", "bad"])

    def test_negative_inputs_match_the_signature(self):
        names = list(droptags.MinesPromptNegative.INPUT_TYPES()["required"])
        self.assertEqual(names[0], "clip")
        droptags.MinesPromptNegative.build_texts(**{n: self.negative_inputs()[n] for n in names[1:]})


class PassEncodeTests(unittest.TestCase):
    """The per-pass node that replaces prompt per pass at queue time must encode the same texts."""
    inputs = PromptPassesTests.inputs

    def pass_text(self, style_number, drop, prompt=None):
        i = self.inputs
        return droptags.MinesPassEncode.build_text(i["quality"], i[f"style_{style_number}"],
                                                   i["prompt"] if prompt is None else prompt, i["drop_tags"], drop)

    def test_matches_prompt_per_pass(self):
        i = self.inputs
        combined = droptags.MinesPromptPasses.build_texts(**i)
        styles = (1, i["hires_style"], i["face_style"], i["hand_style"])
        drops = (i["drop_first_pass"], i["drop_hires"], i["drop_face"], i["drop_hands"])
        self.assertEqual(tuple(self.pass_text(s, d) for s, d in zip(styles, drops)), combined[:4])
        negative = droptags.MinesPassEncode.build_text("", "", i["negative_prompt"], "", False)
        self.assertEqual(negative, combined[4])

    def test_matches_negative_prompt(self):
        texts = droptags.MinesPromptNegative.build_texts("bad", False, True, False, True, " a, bad, ")
        each = tuple(droptags.MinesPassEncode.build_text("", "", " a, bad, ", "bad", d) for d in (False, True, False, True))
        self.assertEqual(texts, each)

    def test_inputs_match_the_signature(self):
        names = list(droptags.MinesPassEncode.INPUT_TYPES()["required"])
        self.assertEqual(names, ["clip", "quality", "style", "prompt", "drop_tags", "drop"])


if __name__ == "__main__":
    unittest.main()
