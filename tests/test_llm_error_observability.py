"""Safe Pass A observability tests: classification, diagnostics, fallback."""
from __future__ import annotations

import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from core.llm.client import LLMError, OllamaClient, OllamaConfig
from core.llm.preprocessing import run_pass_a
from core.llm.service import extract_clinical_info_result
from core.pathology_schema import ColoStructExtraction


class _Response:
    def __init__(self, body: bytes):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self._body


def _client() -> OllamaClient:
    return OllamaClient(OllamaConfig(timeout_seconds=180))


def _http_error(code: int) -> HTTPError:
    return HTTPError("http://127.0.0.1:11434/api/chat", code, "err", {}, io.BytesIO(b""))


class _FakePassAClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.config = SimpleNamespace(model="qwen3:8b", timeout_seconds=180)

    def generate_json(self, *, system: str, user: str, **kwargs):
        self.calls.append({"system": system, "user": user, "kwargs": kwargs})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _pass_b_response() -> dict:
    keys = (
        "tumour_site",
        "operative_procedure",
        "tumour_dimension",
        "tumour_perforation",
        "relation_to_anterior_peritoneal_reflection",
        "plane_of_mesorectal_excision",
        "histological_tumour_type",
        "histological_tumour_grade",
        "extent_of_invasion",
        "lymphatic_and_venous_invasion",
        "perineural_invasion",
        "lymph_node_status",
        "tumour_deposits",
        "proximal_and_distal_margins",
        "circumferential_margin",
    )
    return {"fields": {key: {"value": None, "evidence": []} for key in keys}}


def _pass_a_response() -> dict:
    return {
        "corrected_segments": [
            {"segment_id": "seg-001", "corrected_text": "original text"}
        ],
        "override_logs": [],
    }


class LLMErrorClassificationTests(unittest.TestCase):
    def test_http_error_status_is_classified(self):
        with patch("core.llm.client.urlopen", side_effect=_http_error(503)):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "http_error")
        self.assertEqual(caught.exception.http_status, 503)

    def test_url_timeout_is_classified(self):
        with patch(
            "core.llm.client.urlopen",
            side_effect=URLError(TimeoutError("slow")),
        ):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "timeout")

    def test_connection_error_is_classified(self):
        with patch(
            "core.llm.client.urlopen",
            side_effect=URLError(ConnectionResetError("reset")),
        ):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "connection")

    def test_invalid_http_json_is_classified(self):
        with patch("core.llm.client.urlopen", return_value=_Response(b"not-json")):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "invalid_http_json")

    def test_invalid_model_json_is_classified(self):
        body = json.dumps({"message": {"content": "not-json"}}).encode()
        with patch("core.llm.client.urlopen", return_value=_Response(body)):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "invalid_model_json")

    def test_non_object_model_json_is_classified(self):
        body = json.dumps({"message": {"content": "[1,2]"}}).encode()
        with patch("core.llm.client.urlopen", return_value=_Response(body)):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "json_not_object")

    def test_empty_message_is_classified(self):
        body = json.dumps({"message": {"content": ""}}).encode()
        with patch("core.llm.client.urlopen", return_value=_Response(body)):
            with self.assertRaises(LLMError) as caught:
                _client().generate_json(system="s", user="u")
        self.assertEqual(caught.exception.kind, "empty_message")

    def test_default_llm_error_is_unknown(self):
        self.assertEqual(LLMError("x").kind, "unknown")

    def test_valid_call_records_internal_http_timing(self):
        body = json.dumps({"message": {"content": '{"ok": 1}'}}).encode()
        client = _client()
        with patch("core.llm.client.urlopen", return_value=_Response(body)):
            result = client.generate_json(system="s", user="u")
        self.assertEqual(result, {"ok": 1})
        timing = client.last_timing
        self.assertFalse(timing["stream"])
        self.assertIsNone(timing["connect_ms"])
        self.assertIsNone(timing["ttfb_ms"])
        self.assertIsInstance(timing["awaiting_headers_ms"], int)
        self.assertIsInstance(timing["body_read_ms"], int)
        self.assertIsInstance(timing["http_json_parse_ms"], int)
        self.assertIsInstance(timing["model_json_parse_ms"], int)
        self.assertIsInstance(timing["total_ms"], int)
        self.assertEqual(timing["phase"], "complete")

    def test_ollama_native_metrics_are_converted_to_ms(self):
        body = json.dumps(
            {
                "message": {"content": '{"ok": 1}'},
                "load_duration": 1_500_000_000,
                "prompt_eval_count": 123,
                "prompt_eval_duration": 2_000_000,
                "eval_count": 45,
                "eval_duration": 3_500_000_000,
                "total_duration": 5_000_000_000,
            }
        ).encode()
        client = _client()
        with patch("core.llm.client.urlopen", return_value=_Response(body)):
            client.generate_json(system="s", user="u")
        native = client.last_timing["ollama"]
        self.assertEqual(native["load_duration_ms"], 1500)
        self.assertEqual(native["prompt_eval_count"], 123)
        self.assertEqual(native["prompt_eval_duration_ms"], 2)
        self.assertEqual(native["eval_count"], 45)
        self.assertEqual(native["eval_duration_ms"], 3500)
        self.assertEqual(native["total_duration_ms"], 5000)

    def test_missing_ollama_native_metrics_are_null(self):
        body = json.dumps({"message": {"content": '{"ok": 1}'}}).encode()
        client = _client()
        with patch("core.llm.client.urlopen", return_value=_Response(body)):
            client.generate_json(system="s", user="u")
        native = client.last_timing["ollama"]
        for key in (
            "load_duration_ms",
            "prompt_eval_duration_ms",
            "eval_duration_ms",
            "total_duration_ms",
        ):
            self.assertIsNone(native[key])
        self.assertIsNone(native["prompt_eval_count"])
        self.assertIsNone(native["eval_count"])

    def test_timeout_records_awaiting_headers_stage(self):
        client = _client()
        with patch(
            "core.llm.client.urlopen",
            side_effect=URLError(TimeoutError("slow")),
        ):
            with self.assertRaises(LLMError):
                client.generate_json(system="s", user="u")
        self.assertEqual(client.last_timing["failure_stage"], "awaiting_headers")
        self.assertIsNone(client.last_timing["body_read_ms"])
        self.assertIsNone(client.last_timing["ttfb_ms"])

    def test_pass_a_structure_error_is_classified(self):
        client = _FakePassAClient([{"corrected_segments": [], "override_logs": []}])
        with self.assertRaises(LLMError) as caught:
            run_pass_a(
                [{"segment_id": "seg-001", "text": "original text"}], client
            )
        self.assertEqual(caught.exception.kind, "pass_a_structure")


class PassADiagnosticsTests(unittest.TestCase):
    def test_failed_pass_a_records_safe_diagnostics_and_fallback(self):
        client = _FakePassAClient(
            [
                LLMError("upstream problem", kind="http_error", http_status=503),
                _pass_b_response(),
            ]
        )
        result = extract_clinical_info_result(
            clean_segments=[{"segment_id": "seg-001", "text": "original text"}],
            client=client,
        )
        stage = {s.stage: s for s in result.diagnostics.stages}["pass_a"]
        self.assertEqual(stage.status, "failed")
        self.assertEqual(stage.error_code, "PASS_A_FAILED")
        self.assertEqual(stage.error_kind, "http_error")
        self.assertEqual(stage.http_status, 503)
        self.assertTrue(stage.fallback_used)
        self.assertEqual(stage.input_segment_count, 1)
        self.assertEqual(stage.model, "qwen3:8b")
        self.assertEqual(stage.timeout_seconds, 180)
        self.assertTrue(stage.prompt_sha256)
        self.assertEqual(stage.warnings, ["LLMError"])
        self.assertIsInstance(result.extraction, ColoStructExtraction)

    def test_successful_pass_a_records_model_and_timing(self):
        client = _FakePassAClient([_pass_a_response(), _pass_b_response()])
        result = extract_clinical_info_result(
            clean_segments=[{"segment_id": "seg-001", "text": "original text"}],
            client=client,
        )
        stage = {s.stage: s for s in result.diagnostics.stages}["pass_a"]
        self.assertEqual(stage.status, "success")
        self.assertGreaterEqual(stage.elapsed_ms, 0)
        self.assertEqual(stage.input_segment_count, 1)
        self.assertFalse(stage.fallback_used)
        self.assertEqual(stage.error_kind, None)
        self.assertEqual(stage.model, "qwen3:8b")
        self.assertEqual(stage.timeout_seconds, 180)
        self.assertTrue(stage.prompt_sha256)


if __name__ == "__main__":
    unittest.main()
