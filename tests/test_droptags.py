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


if __name__ == "__main__":
    unittest.main()
