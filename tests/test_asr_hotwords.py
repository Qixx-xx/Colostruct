"""A5 hotword prompt tests: lexicon builder, pipeline resolution, prompt ids."""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from core.asr_hf_whisper import HFWhisperBackend
from core.hotwords import build_hotword_prompt
from core.pipeline import _resolve_hotword_prompt

ROOT = Path(__file__).resolve().parents[1]
LEXICON = ROOT / "data" / "HOTWORDS.csv"


class FakeIds:
    def __init__(self):
        self.shape = (1, 2)
        self.device = None

    def to(self, device):
        self.device = device
        return self


class FakeProcessor:
    def __init__(self):
        self.calls = []

    def get_prompt_ids(self, text, return_tensors="pt"):
        self.calls.append((text, return_tensors))
        return FakeIds()


class HotwordPromptTests(unittest.TestCase):
    def test_prompt_contains_colorectal_terms_only(self):
        prompt = build_hotword_prompt(LEXICON, language="en")
        self.assertTrue(prompt.startswith("Colorectal pathology report."))
        for term in (
            "Sigmoid colon",
            "Circumferential margin",
            "Perineural invasion",
            "Tumour deposits",
            "Tumour perforation",
        ):
            self.assertIn(term, prompt)
        self.assertNotIn("Heart", prompt)
        self.assertLessEqual(len(prompt), 750)

    def test_chinese_prompt_uses_standard_names(self):
        prompt = build_hotword_prompt(LEXICON, language="zh")
        self.assertIn("乙状结肠", prompt)
        self.assertIn("环周切缘", prompt)

    def test_missing_lexicon_raises(self):
        with self.assertRaises(FileNotFoundError):
            build_hotword_prompt(ROOT / "data" / "missing.csv")

    def test_max_chars_is_respected(self):
        prompt = build_hotword_prompt(LEXICON, max_chars=200)
        self.assertLessEqual(len(prompt), 200)


class PipelinePromptResolutionTests(unittest.TestCase):
    def test_disabled_returns_none(self):
        with patch.dict(os.environ, {"WHISPER_HOTWORDS": "0"}, clear=False):
            self.assertIsNone(_resolve_hotword_prompt("en"))

    def test_enabled_builds_prompt(self):
        with patch.dict(
            os.environ,
            {
                "WHISPER_HOTWORDS": "1",
                "WHISPER_HOTWORDS_PATH": str(LEXICON),
                "WHISPER_HOTWORDS_CATEGORY": "结直肠病理",
            },
            clear=False,
        ):
            prompt = _resolve_hotword_prompt("en")
            self.assertIsNotNone(prompt)
            self.assertIn("Sigmoid colon", prompt)

    def test_explicit_prompt_wins(self):
        with patch.dict(
            os.environ,
            {"WHISPER_HOTWORDS": "0", "WHISPER_INITIAL_PROMPT": "explicit prompt"},
            clear=False,
        ):
            self.assertEqual(_resolve_hotword_prompt("en"), "explicit prompt")


class HFBackendPromptTests(unittest.TestCase):
    def test_prompt_ids_are_moved_to_device(self):
        backend = HFWhisperBackend(device="cuda", language="en")
        processor = FakeProcessor()
        backend._processor = processor
        backend._effective_device = "cuda"
        backend._initial_prompt = "pathology terms"
        ids = backend._get_prompt_ids()
        self.assertIsInstance(ids, FakeIds)
        self.assertEqual(ids.device, "cuda")
        self.assertEqual(processor.calls[0][0], "pathology terms")

    def test_no_prompt_returns_none(self):
        backend = HFWhisperBackend(device="cuda", language="en")
        backend._processor = FakeProcessor()
        backend._initial_prompt = None
        self.assertIsNone(backend._get_prompt_ids())
