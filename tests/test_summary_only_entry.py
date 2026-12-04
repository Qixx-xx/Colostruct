"""Summary-only internal entry tests: hash validation and no ASR/Pass/B/Audit."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.llm.client import LLMError
from core.llm.report_generation import (
    GeneratedClinicalReport,
    ReportGenerationError,
    ReportGenerationTrace,
    ReportModelCallTrace,
    ReportSectionProvenance,
)
from core.llm.report_prompts import REPORT_SYSTEM


def _load_entry():
    path = Path(__file__).resolve().parents[1] / "scripts" / "summary_only_from_artifact.py"
    spec = importlib.util.spec_from_file_location("summary_only_entry", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class SummaryOnlyEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entry = _load_entry()

    def test_historical_input_hashes_and_counts_validate(self):
        result = self.entry.run_summary(
            input_path=self.entry.DEFAULT_INPUT,
            manifest_path=self.entry.DEFAULT_MANIFEST,
            execute=False,
        )
        self.assertFalse(result["execute"])
        self.assertEqual(
            result["counts"],
            {
                "diagnosis_segments": 11,
                "macro_segments": 27,
                "micro_segments": 19,
            },
        )
        self.assertEqual(result["payload_sha256"], "42ac0207755b7e57b9026467c46131248cbe06b5bd68c9097b35601e8a9c9d8b")
        self.assertEqual(result["planned_model_calls"], 0)
        self.assertEqual(
            result["modules_not_run"], ["asr", "pass_a", "pass_b", "audit"]
        )

    def test_summary_only_entry_uses_v2_generator(self):
        self.assertEqual(
            self.entry.generate_clinical_report_trace.__module__,
            "core.llm.report_generation_v2",
        )

    def test_tampered_input_fails_hash_validation(self):
        api = json.loads(self.entry.DEFAULT_INPUT.read_text(encoding="utf-8"))
        payload = self.entry.build_summary_payload(api)
        payload["diagnosis"]["clean_segments"][0]["text"] = "tampered"
        manifest = json.loads(self.entry.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            self.entry.validate_summary_payload(payload, manifest)

    def test_execute_uses_one_summary_call_and_writes_safe_trace(self):
        report = GeneratedClinicalReport(
            title="Summary",
            sections=[
                {
                    "heading": "Case Summary",
                    "body": "brief",
                    "source_segment_ids": ["diagnosis:seg-001"],
                    "field_keys": ["tumour_site"],
                    "uncertainty": None,
                }
            ],
            missing_information=[],
            conflicts=[],
        )
        fake = ReportGenerationTrace(
            report=report,
            raw_response={},
            model="qwen3:8b",
            elapsed_seconds=0.1,
            model_call_traces=(
                ReportModelCallTrace(
                    call_index=1,
                    call_reason="primary",
                    status="success",
                    elapsed_ms=100,
                    model="qwen3:8b",
                    prompt_sha256="a" * 64,
                    prompt_chars=100,
                    input_sha256="b" * 64,
                    output_sha256="c" * 64,
                    validation_result="passed",
                    timing={"stream": False, "connect_ms": None},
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
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry, "generate_clinical_report_trace", return_value=fake
            ) as called:
                result = self.entry.run_summary(
                    input_path=self.entry.DEFAULT_INPUT,
                    manifest_path=self.entry.DEFAULT_MANIFEST,
                    execute=True,
                    out_dir=Path(td),
                )
            self.assertEqual(called.call_count, 1)
            self.assertEqual(result["request_id"].startswith("req-"), True)
            trace = json.loads(
                (Path(td) / f"{result['pipeline_run_id']}.json").read_text(
                    encoding="utf-8"
                )
            )
            summary = next(s for s in trace["stages"] if s["stage_name"] == "summary")
            self.assertEqual(summary["details"]["model_calls"], 1)
            self.assertEqual(summary["details"]["calls"][0]["validation_result"], "passed")
            self.assertFalse(summary["details"]["fallback_used"])
            self.assertNotIn("brief", json.dumps(summary["details"], ensure_ascii=False))
            self.assertTrue((Path(td) / "summary_only_response.json").exists())
            self.assertTrue((Path(td) / "summary_only_metadata.json").exists())
            response = json.loads(
                (Path(td) / "summary_only_response.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                response["section_provenance"]["Case Summary"],
                "generated_by_model",
            )

    def test_execute_failure_writes_safe_failure_trace(self):
        exc = ReportGenerationError(
            "Report is missing required sections: Diagnosis / Conclusion"
        )
        setattr(
            exc,
            "report_model_call_traces",
            (
                ReportModelCallTrace(
                    call_index=1,
                    call_reason="primary",
                    status="success",
                    elapsed_ms=100,
                    model="qwen3:8b",
                    prompt_sha256="a" * 64,
                    prompt_chars=100,
                    input_sha256="b" * 64,
                    output_sha256="c" * 64,
                    validation_result="failed",
                    error_kind="missing_required_sections",
                ),
            ),
        )
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry,
                "generate_clinical_report_trace",
                side_effect=exc,
            ):
                with self.assertRaises(ReportGenerationError):
                    self.entry.run_summary(
                        input_path=self.entry.DEFAULT_INPUT,
                        manifest_path=self.entry.DEFAULT_MANIFEST,
                        execute=True,
                        out_dir=Path(td),
                    )
            files = {path.name for path in Path(td).iterdir()}
            self.assertIn("summary_failure.json", files)
            self.assertIn("summary_failure_metadata.json", files)
            trace_files = list(Path(td).glob("pipe-*.json"))
            self.assertEqual(len(trace_files), 1)
            trace = json.loads(trace_files[0].read_text(encoding="utf-8"))
            stage = trace["stages"][0]
            self.assertEqual(stage["status"], "failed")
            self.assertEqual(stage["details"]["failure_stage"], "final_validation")
            self.assertEqual(stage["details"]["error_type"], "ReportGenerationError")
            self.assertEqual(stage["details"]["calls"][0]["call_reason"], "primary")
            self.assertNotIn(
                "the tumour is in the right colon",
                json.dumps(stage["details"], ensure_ascii=False),
            )

    def test_timeout_failure_writes_failure_stage(self):
        exc = LLMError("timeout", kind="timeout")
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry,
                "generate_clinical_report_trace",
                side_effect=exc,
            ):
                with self.assertRaises(LLMError):
                    self.entry.run_summary(
                        input_path=self.entry.DEFAULT_INPUT,
                        manifest_path=self.entry.DEFAULT_MANIFEST,
                        execute=True,
                        out_dir=Path(td),
                    )
            failure = json.loads((Path(td) / "summary_failure.json").read_text(encoding="utf-8"))
            self.assertEqual(failure["failure_stage"], "http_response")
            self.assertEqual(failure["error_type"], "LLMError")
            self.assertEqual(failure["model_calls"], None)
            self.assertFalse((Path(td) / "summary_only_response.json").exists())

    def test_invalid_model_json_failure_stage(self):
        exc = LLMError("invalid json", kind="invalid_model_json")
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry,
                "generate_clinical_report_trace",
                side_effect=exc,
            ):
                with self.assertRaises(LLMError):
                    self.entry.run_summary(
                        input_path=self.entry.DEFAULT_INPUT,
                        manifest_path=self.entry.DEFAULT_MANIFEST,
                        execute=True,
                        out_dir=Path(td),
                    )
            failure = json.loads((Path(td) / "summary_failure.json").read_text(encoding="utf-8"))
            self.assertEqual(failure["failure_stage"], "model_output_parsing")

    def test_safety_validation_failure_stage(self):
        exc = ReportGenerationError(
            "Report section cites unknown source segments: seg-x"
        )
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry,
                "generate_clinical_report_trace",
                side_effect=exc,
            ):
                with self.assertRaises(ReportGenerationError):
                    self.entry.run_summary(
                        input_path=self.entry.DEFAULT_INPUT,
                        manifest_path=self.entry.DEFAULT_MANIFEST,
                        execute=True,
                        out_dir=Path(td),
                    )
            failure = json.loads((Path(td) / "summary_failure.json").read_text(encoding="utf-8"))
            self.assertEqual(failure["failure_stage"], "safety_validation")

    def test_deterministic_repair_failure_stage(self):
        exc = ReportGenerationError(
            "Insufficient audited fields to assemble Diagnosis / Conclusion."
        )
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry,
                "generate_clinical_report_trace",
                side_effect=exc,
            ):
                with self.assertRaises(ReportGenerationError):
                    self.entry.run_summary(
                        input_path=self.entry.DEFAULT_INPUT,
                        manifest_path=self.entry.DEFAULT_MANIFEST,
                        execute=True,
                        out_dir=Path(td),
                    )
            failure = json.loads((Path(td) / "summary_failure.json").read_text(encoding="utf-8"))
            self.assertEqual(failure["failure_stage"], "deterministic_repair")

    def test_failure_trace_write_error_does_not_mask_original_error(self):
        exc = ReportGenerationError("Report is missing required sections: Diagnosis / Conclusion")
        with tempfile.TemporaryDirectory() as td:
            with patch.object(
                self.entry,
                "generate_clinical_report_trace",
                side_effect=exc,
            ), patch.object(
                self.entry.PipelineTrace,
                "write",
                side_effect=OSError("trace write failed"),
            ):
                with self.assertRaises(ReportGenerationError) as caught:
                    self.entry.run_summary(
                        input_path=self.entry.DEFAULT_INPUT,
                        manifest_path=self.entry.DEFAULT_MANIFEST,
                        execute=True,
                        out_dir=Path(td),
                    )
            self.assertIs(caught.exception, exc)

    def test_prompt_has_section_length_and_macro_rules(self):
        self.assertIn("Soft output budget", REPORT_SYSTEM)
        self.assertIn("not a raw transcript", REPORT_SYSTEM)
        self.assertIn("preserve sizes, sites, counts, directions", REPORT_SYSTEM)
        self.assertIn("You MUST include \"Macroscopic Findings\"", REPORT_SYSTEM)


if __name__ == "__main__":
    unittest.main()
