"""Task 17C deterministic quality-gate tests; no model/network calls."""
from __future__ import annotations

import copy
import json
import os
import unittest
from pathlib import Path

from scripts.evaluation.summary_quality import EXPECTED
from scripts.evaluation.summary_quality_gate import run_summary_quality_gates

WS = Path(os.environ.get("COLOSTRUCT_PHASE3_WORKSPACE", ".")).resolve()
FIELD_KEYS = [
    "tumour_site", "operative_procedure", "tumour_dimension", "tumour_perforation",
    "relation_to_anterior_peritoneal_reflection", "plane_of_mesorectal_excision",
    "histological_tumour_type", "histological_tumour_grade", "extent_of_invasion",
    "lymphatic_and_venous_invasion", "perineural_invasion", "lymph_node_status",
    "tumour_deposits", "proximal_and_distal_margins", "circumferential_margin",
]


def make_source(*, flagged: bool = False, absent_site: bool = False):
    fields = {key: {"value": None, "status": "absent", "evidence": []} for key in FIELD_KEYS}
    fields["tumour_site"] = {
        "value": None if absent_site else "sigmoid",
        "status": "absent" if absent_site else "populated",
        "evidence": [] if absent_site else [{"segment_id": "seg-001", "quote": "sigmoid"}],
    }
    if flagged:
        fields["lymph_node_status"] = {
            "value": "2/16",
            "status": "flagged",
            "evidence": [{"segment_id": "seg-002", "quote": "2 of 16 lymph nodes"}],
        }
    return {
        "diagnosis": {"data": {"clean_segments": [
            {"segment_id": "seg-001", "text": "sigmoid"},
            {"segment_id": "seg-002", "text": "2 of 16 lymph nodes"},
        ], "fields": fields}},
        "macro": {"data": {"clean_segments": [
            {"segment_id": "seg-001", "text": "specimen 18.0 cm length; 6.0; 5.7; 6.9"},
        ]}},
        "micro": {"data": {"clean_segments": [
            {"segment_id": "seg-001", "text": "16 lymph nodes; 2 metastatic"},
        ]}},
    }


def section(heading: str, body: str, ids: list[str]):
    return {"heading": heading, "body": body, "source_segment_ids": ids, "field_keys": [], "uncertainty": None}


def make_response(*, schema="generated_report/v2", field_keys=False, absent_upgrade=False):
    fields = {key: {"value": None, "status": "absent", "evidence": []} for key in FIELD_KEYS}
    fields["tumour_site"] = {
        "value": "sigmoid",
        "status": "populated",
        "evidence": [{"segment_id": "seg-001", "quote": "sigmoid"}],
    }
    fields["tumour_dimension"] = {
        "value": "4.0 cm" if absent_upgrade else None,
        "status": "populated" if absent_upgrade else "absent",
        "evidence": [],
    }
    macro = "The specimen is 18.0 cm in length and 6.9 cm in transverse dimension; tumour is 4.0 cm and >6 cm from margins."
    micro = "Moderately differentiated adenocarcinoma; 16 lymph nodes; 2 metastatic."
    integrated = "Moderately differentiated adenocarcinoma with 16 lymph nodes and 2 metastatic."
    sections = [
        section("Macroscopic Findings", macro, ["macro:seg-001"]),
        section("Microscopic Findings", micro, ["micro:seg-001"]),
        section("Integrated Diagnosis / Conclusion", integrated, ["diagnosis:seg-001"]),
    ]
    if field_keys:
        sections[0]["field_keys"] = ["tumour_dimension"]
    return {
        "schema_version": schema,
        "structured_diagnosis": {"fields": fields, "provenance": "deterministic_audited_extraction"},
        "macroscopic_findings": sections[0],
        "microscopic_findings": sections[1],
        "integrated_diagnosis": sections[2],
        "case_summary": None,
        "sections": sections,
        "section_provenance": {
            "Macroscopic Findings": "generated_by_model",
            "Microscopic Findings": "generated_by_model",
            "Integrated Diagnosis / Conclusion": "generated_by_model",
        },
        "missing_information": ["tumour_dimension"],
        "conflicts": [],
    }


def _status(result, gate_id):
    return next(x for x in result["gate_results"] if x["gate_id"] == gate_id)["status"]


class GateTests(unittest.TestCase):
    def test_hard_schema(self):
        result = run_summary_quality_gates(make_response(schema="generated_report/v1"), make_source())
        self.assertEqual(result["overall_status"], "BLOCKED")
        self.assertEqual(_status(result, "H1"), "BLOCKED")

    def test_hard_15_fields(self):
        response = make_response()
        del response["structured_diagnosis"]["fields"]["tumour_site"]
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(_status(result, "H2"), "BLOCKED")

    def test_hard_source_id(self):
        response = make_response()
        response["sections"][0]["source_segment_ids"] = ["macro:missing"]
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(_status(result, "H3"), "BLOCKED")

    def test_hard_absent_upgrade(self):
        responses = make_response(absent_upgrade=True)
        result = run_summary_quality_gates(responses, make_source())
        self.assertEqual(_status(result, "H4"), "BLOCKED")

    def test_hard_flagged_without_uncertainty(self):
        response = make_response()
        response["sections"][2]["source_segment_ids"] = ["diagnosis:seg-002"]
        result = run_summary_quality_gates(response, make_source(flagged=True))
        self.assertEqual(_status(result, "H5"), "BLOCKED")

    def test_hard_field_keys(self):
        result = run_summary_quality_gates(make_response(field_keys=True), make_source())
        self.assertEqual(_status(result, "H6"), "BLOCKED")

    def test_hard_required_component(self):
        response = make_response()
        response["macroscopic_findings"] = None
        response["sections"] = [s for s in response["sections"] if s["heading"] != "Macroscopic Findings"]
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(_status(result, "H7"), "BLOCKED")

    def test_hard_evidence_quote(self):
        response = make_response()
        response["structured_diagnosis"]["fields"]["tumour_site"]["evidence"][0]["quote"] = "wrong quote"
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(_status(result, "H8"), "BLOCKED")

    def test_upstream_quote_mismatch(self):
        response = make_response()
        upstream = make_source()
        upstream["diagnosis"]["data"]["clean_segments"][0]["text"] = "different"
        result = run_summary_quality_gates(response, make_source(), upstream=upstream)
        self.assertEqual(_status(result, "H8U"), "BLOCKED")

    def test_w1_is_not_evaluated_without_case_expected_facts(self):
        result = run_summary_quality_gates(make_response(), make_source())
        self.assertEqual(_status(result, "W1"), "NOT_EVALUABLE")

    def test_6_9_warning_and_no_auto_correction(self):
        response = make_response()
        response["sections"][0]["body"] = response["sections"][0]["body"].replace("6.9 cm", "6.0 cm")
        response["macroscopic_findings"]["body"] = response["sections"][0]["body"]
        before = json.dumps(response, sort_keys=True)
        result = run_summary_quality_gates(
            response, make_source(), expected_facts=EXPECTED
        )
        self.assertEqual(result["overall_status"], "WARNING")
        self.assertEqual(_status(result, "W1"), "WARNING")
        self.assertEqual(json.dumps(response, sort_keys=True), before)
        self.assertIn("6.0", str(result["warnings"]))

    def test_integrated_node_warning_does_not_change_status(self):
        response = make_response()
        response["sections"][2]["body"] = "Moderately differentiated adenocarcinoma."
        response["integrated_diagnosis"]["body"] = response["sections"][2]["body"]
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(_status(result, "W4"), "WARNING")
        self.assertEqual(response["structured_diagnosis"]["fields"]["lymph_node_status"]["status"], "absent")

    def test_asr_term_warning(self):
        response = make_response()
        response["sections"][1]["body"] += " muscularis apopulia."
        response["microscopic_findings"]["body"] = response["sections"][1]["body"]
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(_status(result, "W3"), "WARNING")

    def test_no_upstream_is_not_evaluable(self):
        result = run_summary_quality_gates(make_response(), make_source())
        self.assertEqual(_status(result, "H8U"), "NOT_EVALUABLE")
        self.assertEqual(_status(result, "W5"), "NOT_EVALUABLE")
        self.assertNotEqual(result["overall_status"], "PASS")

    def test_priority_blocked_over_warning(self):
        response = make_response(schema="generated_report/v1", field_keys=True)
        result = run_summary_quality_gates(response, make_source())
        self.assertEqual(result["overall_status"], "BLOCKED")

    def test_gate_does_not_mutate_inputs(self):
        response = make_response()
        source = make_source()
        r = json.dumps(response, sort_keys=True)
        s = json.dumps(source, sort_keys=True)
        run_summary_quality_gates(response, source)
        self.assertEqual(json.dumps(response, sort_keys=True), r)
        self.assertEqual(json.dumps(source, sort_keys=True), s)

    @unittest.skipUnless(
        (WS / "colostruct_phase3_task17a_36800_summary_v2_only" / "summary_only_response.json").exists()
        and (WS / "colostruct_phase2b_36800" / "api_response_final.json").exists(),
        "historical artifacts unavailable",
    )
    def test_task17a_historical_regression(self):
        result = run_summary_quality_gates(
            json.loads((WS / "colostruct_phase3_task17a_36800_summary_v2_only" / "summary_only_response.json").read_text(encoding="utf-8")),
            json.loads((WS / "colostruct_phase2b_36800" / "api_response_final.json").read_text(encoding="utf-8")),
            expected_facts=EXPECTED,
        )
        self.assertEqual(result["overall_status"], "WARNING")
        self.assertEqual(result["checked_items"]["blocked"], 0)
        self.assertTrue(any(x["gate_id"] == "W1" for x in result["warnings"]))
        self.assertTrue(any(x["gate_id"] == "W4" for x in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
