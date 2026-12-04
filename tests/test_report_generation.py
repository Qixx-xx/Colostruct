"""Tests for the standalone summary-report generation stage."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.llm.client import LLMError
from core.llm.report_generation import (
    GeneratedClinicalReport,
    ReportGenerationError,
    generate_clinical_report,
    generate_clinical_report_trace,
)
from core.llm.report_prompts import REPORT_SYSTEM, report_user
from core.pathology_schema import ColoStructExtraction, Evidence, FieldModel, StatusEnum


def _segments() -> list[dict]:
    return [
        {
            "segment_id": "seg-001",
            "start": 0.0,
            "end": 2.0,
            "text": "the tumour is in the right colon",
        },
        {
            "segment_id": "seg-002",
            "start": 2.0,
            "end": 4.0,
            "text": "no lymph node metastasis is seen",
        },
    ]


def _extraction() -> ColoStructExtraction:
    return ColoStructExtraction(
        fields={
            "tumour_site": FieldModel(
                value="right colon",
                evidence=[
                    Evidence(
                        segment_id="seg-001",
                        quote="the tumour is in the right colon",
                    )
                ],
                status=StatusEnum.POPULATED,
            ),
            "lymph_node_status": FieldModel(
                value="no metastasis",
                evidence=[
                    Evidence(
                        segment_id="seg-002",
                        quote="no lymph node metastasis is seen",
                    )
                ],
                status=StatusEnum.POPULATED,
            ),
        }
    )


def _section(heading: str, ids: list[str] | None = None, keys: list[str] | None = None) -> dict:
    return {
        "heading": heading,
        "body": f"{heading} narrative.",
        "source_segment_ids": ids or ["seg-001"],
        "field_keys": keys or ["tumour_site"],
        "uncertainty": None,
    }


def _extraction_with(extra: dict) -> ColoStructExtraction:
    fields = dict(_extraction().fields)
    fields.update(extra)
    return ColoStructExtraction(fields=fields)


def _valid_response() -> dict:
    return {
        "title": "Colorectal pathology summary",
        "sections": [
            _section("Case Summary"),
            _section("Pathological Findings", keys=["tumour_site", "lymph_node_status"]),
            _section("Histological Description"),
            _section("Diagnosis / Conclusion"),
        ],
        "missing_information": ["No distant metastasis information supplied."],
        "conflicts": [],
    }


class FakeReportClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.last_system = None
        self.last_user = None
        self.config = SimpleNamespace(model="qwen3:8b")

    def generate_json(self, *, system: str, user: str, **kwargs):
        self.last_system = system
        self.last_user = user
        self.last_kwargs = kwargs
        if self.error is not None:
            raise self.error
        return self.response


class SequenceReportClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.config = SimpleNamespace(model="qwen3:8b")

    def generate_json(self, *, system: str, user: str, **kwargs):
        self.calls.append({"system": system, "user": user, "kwargs": kwargs})
        return self.responses.pop(0)


class ReportGenerationTests(unittest.TestCase):
    def test_valid_report_is_parsed_and_traced(self):
        client = FakeReportClient(_valid_response())
        trace = generate_clinical_report_trace(_segments(), _extraction(), client=client)
        self.assertIsInstance(trace.report, GeneratedClinicalReport)
        self.assertEqual(trace.report.title, "Colorectal pathology summary")
        self.assertEqual(len(trace.report.sections), 4)
        self.assertEqual(trace.raw_response["title"], trace.report.title)
        self.assertEqual(trace.model, "qwen3:8b")
        self.assertGreaterEqual(trace.elapsed_seconds, 0.0)
        self.assertIn("audited_extraction", client.last_user)
        self.assertIn("seg-001", client.last_user)

    def test_single_model_call_trace_and_model_only_provenance(self):
        client = FakeReportClient(_valid_response())
        client.last_timing = {"stream": False, "connect_ms": None, "ttfb_ms": None}
        trace = generate_clinical_report_trace(
            _segments(), _extraction(), client=client
        )
        self.assertEqual(trace.model_calls, 1)
        self.assertFalse(trace.fallback_used)
        self.assertIsNone(trace.fallback_reason)
        self.assertEqual(trace.final_assembly_mode, "model_only")
        self.assertEqual(len(trace.model_call_traces), 1)
        call = trace.model_call_traces[0]
        self.assertEqual(call.call_index, 1)
        self.assertEqual(call.call_reason, "primary")
        self.assertEqual(call.status, "success")
        self.assertGreaterEqual(call.elapsed_ms, 0)
        self.assertEqual(call.model, "qwen3:8b")
        self.assertEqual(len(call.prompt_sha256), 64)
        self.assertGreater(call.prompt_chars, 0)
        self.assertEqual(len(call.input_sha256), 64)
        self.assertEqual(len(call.output_sha256 or ""), 64)
        self.assertEqual(call.validation_result, "passed")
        self.assertIsNone(call.error_kind)
        self.assertEqual(call.timing["stream"], False)
        self.assertIsNone(call.timing["connect_ms"])
        self.assertTrue(
            all(item.source == "generated_by_model" for item in trace.section_provenance)
        )
        serialized = str([item.to_dict() for item in trace.model_call_traces])
        self.assertNotIn("the tumour is in the right colon", serialized)

    def test_missing_sections_are_repaired_single_call(self):
        primary = {
            "title": "Incomplete",
            "sections": [
                _section("Case Summary", ids=["diagnosis:seg-001"])
            ],
            "missing_information": [],
            "conflicts": [],
        }
        macro = [{"segment_id": "seg-001", "text": "gross finding"}]
        micro = [{"segment_id": "seg-001", "text": "microscopic finding"}]
        client = SequenceReportClient([primary])
        trace = generate_clinical_report_trace(
            _segments(),
            _extraction(),
            macro_segments=macro,
            micro_segments=micro,
            client=client,
        )
        self.assertEqual(trace.model_calls, 1)
        self.assertTrue(trace.fallback_used)
        self.assertEqual(trace.fallback_reason, "missing_required_sections")
        self.assertEqual(len(trace.model_call_traces), 1)
        self.assertEqual(trace.model_call_traces[0].validation_result, "failed")
        self.assertEqual(
            trace.model_call_traces[0].error_kind, "missing_required_sections"
        )
        self.assertEqual(
            trace.model_call_traces[0].call_reason,
            "primary",
        )
        sources = [item.source for item in trace.section_provenance]
        self.assertIn("generated_by_model", sources)
        self.assertIn("assembled_from_audited_fields", sources)
        self.assertIn("source_text_fallback", sources)
        self.assertEqual(
            trace.final_assembly_mode,
            "model_plus_assembled_fields_plus_source_text",
        )
        histology = next(
            item
            for item in trace.section_provenance
            if item.source == "assembled_from_audited_fields"
        )
        self.assertTrue(histology.required_section_filled)
        self.assertIn("the tumour is in the right colon", client.calls[0]["user"])
        # Call metadata is hash-only; no patient source text.
        self.assertNotIn("the tumour is in the right colon", str(
            [call.to_dict() for call in trace.model_call_traces]
        ))

    def test_failed_primary_call_attaches_safe_metadata(self):
        client = FakeReportClient(error=LLMError("timeout", kind="timeout"))
        with self.assertRaises(LLMError) as caught:
            generate_clinical_report_trace(_segments(), _extraction(), client=client)
        calls = getattr(caught.exception, "report_model_call_traces", ())
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].status, "failed")
        self.assertEqual(calls[0].error_kind, "timeout")
        self.assertEqual(calls[0].validation_result, "not_run")
        self.assertIsNone(calls[0].output_sha256)
        self.assertNotIn("the tumour is in the right colon", str(calls[0].to_dict()))

    def test_prompt_declares_distinct_section_roles(self):
        self.assertIn("Keep section roles distinct", REPORT_SYSTEM)
        self.assertIn("not a raw transcript", REPORT_SYSTEM)
        self.assertIn("preserve sizes, sites, counts, directions", REPORT_SYSTEM)
        self.assertIn("Soft output budget", REPORT_SYSTEM)
        self.assertIn("You MUST include \"Macroscopic Findings\"", REPORT_SYSTEM)

    def test_report_user_contains_statuses_and_no_timestamps(self):
        user = report_user(_segments(), _extraction().model_dump(mode="json"))
        self.assertIn('"status"', user)
        self.assertIn("tumour_site", user)
        self.assertNotIn('"start"', user)
        self.assertNotIn('"end"', user)

    def test_report_user_uses_compact_json_without_losing_fields(self):
        user = report_user(_segments(), _extraction().model_dump(mode="json"))
        # Same JSON semantics, no pretty-print indentation overhead.
        self.assertIn('"diagnosis_segments"', user)
        self.assertIn('"audited_extraction"', user)
        self.assertNotIn('"source_mode"', user)
        self.assertNotIn('"allowed_supporting_field_keys"', user)
        self.assertNotIn('\n  "diagnosis_segments"', user)

    def test_macro_micro_sources_are_namespaced_and_included(self):
        response = _valid_response()
        for section in response["sections"]:
            section["source_segment_ids"] = [
                "diagnosis:" + sid if sid.startswith("seg-") else sid
                for sid in section["source_segment_ids"]
            ]
        response["sections"].append(
            {
                "heading": "Macroscopic Findings",
                "body": "Macroscopic narrative.",
                "source_segment_ids": ["macro:seg-001"],
                "field_keys": [],
                "uncertainty": None,
            }
        )
        response["sections"].append(
            {
                "heading": "Microscopic Findings",
                "body": "Microscopic narrative.",
                "source_segment_ids": ["micro:seg-001"],
                "field_keys": [],
                "uncertainty": None,
            }
        )
        client = FakeReportClient(response)
        trace = generate_clinical_report_trace(
            _segments(),
            _extraction(),
            macro_segments=[{"segment_id": "seg-001", "text": "gross finding"}],
            micro_segments=[{"segment_id": "seg-001", "text": "microscopic finding"}],
            client=client,
        )
        self.assertEqual(trace.report.sections[-2].source_segment_ids, ["macro:seg-001"])
        self.assertEqual(trace.model_calls, 1)
        self.assertEqual(len(trace.report.sections), 6)
        self.assertEqual(
            {section.heading for section in trace.report.sections},
            {
                "Case Summary",
                "Pathological Findings",
                "Histological Description",
                "Diagnosis / Conclusion",
                "Macroscopic Findings",
                "Microscopic Findings",
            },
        )
        macro_provenance = next(
            item
            for item in trace.section_provenance
            if item.heading == "Macroscopic Findings"
        )
        self.assertEqual(macro_provenance.source, "generated_by_model")
        self.assertIn('"macro_segments"', client.last_user)
        self.assertIn('"micro_segments"', client.last_user)
        self.assertIn("macro:seg-001", client.last_user)

    def test_missing_macro_source_uses_marked_source_fallback(self):
        response = _valid_response()
        for section in response["sections"]:
            section["source_segment_ids"] = [
                "diagnosis:" + sid if sid.startswith("seg-") else sid
                for sid in section["source_segment_ids"]
            ]
        trace = generate_clinical_report_trace(
            _segments(),
            _extraction(),
            macro_segments=[{"segment_id": "seg-001", "text": "gross finding"}],
            client=FakeReportClient(response),
        )
        self.assertEqual(trace.model_calls, 1)
        macro = next(
            item
            for item in trace.section_provenance
            if item.heading == "Macroscopic Findings"
        )
        self.assertEqual(macro.source, "source_text_fallback")
        self.assertEqual(trace.final_assembly_mode, "model_plus_source_text")

    def test_duplicate_macro_aliases_merge_to_one_canonical_section(self):
        response = _valid_response()
        for section in response["sections"]:
            section["source_segment_ids"] = [
                "diagnosis:" + sid if sid.startswith("seg-") else sid
                for sid in section["source_segment_ids"]
            ]
        response["sections"].extend(
            [
                {
                    "heading": "Macroscopic Description",
                    "body": "model gross summary",
                    "source_segment_ids": ["macro:seg-001"],
                    "field_keys": [],
                    "uncertainty": None,
                },
                {
                    "heading": "Macroscopic Findings",
                    "body": "additional gross detail",
                    "source_segment_ids": ["macro:seg-001"],
                    "field_keys": [],
                    "uncertainty": None,
                },
            ]
        )
        trace = generate_clinical_report_trace(
            _segments(),
            _extraction(),
            macro_segments=[{"segment_id": "seg-001", "text": "gross finding"}],
            micro_segments=[{"segment_id": "seg-001", "text": "micro finding"}],
            client=FakeReportClient(response),
        )
        macro = [s for s in trace.report.sections if s.heading == "Macroscopic Findings"]
        self.assertEqual(len(macro), 1)
        self.assertIn("model gross summary", macro[0].body)
        self.assertIn("additional gross detail", macro[0].body)
        self.assertNotIn("Macroscopic Description", [s.heading for s in trace.report.sections])
        self.assertEqual(len(trace.report.sections), 6)

    def test_macroscopic_description_alias_is_canonicalized(self):
        response = _valid_response()
        for section in response["sections"]:
            section["source_segment_ids"] = [
                "diagnosis:" + sid if sid.startswith("seg-") else sid
                for sid in section["source_segment_ids"]
            ]
        response["sections"].append(
            {
                "heading": "Macroscopic Description",
                "body": "model macroscopic summary",
                "source_segment_ids": ["macro:seg-001"],
                "field_keys": [],
                "uncertainty": None,
            }
        )
        trace = generate_clinical_report_trace(
            _segments(),
            _extraction(),
            macro_segments=[{"segment_id": "seg-001", "text": "gross finding"}],
            client=FakeReportClient(response),
        )
        headings = [section.heading for section in trace.report.sections]
        self.assertEqual(headings.count("Macroscopic Findings"), 1)
        self.assertNotIn("Macroscopic Description", headings)
        self.assertEqual(len(headings), 5)
        macro = next(
            item for item in trace.section_provenance if item.heading == "Macroscopic Findings"
        )
        self.assertEqual(macro.source, "generated_by_model")

    def test_unsafe_section_is_not_restored_while_safe_sections_are_repaired(self):
        response = _valid_response()
        response["sections"] = [
            section
            for section in response["sections"]
            if section["heading"] != "Diagnosis / Conclusion"
        ]
        response["sections"].append(_section("Unsafe Section", ids=["seg-999"]))
        trace = generate_clinical_report_trace(
            _segments(), _extraction(), client=FakeReportClient(response)
        )
        self.assertEqual(trace.model_calls, 1)
        self.assertIn("Unsafe Section", trace.discarded_model_sections)
        headings = [section.heading for section in trace.report.sections]
        self.assertNotIn("Unsafe Section", headings)
        self.assertIn("Diagnosis / Conclusion", headings)
        diagnosis = next(
            item
            for item in trace.section_provenance
            if item.heading == "Diagnosis / Conclusion"
        )
        self.assertEqual(diagnosis.source, "assembled_from_audited_fields")

    def test_insufficient_fields_for_diagnosis_repair_fail_explicitly(self):
        extraction = ColoStructExtraction(
            fields={"tumour_site": _extraction().fields["tumour_site"]}
        )
        response = _valid_response()
        response["sections"] = [
            section
            for section in response["sections"]
            if section["heading"] != "Diagnosis / Conclusion"
        ]
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report_trace(
                _segments(), extraction, client=FakeReportClient(response)
            )

    def test_extra_noncanonical_section_is_rejected(self):
        response = _valid_response()
        response["sections"].append(_section("Extra Discussion", ids=["seg-002"]))
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(
                _segments(), _extraction(), client=FakeReportClient(response)
            )

    def test_populated_field_coverage_adds_plane_to_mapped_section(self):
        extraction = _extraction_with(
            {
                "plane_of_mesorectal_excision": FieldModel(
                    value="mesorectal plane",
                    evidence=[
                        Evidence(
                            segment_id="seg-001",
                            quote="the tumour is in the right colon",
                        )
                    ],
                    status=StatusEnum.POPULATED,
                )
            }
        )
        trace = generate_clinical_report_trace(
            _segments(), extraction, client=FakeReportClient(_valid_response())
        )
        fields = {
            key
            for section in trace.report.sections
            for key in section.field_keys
        }
        self.assertIn("plane_of_mesorectal_excision", fields)
        self.assertEqual(trace.field_coverage["uncovered_populated_fields"], [])
        diagnosis = next(
            item
            for item in trace.section_provenance
            if item.heading == "Diagnosis / Conclusion"
        )
        self.assertTrue(diagnosis.field_coverage_added)
        self.assertIn("plane_of_mesorectal_excision", diagnosis.field_coverage_fields)

    def test_absent_field_is_not_added_to_populated_coverage(self):
        extraction = _extraction_with(
            {
                "histological_tumour_grade": FieldModel(
                    value=None,
                    evidence=[],
                    status=StatusEnum.ABSENT,
                )
            }
        )
        trace = generate_clinical_report_trace(
            _segments(), extraction, client=FakeReportClient(_valid_response())
        )
        fields = {
            key
            for section in trace.report.sections
            for key in section.field_keys
        }
        self.assertNotIn("histological_tumour_grade", fields)
        self.assertEqual(trace.field_coverage["uncovered_populated_fields"], [])

    def test_flagged_field_keeps_uncertainty_and_audit_conflict(self):
        flagged = FieldModel(
            value="possibly positive",
            evidence=[
                Evidence(
                    segment_id="seg-002",
                    quote="no lymph node metastasis is seen",
                )
            ],
            status=StatusEnum.FLAGGED,
            validation_msg="值与引用的否定/肯定极性相反",
        )
        extraction = _extraction_with({"lymph_node_status": flagged})
        response = _valid_response()
        response["sections"][1]["field_keys"] = ["tumour_site", "lymph_node_status"]
        response["sections"][1]["uncertainty"] = "Lymph node status is flagged for review."
        trace = generate_clinical_report_trace(
            _segments(), extraction, client=FakeReportClient(response)
        )
        self.assertIn(
            "lymph_node_status: audit-reported conflicting evidence",
            trace.report.conflicts,
        )
        self.assertIn(
            "lymph_node_status: audit-reported conflicting evidence",
            trace.detected_conflicts,
        )
        self.assertFalse(
            any(
                "lymph_node_status" in section.field_keys
                and not section.uncertainty
                for section in trace.report.sections
            )
        )

    def test_primary_unknown_citation_fails_without_second_call(self):
        response = _valid_response()
        response["sections"][1]["source_segment_ids"] = ["seg-001"]
        client = FakeReportClient(response)
        with self.assertRaises(ReportGenerationError) as caught:
            generate_clinical_report_trace(
                _segments(),
                _extraction(),
                macro_segments=[{"segment_id": "seg-001", "text": "gross finding"}],
                client=client,
            )
        calls = getattr(caught.exception, "report_model_call_traces", ())
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].call_reason, "primary")
        self.assertEqual(calls[0].error_kind, "unknown_source_segments")

    def test_single_call_serializes_extraction_only_once(self):
        response = _valid_response()
        response["sections"] = response["sections"][:1]
        with patch(
            "core.llm.report_generation._extraction_payload",
            wraps=__import__(
                "core.llm.report_generation", fromlist=["_extraction_payload"]
            )._extraction_payload,
        ) as dumped:
            trace = generate_clinical_report_trace(
                _segments(),
                _extraction(),
                client=FakeReportClient(response),
            )
        self.assertEqual(trace.model_calls, 1)
        self.assertEqual(dumped.call_count, 1)

    def test_echoed_input_keys_are_ignored(self):
        response = _valid_response()
        response["macro_segments"] = [{"segment_id": "macro:seg-001", "text": "gross"}]
        response["micro_segments"] = [{"segment_id": "micro:seg-001", "text": "micro"}]
        response["allowed_supporting_field_keys"] = ["tumour_site"]
        report = generate_clinical_report(
            _segments(), _extraction(), client=FakeReportClient(response)
        )
        self.assertEqual(report.title, "Colorectal pathology summary")

    def test_report_conflicts_are_preserved(self):
        response = _valid_response()
        response["conflicts"] = ["Macro says one thing; structured field says another."]
        report = generate_clinical_report(
            _segments(), _extraction(), client=FakeReportClient(response)
        )
        self.assertEqual(
            report.conflicts,
            ["Macro says one thing; structured field says another."],
        )

    def test_one_missing_required_section_does_not_trigger_second_call(self):
        response = _valid_response()
        response["sections"] = [
            section
            for section in response["sections"]
            if section["heading"] != "Histological Description"
        ]
        trace = generate_clinical_report_trace(
            _segments(), _extraction(), client=FakeReportClient(response)
        )
        self.assertEqual(trace.model_calls, 1)
        self.assertEqual(trace.model_call_traces[0].validation_result, "failed")
        self.assertEqual(
            trace.model_call_traces[0].error_kind, "missing_required_sections"
        )
        headings = [section.heading for section in trace.report.sections]
        self.assertIn("Histological Description", headings)
        self.assertIn(
            "Histological Description",
            [item.heading for item in trace.section_provenance if item.required_section_filled],
        )

    def test_schema_invalid_output_raises(self):
        response = _valid_response()
        response["sections"] = []
        with self.assertRaises(ReportGenerationError) as caught:
            generate_clinical_report(
                _segments(), _extraction(), client=FakeReportClient(response)
            )
        calls = getattr(caught.exception, "report_model_call_traces", ())
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].status, "success")
        self.assertEqual(calls[0].validation_result, "failed")

    def test_missing_required_section_is_filled_single_call(self):
        response = _valid_response()
        response["sections"] = response["sections"][:2]
        trace = generate_clinical_report_trace(
            _segments(), _extraction(), client=FakeReportClient(response)
        )
        self.assertEqual(trace.model_calls, 1)
        headings = {section.heading for section in trace.report.sections}
        self.assertIn("Histological Description", headings)
        self.assertIn("Diagnosis / Conclusion", headings)
        self.assertEqual(
            trace.model_call_traces[0].validation_result, "failed"
        )
        self.assertIn(
            "assembled_from_audited_fields",
            [item.source for item in trace.section_provenance],
        )

    def test_unknown_citation_raises(self):
        response = _valid_response()
        response["sections"][0]["source_segment_ids"] = ["seg-999"]
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(
                _segments(), _extraction(), client=FakeReportClient(response)
            )

    def test_unknown_field_key_raises(self):
        response = _valid_response()
        response["sections"][0]["field_keys"] = ["not_a_field"]
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(
                _segments(), _extraction(), client=FakeReportClient(response)
            )

    def test_empty_extraction_is_not_a_silent_empty_success(self):
        client = FakeReportClient(_valid_response())
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(_segments(), ColoStructExtraction(), client=client)
        self.assertIsNone(client.last_system)

    def test_llm_error_is_propagated(self):
        with self.assertRaises(LLMError):
            generate_clinical_report(
                _segments(),
                _extraction(),
                client=FakeReportClient(error=LLMError("timeout")),
            )

    def test_flagged_field_requires_uncertainty(self):
        extraction = _extraction()
        extraction.fields["tumour_site"].status = StatusEnum.FLAGGED
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(
                _segments(), extraction, client=FakeReportClient(_valid_response())
            )

    def test_absent_field_cannot_be_presented_as_finding(self):
        response = _valid_response()
        response["sections"][0]["field_keys"] = ["circumferential_margin"]
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(
                _segments(), _extraction(), client=FakeReportClient(response)
            )

    def test_partial_margin_cannot_be_generalized_to_clear(self):
        response = _valid_response()
        response["sections"][-1]["body"] = "The resection margins are clear."
        with self.assertRaises(ReportGenerationError):
            generate_clinical_report(
                _segments(), _extraction(), client=FakeReportClient(response)
            )

    def test_empty_segments_rejected(self):
        with self.assertRaises(ValueError):
            generate_clinical_report([], _extraction(), client=FakeReportClient(_valid_response()))


if __name__ == "__main__":
    unittest.main()
