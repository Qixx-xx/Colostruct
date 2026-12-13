"""API contract tests for the optional summary_report stage.

These tests use the FastAPI TestClient and patch the expensive diagnosis and
report functions. They verify that summary generation is isolated from the
diagnosis result and that all three summary states are represented.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import api

from core.llm.report_generation import (
    GeneratedClinicalReport,
    ReportGenerationTrace,
    ReportModelCallTrace,
    ReportSectionProvenance,
)
from core.llm.report_generation_v2 import GeneratedClinicalReportV2, StructuredDiagnosis
from core.pathology_schema import FieldModel, PATHOLOGY_FIELD_KEYS
from core.tracing import PipelineTrace


def _diagnosis_payload() -> dict:
    return {
        "audio_url": "/storage/audio/case/stitched.wav",
        "clean_segments": [
            {"segment_id": "seg-001", "start": 0.0, "end": 1.0, "text": "text"},
        ],
        "fields": {
            "tumour_site": {
                "value": "colon",
                "evidence": [{"segment_id": "seg-001", "quote": "text"}],
                "status": "populated",
                "validation_msg": None,
            }
        },
        "override_logs": [],
        "has_block": False,
    }


def _report_payload() -> dict:
    return {
        "schema_version": "generated_report/v1",
        "title": "Summary",
        "sections": [
            {
                "heading": "Case Summary",
                "body": "Summary body.",
                "source_segment_ids": ["seg-001"],
                "field_keys": ["tumour_site"],
                "uncertainty": None,
            }
        ],
        "missing_information": [],
        "conflicts": [],
    }


class SummaryReportApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def test_summary_stage_persists_safe_call_details(self):
        report = GeneratedClinicalReport.model_validate(_report_payload())
        fake_trace = ReportGenerationTrace(
            report=report,
            raw_response={},
            model="qwen3:8b",
            elapsed_seconds=1.0,
            model_call_traces=(
                ReportModelCallTrace(
                    call_index=1,
                    call_reason="primary",
                    status="success",
                    elapsed_ms=10,
                    model="qwen3:8b",
                    prompt_sha256="a" * 64,
                    prompt_chars=100,
                    input_sha256="b" * 64,
                    output_sha256="c" * 64,
                    validation_result="passed",
                ),
            ),
            model_calls=1,
            fallback_used=False,
            final_assembly_mode="model_only",
            section_provenance=(
                ReportSectionProvenance(
                    heading="Case Summary",
                    source="generated_by_model",
                    model_call_index=1,
                ),
            ),
        )
        trace = PipelineTrace()
        with patch(
            "core.llm.report_generation_v2.generate_clinical_report_v2_trace",
            return_value=fake_trace,
        ):
            data = api._run_summary(_diagnosis_payload(), trace=trace)
        self.assertEqual(data["title"], "Summary")
        summary_stage = next(s for s in trace.stages if s.stage_name == "summary")
        self.assertEqual(summary_stage.details["model_calls"], 1)
        self.assertFalse(summary_stage.details["fallback_used"])
        self.assertEqual(summary_stage.details["calls"][0]["call_reason"], "primary")
        self.assertEqual(
            summary_stage.details["section_provenance"][0]["source"],
            "generated_by_model",
        )
        self.assertNotIn("Summary body.", str(summary_stage.details))

    def test_v2_report_data_is_preserved_in_api(self):
        report = GeneratedClinicalReportV2(
            title="V2 Summary",
            structured_diagnosis=StructuredDiagnosis(
                fields={key: FieldModel() for key in PATHOLOGY_FIELD_KEYS},
            ),
            sections=[],
        )
        fake_trace = ReportGenerationTrace(
            report=report,
            raw_response={},
            model="qwen3:8b",
            elapsed_seconds=1.0,
            model_calls=1,
            final_assembly_mode="model_narratives_plus_deterministic_structured_diagnosis",
            field_coverage={"populated_count": 0, "covered_count": 0, "coverage_ratio": 1.0},
            section_provenance=(
                ReportSectionProvenance(heading="Macroscopic Findings", source="generated_by_model"),
            ),
        )
        trace = PipelineTrace()
        with patch(
            "core.llm.report_generation_v2.generate_clinical_report_v2_trace",
            return_value=fake_trace,
        ):
            data = api._run_summary(_diagnosis_payload(), trace=trace)
        self.assertEqual(data["title"], "V2 Summary")
        self.assertEqual(data["structured_diagnosis"]["provenance"], "deterministic_audited_extraction")
        self.assertEqual(len(data["structured_diagnosis"]["fields"]), 15)
        self.assertEqual(data["section_provenance"]["Macroscopic Findings"], "generated_by_model")

    def _post(self, data: dict):
        with patch("api._get_engine", return_value=object()), patch(
            "api._run_diagnosis", return_value=api._module("success", _diagnosis_payload())
        ):
            return self.client.post(
                "/api/process",
                data=data,
                files={"diag_audio": ("diag.wav", b"not-audio", "audio/wav")},
            )

    def test_summary_success_is_independent_of_diagnosis(self):
        with patch("api._run_summary", return_value=_report_payload()):
            response = self._post({"generate_summary": "true"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["diagnosis"]["status"], "success")
        self.assertEqual(body["summary_report"]["status"], "success")
        self.assertEqual(
            body["summary_report"]["data"]["title"],
            "Summary",
        )
        self.assertEqual(body["status"], "success")

    def test_summary_failure_preserves_diagnosis(self):
        with patch("api._run_summary", side_effect=RuntimeError("summary failed")):
            response = self._post({"generate_summary": "true"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["diagnosis"]["status"], "success")
        self.assertEqual(body["summary_report"]["status"], "failed")
        self.assertEqual(body["status"], "partial")
        self.assertIsNone(body["diagnosis"]["error"])
        self.assertIsNotNone(body["diagnosis"]["data"])

    def test_summary_not_requested(self):
        response = self._post({})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["summary_report"]["status"], "not_requested")
        self.assertEqual(body["diagnosis"]["status"], "success")

    def test_summary_receives_macro_and_micro_sources(self):
        captured = {}

        def fake_summary(diag, macro=None, micro=None, **kwargs):
            captured["diag"] = diag
            captured["macro"] = macro
            captured["micro"] = micro
            return _report_payload()

        macro_data = {
            "clean_segments": [{"segment_id": "seg-001", "text": "gross finding"}],
            "text": "gross finding",
        }
        micro_data = {
            "clean_segments": [{"segment_id": "seg-001", "text": "micro finding"}],
            "text": "micro finding",
        }

        with patch("api._get_engine", return_value=object()), patch(
            "api._run_diagnosis", return_value=api._module("success", _diagnosis_payload())
        ), patch(
            "api._run_transcription",
            side_effect=lambda engine, path, case, **kwargs: api._module(
                "success", macro_data if case == "macro" else micro_data
            ),
        ), patch("api._run_summary", side_effect=fake_summary):
            response = self.client.post(
                "/api/process",
                data={"generate_summary": "true"},
                files={
                    "diag_audio": ("diag.wav", b"x", "audio/wav"),
                    "macro_audio": ("macro.wav", b"x", "audio/wav"),
                    "micro_audio": ("micro.wav", b"x", "audio/wav"),
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary_report"]["status"], "success")
        self.assertEqual(captured["macro"], macro_data)
        self.assertEqual(captured["micro"], micro_data)
        self.assertEqual(captured["diag"], _diagnosis_payload())

    def test_summary_requires_diagnosis(self):
        with patch("api._get_engine", return_value=object()), patch(
            "api._run_transcription", return_value=api._module("success", {"text": "x", "clean_segments": []})
        ):
            response = self.client.post(
                "/api/process",
                data={"generate_summary": "true"},
                files={"macro_audio": ("macro.wav", b"not-audio", "audio/wav")},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["summary_report"]["status"], "failed")
        self.assertEqual(body["macro"]["status"], "success")


if __name__ == "__main__":
    unittest.main()

