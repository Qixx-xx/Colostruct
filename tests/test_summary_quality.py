"""Task 16 deterministic quality checks; no model calls."""
from __future__ import annotations

import unittest

from scripts.evaluation.summary_quality import evaluate_response, measurement_objects


def _source():
    return {
        "diagnosis": {"data": {"clean_segments": [{"segment_id": "seg-001", "text": "source"}]}},
        "macro": {"data": {"clean_segments": [{"segment_id": "seg-001", "text": "source"}]}},
        "micro": {"data": {"clean_segments": [{"segment_id": "seg-001", "text": "source"}]}},
    }


def _response(macro: str, micro: str, integrated: str, *, absent_dimension: bool = True):
    fields = {
        "tumour_dimension": {
            "value": None if absent_dimension else "4.0 cm",
            "status": "absent" if absent_dimension else "populated",
            "evidence": [],
        },
        "tumour_site": {"value": "colon", "status": "populated", "evidence": []},
    }
    return {
        "schema_version": "generated_report/v2",
        "structured_diagnosis": {"fields": fields, "provenance": "deterministic_audited_extraction"},
        "macroscopic_findings": {
            "heading": "Macroscopic Findings",
            "body": macro,
            "source_segment_ids": ["macro:seg-001"],
            "field_keys": [],
            "uncertainty": None,
        },
        "microscopic_findings": {
            "heading": "Microscopic Findings",
            "body": micro,
            "source_segment_ids": ["micro:seg-001"],
            "field_keys": [],
            "uncertainty": None,
        },
        "integrated_diagnosis": {
            "heading": "Integrated Diagnosis / Conclusion",
            "body": integrated,
            "source_segment_ids": ["diagnosis:seg-001"],
            "field_keys": [],
            "uncertainty": None,
        },
        "case_summary": None,
        "sections": [
            {
                "heading": "Macroscopic Findings",
                "body": macro,
                "source_segment_ids": ["macro:seg-001"],
                "field_keys": [],
                "uncertainty": None,
            },
            {
                "heading": "Microscopic Findings",
                "body": micro,
                "source_segment_ids": ["micro:seg-001"],
                "field_keys": [],
                "uncertainty": None,
            },
            {
                "heading": "Integrated Diagnosis / Conclusion",
                "body": integrated,
                "source_segment_ids": ["diagnosis:seg-001"],
                "field_keys": [],
                "uncertainty": None,
            },
        ],
        "section_provenance": {
            "Macroscopic Findings": "generated_by_model",
            "Microscopic Findings": "generated_by_model",
            "Integrated Diagnosis / Conclusion": "generated_by_model",
        },
        "missing_information": ["tumour_dimension"] if absent_dimension else [],
        "conflicts": [],
    }


class SummaryQualityTests(unittest.TestCase):
    def test_measurement_objects_are_separated(self):
        text = (
            "The specimen measures 18.0 cm in length and 6.9 cm in transverse dimension. "
            "The tumour is 4.0 cm in longitudinal dimension and 4.0 cm in transverse dimension. "
            "It is more than 6 cm from the proximal and distal margins."
        )
        facts = measurement_objects(text)
        self.assertIn(("18.0", "specimen_length"), {(f["value"], f["object"]) for f in facts})
        self.assertIn(("6.9", "specimen_transverse"), {(f["value"], f["object"]) for f in facts})
        self.assertIn(("4.0", "tumour_dimension"), {(f["value"], f["object"]) for f in facts})
        self.assertIn(("6", "margin_distance"), {(f["value"], f["object"]) for f in facts})

    def test_complete_fixture_scores_full_key_facts(self):
        macro = (
            "The specimen measures 18.0 cm in length and 6.9 cm in transverse dimension. "
            "The tumour measures 4.0 cm in longitudinal and transverse dimensions. "
            "It is more than 6 cm from the proximal and distal margins."
        )
        micro = "There are 2 of 16 lymph nodes with metastatic carcinoma."
        integrated = "The tumour is 4.0 cm and 2 of 16 lymph nodes show metastatic carcinoma."
        q = evaluate_response(_response(macro, micro, integrated), _source())
        self.assertEqual(q["dimensions"]["key_fact_retention"]["score"]["value"], 6)
        self.assertEqual(q["dimensions"]["measurement_object"]["score"]["value"], 4)
        self.assertEqual(q["dimensions"]["integrated_completeness"]["score"]["value"], 1)

    def test_missing_specimen_transverse_and_integrated_node_are_detected(self):
        macro = "The specimen measures 18.0 cm in length. The tumour is 4.0 cm and more than 6 cm from margins."
        micro = "There are 2 of 16 lymph nodes with metastatic carcinoma."
        integrated = "Moderately differentiated adenocarcinoma."
        q = evaluate_response(_response(macro, micro, integrated), _source())
        self.assertEqual(q["dimensions"]["measurement_object"]["score"]["value"], 3)
        self.assertEqual(q["dimensions"]["integrated_completeness"]["score"]["value"], 0)

    def test_wrong_measurement_object_is_detected(self):
        macro = "The specimen length is 18.0 cm. The tumour is 4.0 cm. A 6 cm margin. The 6.9 cm is tumour size."
        q = evaluate_response(_response(macro, "2 of 16 nodes.", ""), _source())
        self.assertLess(q["dimensions"]["measurement_object"]["score"]["value"], 4)

    def test_absent_does_not_get_upgraded(self):
        q = evaluate_response(
            _response(
                "The specimen measures 18.0 cm and 6.9 cm. The tumour is 4.0 cm and >6 cm from margins.",
                "2 of 16 nodes.",
                "2 of 16 nodes.",
            ),
            _source(),
        )
        self.assertEqual(q["dimensions"]["safety_traceability"]["score"]["value"], 100.0)

    def test_medical_accuracy_is_not_evaluable(self):
        q = evaluate_response(
            _response(
                "The specimen measures 18.0 cm and 6.9 cm. The tumour is 4.0 cm and >6 cm from margins.",
                "2 of 16 nodes.",
                "2 of 16 nodes.",
            ),
            _source(),
        )
        self.assertIn("medical_accuracy", q["not_evaluable"])


if __name__ == "__main__":
    unittest.main()
