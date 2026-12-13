"""Regression tests for macro/micro audio playback URLs."""
from __future__ import annotations

import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from fastapi.testclient import TestClient

import api
from core.asr import ASRConfig, ASRResult, ASRSegment
from core.pipeline import STORAGE_AUDIO_DIR


class FakeTranscriptionEngine:
    def transcribe(self, _path: str) -> ASRResult:
        return ASRResult(
            status="success",
            segments=[ASRSegment(segment_id="seg-001", start=0.0, end=0.5, text=" gross finding")],
            model="fake",
            config=ASRConfig(),
            elapsed_seconds=0.01,
        )


class TranscriptionAudioPlaybackTests(unittest.TestCase):
    def test_macro_micro_transcription_persists_playable_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "micro.wav"
            with wave.open(str(source), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16_000)
                handle.writeframes(struct.pack("<h", 0) * 8000)

            result = api._run_transcription(
                FakeTranscriptionEngine(),
                source,
                "micro",
                request=None,
            )

            self.assertEqual(result["status"], "success")
            url = result["data"]["audio_url"]
            self.assertTrue(url.startswith("/storage/audio/micro-"), url)
            stored = Path(STORAGE_AUDIO_DIR) / url.split("/storage/audio/", 1)[1]
            try:
                self.assertTrue(stored.is_file())
                self.assertEqual(stored.read_bytes()[:4], b"RIFF")
                response = TestClient(api.app).get(url)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.content.startswith(b"RIFF"))
            finally:
                shutil.rmtree(stored.parent, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
