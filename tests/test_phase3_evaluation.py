"""Tests for the Task 14 offline evaluation helpers; no model calls."""
from __future__ import annotations

import unittest

from scripts.evaluation.run_phase3_evaluation import (
    evidence_check,
    metric,
    normalise,
    pct,
    render_markdown,
)


class Phase3EvaluationTests(unittest.TestCase):
    def test_evidence_check_counts_only_populated_evidence(self):
        fields = {
            "tumour_site": {
                "value": "colon",
                "status": "populated",
                "evidence": [{"segment_id": "seg-001", "quote": "the tumour is in the colon"}],
            },
            "lymph_node_status": {"value": None, "status": "absent", "evidence": []},
        }
        segments = [{"segment_id": "seg-001", "text": "the tumour is in the colon"}]
        result = evidence_check(fields, segments)
        self.assertEqual(result["field_count"], 2)
        self.assertEqual(result["populated"], 1)
        self.assertEqual(result["populated_with_evidence"], 1)
        self.assertEqual(result["valid_source_ids"], 1)
        self.assertEqual(result["exact_quotes"], 1)

    def test_evidence_check_flags_unknown_source(self):
        fields = {
            "tumour_site": {
                "value": "colon",
                "status": "populated",
                "evidence": [{"segment_id": "missing", "quote": "colon"}],
            }
        }
        result = evidence_check(fields, [{"segment_id": "seg-001", "text": "colon"}])
        self.assertEqual(result["valid_source_ids"], 0)
        self.assertEqual(result["quote_items"], 0)

    def test_metric_keeps_denominator_and_not_evaluable(self):
        item = metric(value=None, numerator=0, denominator=0, sample_n=0, status="not_evaluable", note="no data")
        self.assertEqual(item["status"], "not_evaluable")
        self.assertEqual(item["denominator"], 0)
        self.assertIsNone(item["value"])

    def test_normalise_and_pct(self):
        self.assertEqual(normalise("  A\n B  "), "a b")
        self.assertEqual(pct(1, 4), 25.0)
        self.assertIsNone(pct(0, 0))

    def test_render_markdown_contains_limitations_and_not_evaluable(self):
        report = {
            "metadata": {"generated_at": "x", "script_version": "v"},
            "inventory": {"counts": {"total_rows": 0, "real_report_rows": 0, "real_pipeline_rows": 0, "real_baseline_rows": 0, "synthetic_rows": 0, "rows_with_pass_b_output": 0, "rows_with_summary_output": 0, "rows_with_trace": 0, "summary_run_rows": 0}},
            "modules": {"pass_a": {"status": "not_evaluable", "metrics": {}, "not_evaluable": [{"metric": "x", "reason": "y"}]}},
            "limitations": ["no gold"],
        }
        text = render_markdown(report)
        self.assertIn("not_evaluable", text)
        self.assertIn("no gold", text)


if __name__ == "__main__":
    unittest.main()
