"""Tests for the generated_report/v2 runtime structure."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from core.llm.report_generation import ReportGenerationError
from core.llm.report_generation_v2 import (
    GeneratedClinicalReportV2,
    generate_clinical_report_v2,
    generate_clinical_report_v2_trace,
)
from core.llm.report_prompts_v2 import REPORT_V2_SYSTEM, report_v2_user
from core.pathology_schema import (
    ColoStructExtraction,
    Evidence,
    FieldModel,
    PATHOLOGY_FIELD_KEYS,
    StatusEnum,
)


def _segments():
    return [
        {"segment_id": "seg-001", "text": "the tumour is in the right colon"},
        {"segment_id": "seg-002", "text": "no lymph node metastasis is seen"},
    ]


def _macro_segments():
    return [{"segment_id": "seg-001", "text": "the tumour measured 4.0 cm in the right colon"}]


def _micro_segments():
    return [{"segment_id": "seg-001", "text": "moderately differentiated adenocarcinoma"}]


def _extraction(*, flagged_node: bool = False, absent_site: bool = False) -> ColoStructExtraction:
    fields = {key: FieldModel() for key in PATHOLOGY_FIELD_KEYS}
    fields["tumour_site"] = FieldModel(
        value=None if absent_site else "right colon",
        evidence=[] if absent_site else [Evidence(segment_id="seg-001", quote="the tumour is in the right colon")],
        status=StatusEnum.ABSENT if absent_site else StatusEnum.POPULATED,
    )
    fields["lymph_node_status"] = FieldModel(
        value="no metastasis",
        evidence=[Evidence(segment_id="seg-002", quote="no lymph node metastasis is seen")],
        status=StatusEnum.FLAGGED if flagged_node else StatusEnum.POPULATED,
    )
    return ColoStructExtraction(fields=fields)


def _narrative(source: str):
    return {
        "body": f"Professional synthesized {source} narrative.",
        "source_segment_ids": [f"{source}:seg-001"],
        "uncertainty": None,
    }


def _response(*, case_summary=False, macro=True, micro=True, integrated=True):
    return {
        "title": "v2 report",
        "macroscopic_findings": _narrative("macro") if macro else None,
        "microscopic_findings": _narrative("micro") if micro else None,
        "integrated_diagnosis": _narrative("diagnosis") if integrated else None,
        "case_summary": _narrative("diagnosis") if case_summary else None,
        "conflicts": [],
    }


class FakeV2Client:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = 0
        self.config = SimpleNamespace(model="qwen3:8b")
        self.last_timing = {
            "total_ms": 1,
            "ollama": {
                "load_duration_ms": None,
                "prompt_eval_count": None,
                "prompt_eval_duration_ms": None,
                "eval_count": None,
                "eval_duration_ms": None,
                "total_duration_ms": None,
            },
        }

    def generate_json(self, *, system, user, **kwargs):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.response


class ReportV2Tests(unittest.TestCase):
    def test_v2_prompt_declares_new_components_and_no_old_sections(self):
        self.assertIn("macroscopic_findings", REPORT_V2_SYSTEM)
        self.assertIn("microscopic_findings", REPORT_V2_SYSTEM)
        self.assertIn("integrated_diagnosis", REPORT_V2_SYSTEM)
        self.assertIn("case_summary", REPORT_V2_SYSTEM)
        self.assertIn("Do not include a \"sections\" array", REPORT_V2_SYSTEM)
        self.assertIn("Do NOT output field_keys", REPORT_V2_SYSTEM)
        self.assertIn("specimen dimensions, tumour dimensions", REPORT_V2_SYSTEM)
        self.assertIn("MEASUREMENT COMPLETENESS", REPORT_V2_SYSTEM)
        self.assertIn("lymph-node denominator", REPORT_V2_SYSTEM)
        self.assertIn("metastatic numerator", REPORT_V2_SYSTEM)
        user = report_v2_user(
            _segments(),
            _extraction().model_dump(mode="json"),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
        )
        self.assertIn('"audited_extraction"', user)
        self.assertIn("macro:seg-001", user)

    def test_v2_structured_diagnosis_and_projection(self):
        client = FakeV2Client(_response(case_summary=True))
        trace = generate_clinical_report_v2_trace(
            _segments(),
            _extraction(),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
            client=client,
        )
        self.assertIsInstance(trace.report, GeneratedClinicalReportV2)
        self.assertEqual(trace.model_calls, 1)
        self.assertEqual(client.calls, 1)
        report = trace.report
        self.assertEqual(len(report.structured_diagnosis.fields), 15)
        self.assertEqual(report.structured_diagnosis.provenance, "deterministic_audited_extraction")
        self.assertEqual(report.structured_diagnosis.fields["tumour_site"].status, StatusEnum.POPULATED)
        self.assertEqual(
            [s.heading for s in report.sections],
            ["Case Summary", "Macroscopic Findings", "Microscopic Findings", "Integrated Diagnosis / Conclusion"],
        )
        self.assertIsNotNone(report.macroscopic_findings)
        self.assertIsNotNone(report.microscopic_findings)
        self.assertIsNotNone(report.integrated_diagnosis)
        self.assertIsNotNone(report.case_summary)
        self.assertEqual(trace.section_provenance[0].source, "generated_by_model")

    def test_case_summary_is_optional(self):
        trace = generate_clinical_report_v2_trace(
            _segments(),
            _extraction(),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
            client=FakeV2Client(_response(case_summary=False)),
        )
        self.assertIsNone(trace.report.case_summary)
        self.assertEqual(len(trace.report.sections), 3)

    def test_missing_model_macro_micro_use_marked_source_fallback(self):
        trace = generate_clinical_report_v2_trace(
            _segments(),
            _extraction(),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
            client=FakeV2Client(_response(case_summary=False, macro=False, micro=False)),
        )
        self.assertTrue(trace.fallback_used)
        self.assertEqual(trace.report.macroscopic_findings.uncertainty, "Verbatim source-derived fallback; not a model summary.")
        self.assertIn("source_text_fallback", [p.source for p in trace.section_provenance])
        self.assertEqual(len(trace.report.sections), 3)

    def test_missing_integrated_diagnosis_fails(self):
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report_v2_trace(
                _segments(),
                _extraction(),
                macro_segments=_macro_segments(),
                micro_segments=_micro_segments(),
                client=FakeV2Client(_response(integrated=False)),
            )

    def test_absent_field_can_be_described_from_source_without_upgrade(self):
        response = _response()
        response["macroscopic_findings"]["body"] = "The tumour measured 4.0 cm in the source."
        response["macroscopic_findings"]["source_segment_ids"] = ["macro:seg-001"]
        trace = generate_clinical_report_v2_trace(
            _segments(),
            _extraction(),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
            client=FakeV2Client(response),
        )
        self.assertEqual(
            trace.report.structured_diagnosis.fields["tumour_dimension"].status,
            StatusEnum.ABSENT,
        )
        self.assertEqual(trace.report.macroscopic_findings.field_keys, [])

    def test_flagged_source_requires_uncertainty(self):
        response = _response()
        response["integrated_diagnosis"]["source_segment_ids"] = ["diagnosis:seg-002"]
        response["integrated_diagnosis"]["uncertainty"] = None
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report_v2_trace(
                _segments(),
                _extraction(flagged_node=True),
                macro_segments=_macro_segments(),
                micro_segments=_micro_segments(),
                client=FakeV2Client(response),
            )
        response["integrated_diagnosis"]["uncertainty"] = "Lymph-node evidence is uncertain."
        trace = generate_clinical_report_v2_trace(
            _segments(),
            _extraction(flagged_node=True),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
            client=FakeV2Client(response),
        )
        self.assertEqual(trace.report.structured_diagnosis.fields["lymph_node_status"].status, StatusEnum.FLAGGED)

    def test_unknown_source_id_fails(self):
        response = _response()
        response["macroscopic_findings"]["source_segment_ids"] = ["macro:missing"]
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report_v2_trace(
                _segments(),
                _extraction(),
                macro_segments=_macro_segments(),
                micro_segments=_micro_segments(),
                client=FakeV2Client(response),
            )

    def test_schema_invalid_fails_safely(self):
        response = _response()
        response["unexpected"] = True
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report_v2_trace(
                _segments(),
                _extraction(),
                macro_segments=_macro_segments(),
                micro_segments=_micro_segments(),
                client=FakeV2Client(response),
            )

    def test_model_field_keys_are_rejected_after_removal(self):
        response = _response()
        response["macroscopic_findings"]["field_keys"] = ["tumour_dimension"]
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report_v2_trace(
                _segments(),
                _extraction(),
                macro_segments=_macro_segments(),
                micro_segments=_micro_segments(),
                client=FakeV2Client(response),
            )

    def test_one_call_no_retry(self):
        client = FakeV2Client(_response())
        generate_clinical_report_v2(
            _segments(),
            _extraction(),
            macro_segments=_macro_segments(),
            micro_segments=_micro_segments(),
            client=client,
        )
        self.assertEqual(client.calls, 1)


if __name__ == "__main__":
    unittest.main()
