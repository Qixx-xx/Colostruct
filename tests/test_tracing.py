"""Tracing tests: ID linkage, hashes, artifact serialization, real pipeline wiring."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.asr import ASRConfig, ASRResult, ASRSegment
from core.llm.client import LLMError
from core.llm.result import AGroupResult
from core.pipeline import process_case_real
from core.tracing import PipelineTrace, detect_code_version, hash_payload


def _write_tone(path: Path) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 1600)


def _pass_a_response(text: str) -> dict:
    return {
        "corrected_segments": [{"segment_id": "seg-001", "corrected_text": text}],
        "override_logs": [],
    }


def _all_fields() -> dict:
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
    return {key: {"value": None, "evidence": []} for key in keys}


class _FakeASREngine:
    def transcribe(self, path: str) -> ASRResult:
        text = "the tumour is in the right colon"
        return ASRResult(
            status="success",
            segments=[ASRSegment(segment_id="seg-001", start=0.0, end=1.0, text=text)],
            model="fake-asr",
            config=ASRConfig(),
            elapsed_seconds=0.01,
        )


class _FakeLLM:
    def __init__(self):
        self.calls = 0

    def generate_json(self, *, system, user, **kwargs):
        self.calls += 1
        if self.calls == 1:
            return _pass_a_response("the tumour is in the right colon")
        fields = _all_fields()
        fields["tumour_site"] = {
            "value": "right colon",
            "evidence": [
                {"segment_id": "seg-001", "quote": "the tumour is in the right colon"}
            ],
        }
        return {"fields": fields}


class _FakeFallbackLLM:
    def __init__(self):
        self.calls = 0

    def generate_json(self, *, system, user, **kwargs):
        self.calls += 1
        if self.calls == 1:
            raise LLMError("simulated timeout", kind="timeout")
        return {"fields": _all_fields()}


class _FakePassBOnlyLLM:
    def generate_json(self, *, system, user, **kwargs):
        return {"fields": _all_fields()}


class TracingTests(unittest.TestCase):
    def test_code_version_is_detected_in_worktree(self):
        self.assertNotEqual(detect_code_version(), "unknown")

    def test_ids_are_unique_and_stages_link_to_pipeline(self):
        trace = PipelineTrace(code_version="test-sha")
        first = trace.add_stage(stage_name="asr", status="success")
        second = trace.add_stage(
            stage_name="pass_a",
            status="success",
            parent_stage_run_id=first,
        )
        self.assertTrue(trace.request_id.startswith("req-"))
        self.assertTrue(trace.pipeline_run_id.startswith("pipe-"))
        self.assertNotEqual(first, second)
        self.assertEqual(trace.stages[0].pipeline_run_id, trace.pipeline_run_id)
        self.assertEqual(trace.stages[1].parent_stage_run_id, first)
        self.assertEqual(trace.stage_id("asr"), first)

    def test_hashes_and_trace_do_not_contain_source_text(self):
        marker = "PATIENT_SECRET_SENTINEL"
        trace = PipelineTrace(code_version="test-sha")
        trace.add_stage(
            stage_name="pass_a",
            status="success",
            input_sha256=hash_payload({"text": marker}),
            output_sha256=hash_payload({"text": marker}),
        )
        serialized = json.dumps(trace.to_dict(), ensure_ascii=False)
        self.assertNotIn(marker, serialized)
        self.assertIn(trace.pipeline_run_id, serialized)
        self.assertEqual(
            trace.stages[0].input_sha256,
            trace.stages[0].output_sha256,
        )

    def test_trace_artifact_is_json_and_round_trips(self):
        with tempfile.TemporaryDirectory() as td:
            trace = PipelineTrace(
                code_version="test-sha",
                case_metadata={
                    "report_id": "36800",
                    "mapping_confidence": "high",
                    "mapping_uncertainty": ["identity only, not clinical Gold"],
                    "clinical_gold": False,
                },
            )
            trace.add_stage(
                stage_name="summary",
                status="success",
                details={
                    "model_calls": 1,
                    "fallback_used": False,
                    "final_assembly_mode": "model_only",
                },
            )
            path = trace.write(Path(td) / "trace.json")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["schema_version"], "pipeline_trace/v1")
            self.assertEqual(data["pipeline_run_id"], trace.pipeline_run_id)
            self.assertEqual(data["case_metadata"]["mapping_confidence"], "high")
            self.assertFalse(data["case_metadata"]["clinical_gold"])
            self.assertEqual(len(data["stages"]), 1)
            self.assertEqual(data["stages"][0]["details"]["model_calls"], 1)

    def test_real_pipeline_wiring_records_all_stages(self):
        with tempfile.TemporaryDirectory() as td:
            media = Path(td) / "tone.wav"
            _write_tone(media)
            trace = PipelineTrace(code_version="test-sha")
            with patch(
                "core.pipeline.STORAGE_AUDIO_DIR",
                Path(td) / "storage" / "audio",
            ):
                payload = process_case_real(
                    [str(media)],
                    asr_engine=_FakeASREngine(),
                    llm_client=_FakeLLM(),
                    trace=trace,
                )
            names = [stage.stage_name for stage in trace.stages]
            self.assertEqual(names, ["asr", "pass_a", "pass_b", "audit"])
            self.assertTrue(payload["fields"])
            self.assertEqual(trace.stages[0].status, "success")
            self.assertEqual(trace.stages[1].status, "success")
            self.assertEqual(trace.stages[1].parent_stage_run_id, trace.stages[0].stage_run_id)
            self.assertEqual(trace.stages[2].parent_stage_run_id, trace.stages[1].stage_run_id)
            self.assertEqual(trace.stages[3].parent_stage_run_id, trace.stages[2].stage_run_id)
            self.assertTrue(all(s.input_sha256 for s in trace.stages))
            self.assertTrue(all(s.output_sha256 for s in trace.stages))

    def test_fallback_and_skipped_statuses_are_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            media = Path(td) / "tone.wav"
            _write_tone(media)
            fallback_trace = PipelineTrace(code_version="test-sha")
            with patch(
                "core.pipeline.STORAGE_AUDIO_DIR",
                Path(td) / "storage" / "audio",
            ):
                process_case_real(
                    [str(media)],
                    asr_engine=_FakeASREngine(),
                    llm_client=_FakeFallbackLLM(),
                    trace=fallback_trace,
                )
            pass_a = next(s for s in fallback_trace.stages if s.stage_name == "pass_a")
            self.assertEqual(pass_a.status, "fallback")
            self.assertTrue(pass_a.fallback_used)
            self.assertEqual(pass_a.error_kind, "timeout")

            skip_trace = PipelineTrace(code_version="test-sha")
            with patch(
                "core.pipeline.STORAGE_AUDIO_DIR",
                Path(td) / "storage2" / "audio",
            ):
                process_case_real(
                    [str(media)],
                    asr_engine=_FakeASREngine(),
                    llm_client=_FakePassBOnlyLLM(),
                    skip_pass_a=True,
                    trace=skip_trace,
                )
            skipped = next(s for s in skip_trace.stages if s.stage_name == "pass_a")
            self.assertEqual(skipped.status, "skipped")

    def test_api_writes_unique_trace_artifact_without_response_change(self):
        import api

        with tempfile.TemporaryDirectory() as td:
            with patch.dict(os.environ, {"COLOSTRUCT_TRACE_DIR": td}):
                client = TestClient(api.app)
                with patch("api._get_engine", return_value=object()), patch(
                    "api._run_diagnosis",
                    return_value=api._module(
                        "success",
                        {
                            "audio_url": "",
                            "clean_segments": [],
                            "fields": {},
                            "override_logs": [],
                            "has_block": False,
                        },
                    ),
                ):
                    first = client.post(
                        "/api/process",
                        files={"diag_audio": ("d.wav", b"x", "audio/wav")},
                    )
                    second = client.post(
                        "/api/process",
                        files={"diag_audio": ("d.wav", b"x", "audio/wav")},
                    )
            self.assertEqual(first.status_code, 200)
            self.assertEqual(second.status_code, 200)
            files = list(Path(td).glob("*.json"))
            self.assertEqual(len(files), 2)
            records = [json.loads(p.read_text(encoding="utf-8")) for p in files]
            ids = {record["pipeline_run_id"] for record in records}
            self.assertEqual(len(ids), 2)
            self.assertIn("diagnosis", first.json())
            self.assertTrue(all(record["stages"] for record in records))
            self.assertTrue(all(record["stages"][0]["stage_name"] == "summary" for record in records))


if __name__ == "__main__":
    unittest.main()
