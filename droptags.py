import re


def _split(line):
    """Split a prompt line at commas that are not inside unescaped parentheses."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(line):
        char = line[i]
        if char == "\\":
            i += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        elif char == "," and depth == 0:
            parts.append(line[start:i])
            start = i + 1
        i += 1
    parts.append(line[start:])
    return parts


def _key(tag):
    """The form tags are compared in: no case, weight, escapes or closing period."""
    tag = tag.strip().rstrip(".").strip()
    weighted = re.fullmatch(r"\((.*):\s*-?[\d.]+\)", tag)
    if weighted:
        tag = weighted.group(1)
    tag = tag.replace("\\(", "(").replace("\\)", ")")
    return " ".join(tag.lower().split())


class MinesDropTags:
    """Removes whole tags from a prompt. Everything else is passed on as written."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "text": ("STRING", {"multiline": True, "default": ""}),
                "tags": ("STRING", {"multiline": True, "placeholder": "tags to drop, separated by commas", "default": ""}),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("text",)
    FUNCTION = "drop"

    def drop(self, text, tags):
        unwanted = {_key(tag) for line in tags.splitlines() for tag in _split(line)} - {""}
        lines = []
        for line in text.split("\n"):
            parts = _split(line)
            kept = [part for part in parts if _key(part) not in unwanted]
            if len(kept) == len(parts):
                lines.append(line)
                continue
            if not any(part.strip() for part in kept):
                continue
            result = ",".join(kept)
            # A dropped first tag must not leave its separator's space behind.
            if _key(parts[0]) in unwanted:
                result = result.lstrip()
            # Keep the sentence closed when its last tag is dropped.
            last = parts[-1].rstrip()
            if _key(parts[-1]) in unwanted and last.endswith(".") and not result.rstrip().endswith("."):
                result = result.rstrip() + "."
            lines.append(result)
        return ("\n".join(lines),)


class MinesPromptPasses:
    """Encodes the prompt for each pass, with the listed tags dropped from the passes that are switched on."""

    @classmethod
    def INPUT_TYPES(cls):
        text = lambda name: ("STRING", {"multiline": True, "placeholder": name, "default": ""})
        style = ("INT", {"default": 1, "min": 1, "max": 2})
        switch = ("BOOLEAN", {"default": False})
        return {
            "required": {
                "clip": ("CLIP",),
                "drop_tags": text("tags to drop from the positive prompt, separated by commas"),
                "drop_first_pass": switch,
                "drop_hires": switch,
                "drop_face": switch,
                "drop_hands": switch,
                "quality": text("quality"),
                "style_1": text("style 1"),
                "style_2": text("style 2"),
                "prompt": text("positive prompt"),
                "negative_prompt": text("negative prompt"),
                "hires_style": style,
                "face_style": style,
                "hand_style": style,
            },
        }

    RETURN_TYPES = ("CONDITIONING",) * 5
    RETURN_NAMES = ("first pass", "hires", "face", "hands", "negative")
    FUNCTION = "encode"

    @staticmethod
    def _clean(text):
        return text.strip().rstrip(",").strip()

    @classmethod
    def build_texts(cls, drop_tags, drop_first_pass, drop_hires, drop_face, drop_hands, quality, style_1, style_2,
                    prompt, negative_prompt, hires_style, face_style, hand_style):
        """The five texts, in output order. The first pass always uses style 1."""
        filtered = MinesDropTags().drop(prompt, drop_tags)[0]
        passes = ((1, drop_first_pass), (hires_style, drop_hires), (face_style, drop_face), (hand_style, drop_hands))
        texts = []
        for style, drop in passes:
            parts = (quality, (style_1, style_2)[style - 1], filtered if drop else prompt)
            texts.append(", ".join(part for part in map(cls._clean, parts) if part))
        return (*texts, cls._clean(negative_prompt))

    def encode(self, clip, **inputs):
        if clip is None:
            raise RuntimeError("clip input is None")
        encoded = {}
        results = []
        for text in self.build_texts(**inputs):
            # Identical passes share one encode.
            if text not in encoded:
                encoded[text] = clip.encode_from_tokens_scheduled(clip.tokenize(text))
            results.append(encoded[text])
        return tuple(results)


class MinesPromptPositive(MinesPromptPasses):
    """The positive half of prompt per pass: the four positive passes, with the listed tags dropped from the ones switched on."""

    @classmethod
    def INPUT_TYPES(cls):
        required = dict(super().INPUT_TYPES()["required"])
        del required["negative_prompt"]
        return {"required": required}

    RETURN_TYPES = ("CONDITIONING",) * 4
    RETURN_NAMES = ("first pass", "hires", "face", "hands")

    @classmethod
    def build_texts(cls, drop_tags, drop_first_pass, drop_hires, drop_face, drop_hands, quality, style_1, style_2,
                    prompt, hires_style, face_style, hand_style):
        """The four positive texts, in output order."""
        return super().build_texts(drop_tags, drop_first_pass, drop_hires, drop_face, drop_hands, quality, style_1,
                                   style_2, prompt, "", hires_style, face_style, hand_style)[:4]


class MinesPromptNegative:
    """The negative half of prompt per pass: the negative prompt for each pass, with the listed tags dropped from the passes that are switched on."""

    @classmethod
    def INPUT_TYPES(cls):
        switch = ("BOOLEAN", {"default": False})
        return {
            "required": {
                "clip": ("CLIP",),
                "drop_tags": ("STRING", {"multiline": True, "placeholder": "tags to drop from the negative prompt, separated by commas", "default": ""}),
                "drop_first_pass": switch,
                "drop_hires": switch,
                "drop_face": switch,
                "drop_hands": switch,
                "negative_prompt": ("STRING", {"multiline": True, "placeholder": "negative prompt", "default": ""}),
            },
        }

    RETURN_TYPES = ("CONDITIONING",) * 4
    RETURN_NAMES = ("first pass", "hires", "face", "hands")
    FUNCTION = "encode"

    @staticmethod
    def build_texts(drop_tags, drop_first_pass, drop_hires, drop_face, drop_hands, negative_prompt):
        """The four negative texts, in output order."""
        filtered = MinesDropTags().drop(negative_prompt, drop_tags)[0]
        clean = MinesPromptPasses._clean
        return tuple(clean(filtered if drop else negative_prompt)
                     for drop in (drop_first_pass, drop_hires, drop_face, drop_hands))

    def encode(self, clip, **inputs):
        if clip is None:
            raise RuntimeError("clip input is None")
        encoded = {}
        results = []
        for text in self.build_texts(**inputs):
            # Identical passes share one encode.
            if text not in encoded:
                encoded[text] = clip.encode_from_tokens_scheduled(clip.tokenize(text))
            results.append(encoded[text])
        return tuple(results)


class MinesPassEncode:
    """Encodes the text of one pass: quality, style and prompt, with the listed tags dropped when drop is on.

    web/prompt_passes_split.js puts one of these in place of each used output of prompt per pass when a run is
    queued, so a pass only depends on the fields it reads."""

    @classmethod
    def INPUT_TYPES(cls):
        text = ("STRING", {"multiline": True, "default": ""})
        return {
            "required": {
                "clip": ("CLIP",),
                "quality": text,
                "style": text,
                "prompt": text,
                "drop_tags": text,
                "drop": ("BOOLEAN", {"default": False}),
            },
        }

    RETURN_TYPES = ("CONDITIONING",)
    FUNCTION = "encode"

    @staticmethod
    def build_text(quality, style, prompt, drop_tags, drop):
        if drop:
            prompt = MinesDropTags().drop(prompt, drop_tags)[0]
        clean = MinesPromptPasses._clean
        return ", ".join(part for part in map(clean, (quality, style, prompt)) if part)

    def encode(self, clip, **inputs):
        if clip is None:
            raise RuntimeError("clip input is None")
        text = self.build_text(**inputs)
        return (clip.encode_from_tokens_scheduled(clip.tokenize(text)),)
