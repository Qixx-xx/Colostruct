"""Phase 3 Task 14 offline evaluation.

Reads existing artifacts only.  It never calls a model, ASR, Pass A/B, Audit,
or the API pipeline.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:  # script-mode import
    from summary_quality import EXPECTED
    from summary_quality import evaluate_paths as evaluate_summary_v2_quality
    from summary_quality_gate import evaluate_paths as evaluate_v2_gates
except ImportError:  # package/test import
    from .summary_quality import EXPECTED
    from .summary_quality import evaluate_paths as evaluate_summary_v2_quality
    from .summary_quality_gate import evaluate_paths as evaluate_v2_gates

SCRIPT_VERSION = "phase3-task14-evaluation/1.0"
DEFAULT_WORKSPACE = Path(
    os.environ.get("COLOSTRUCT_PHASE3_WORKSPACE", ".")
).resolve()
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "docs" / "phase3-quality-evaluation"
REPORT_IDS = ["36800", "37625", "37975", "39088", "39246", "40504", "40505", "41451", "43090", "43391"]
FIELD_KEYS = [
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
]
VALID_STATUSES = {"populated", "absent", "flagged"}
NEGATIONS = {"no", "not", "without", "absent", "negative", "none", "未", "无", "未见", "阴性"}
SUMMARY_RUNS = [
    ("task5_v1", "colostruct_phase3_task5_36800_summary_only", "summary_only_response.json", "v1", "success"),
    ("task7_v1", "colostruct_phase3_task7_36800_summary_only", "failure_metadata.json", "v1", "failed"),
    ("task9_v1", "colostruct_phase3_task9_36800_summary_only", "summary_only_response.json", "v1", "success"),
    ("task11_pre_v2", "colostruct_phase3_task11_36800_summary_only", "summary_only_response.json", "v1", "success"),
    ("task15b_v2_failed", "colostruct_phase3_task15b_36800_summary_v2_only", "summary_failure_metadata.json", "v2", "failed"),
    ("task15b_r2_v2", "colostruct_phase3_task15b_r2_36800_summary_v2_only", "summary_only_response.json", "v2", "success"),
    ("task17a_v2", "colostruct_phase3_task17a_36800_summary_v2_only", "summary_only_response.json", "v2", "success"),
]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def as_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    return []


def words(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text or "", flags=re.UNICODE))


def numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", text or "")


def negations(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z]+", (text or "").lower()) if tok in NEGATIONS]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def metric(
    *,
    value: Any = None,
    numerator: int | float | None = None,
    denominator: int | float | None = None,
    sample_n: int | None = None,
    status: str = "evaluated",
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "value": value,
        "numerator": numerator,
        "denominator": denominator,
        "sample_n": sample_n,
        "status": status,
        "note": note,
    }


def pct(numerator: int, denominator: int) -> float | None:
    return round(100.0 * numerator / denominator, 2) if denominator else None


def segment_map(segments: list[dict]) -> dict[str, dict]:
    return {str(s.get("segment_id")): s for s in segments if s.get("segment_id") is not None}


def evidence_check(fields: dict, segments: list[dict]) -> dict[str, Any]:
    source = segment_map(segments)
    populated = 0
    populated_with_evidence = 0
    evidence_items = 0
    valid_ids = 0
    exact_quotes = 0
    quote_items = 0
    status_counts = Counter()
    invalid_status = []
    for key in FIELD_KEYS:
        field = fields.get(key) or {}
        status = str(field.get("status") or "")
        status_counts[status] += 1
        if status not in VALID_STATUSES:
            invalid_status.append(key)
        if status != "populated":
            continue
        populated += 1
        evidence = as_list(field.get("evidence"))
        if evidence:
            populated_with_evidence += 1
        for ev in evidence:
            evidence_items += 1
            sid = str(ev.get("segment_id") or "")
            if sid in source:
                valid_ids += 1
                quote_items += 1
                quote = normalise(str(ev.get("quote") or ""))
                text = normalise(str(source[sid].get("text") or ""))
                if quote and quote in text:
                    exact_quotes += 1
    return {
        "field_count": len(fields),
        "missing_fields": sorted(set(FIELD_KEYS) - set(fields)),
        "extra_fields": sorted(set(fields) - set(FIELD_KEYS)),
        "status_counts": dict(status_counts),
        "invalid_status": invalid_status,
        "populated": populated,
        "populated_with_evidence": populated_with_evidence,
        "evidence_items": evidence_items,
        "valid_source_ids": valid_ids,
        "quote_items": quote_items,
        "exact_quotes": exact_quotes,
    }


def scan_inventory(workspace: Path) -> dict[str, Any]:
    ocr = workspace / "test_materials_v1" / "ocr_raw"
    baseline = workspace / "pass_b_baseline_10_cases"
    synth_root = workspace / "hk_clinical_synthetic_audit_20261123" / "extracted" / "hk-clinical-synthetic"
    cases = []

    for rid in REPORT_IDS:
        pages = sorted(ocr.glob(f"{rid}_image*.txt"))
        cases.append(
            {
                "case_id": rid,
                "data_type": "real_report_reference",
                "source": "test_materials_v1/ocr_raw",
                "diagnosis_input": False,
                "macro_input": bool(pages[1].exists()) if len(pages) > 1 else False,
                "micro_input": bool(pages[2].exists()) if len(pages) > 2 else False,
                "pass_a_output": False,
                "pass_b_output": False,
                "audit_output": False,
                "summary_output": False,
                "trace": False,
                "reference_report": len(pages) == 3,
                "gold_status": "ocr_reference_not_gold",
                "evaluable_for": ["report_structure", "reference_length"],
            }
        )

    phase2b = workspace / "colostruct_phase2b_36800"
    cases.append(
        {
            "case_id": "36800",
            "data_type": "real_engineering_run",
            "source": "colostruct_phase2b_36800",
            "diagnosis_input": (phase2b / "asr_raw_diagnosis.json").exists(),
            "macro_input": (phase2b / "asr_raw_macro_merged.json").exists(),
            "micro_input": (phase2b / "asr_raw_micro.json").exists(),
            "pass_a_output": (phase2b / "asr_cleaned_segments.json").exists(),
            "pass_b_output": (phase2b / "audit_result.json").exists(),
            "audit_output": (phase2b / "audit_result.json").exists(),
            "summary_output": (phase2b / "api_response_final.json").exists(),
            "trace": (phase2b / "final_native_trace.json").exists(),
            "reference_report": True,
            "gold_status": "no_independent_gold",
            "evaluable_for": ["pass_a_lexical", "pass_b_schema_evidence", "audit", "summary", "pipeline"],
        }
    )

    baseline_ids = sorted(
        {p.stem for p in (baseline / "inputs").glob("*.json")}
        | {p.stem for p in (baseline / "extractions").glob("*.json")}
        | {p.stem for p in (baseline / "audited").glob("*.json")}
    )
    for cid in baseline_ids:
        cases.append(
            {
                "case_id": cid,
                "data_type": "real_baseline_engineering",
                "source": "pass_b_baseline_10_cases",
                "diagnosis_input": (baseline / "inputs" / f"{cid}.json").exists(),
                "macro_input": False,
                "micro_input": False,
                "pass_a_output": False,
                "pass_b_output": (baseline / "extractions" / f"{cid}.json").exists(),
                "audit_output": (baseline / "audited" / f"{cid}.json").exists(),
                "summary_output": False,
                "trace": False,
                "reference_report": (baseline / "answers" / f"{cid}.json").exists(),
                "gold_status": "reference_answer_not_gold",
                "evaluable_for": ["pass_b_schema_evidence", "audit"],
            }
        )

    synth_cases_path = synth_root / "data" / "cases.jsonl"
    if synth_cases_path.exists():
        for line in synth_cases_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                case = json.loads(line)
            except json.JSONDecodeError:
                continue
            cid = str(case.get("case_id") or case.get("id") or "unknown")
            cases.append(
                {
                    "case_id": cid,
                    "data_type": "synthetic",
                    "source": "hk_clinical_synthetic_audit_20261123",
                    "diagnosis_input": False,
                    "macro_input": False,
                    "micro_input": False,
                    "pass_a_output": False,
                    "pass_b_output": False,
                    "audit_output": False,
                    "summary_output": False,
                    "trace": False,
                    "reference_report": False,
                    "gold_status": "synthetic_facts_not_clinical_gold",
                    "evaluable_for": ["synthetic_structure_only"],
                }
            )

    total = len(cases)
    by_type = Counter(c["data_type"] for c in cases)
    summary_runs = []
    for name, dirname, filename, version, expected in SUMMARY_RUNS:
        base = workspace / dirname
        output = base / filename
        traces = list(base.glob("pipe-*.json"))
        if not output.exists() and not traces:
            continue
        summary_runs.append(
            {
                "run": name,
                "case_id": "36800",
                "expected_version": version,
                "summary_output": output.exists(),
                "trace": traces[0].exists() if traces else False,
                "status": "success" if name != "task7_v1" else "failed",
            }
        )
    return {
        "cases": cases,
        "summary_runs": summary_runs,
        "counts": {
            "total_rows": total,
            "by_type": dict(by_type),
            "real_report_rows": sum(1 for c in cases if c["data_type"] == "real_report_reference"),
            "real_pipeline_rows": sum(1 for c in cases if c["data_type"] == "real_engineering_run"),
            "real_baseline_rows": sum(1 for c in cases if c["data_type"] == "real_baseline_engineering"),
            "synthetic_rows": sum(1 for c in cases if c["data_type"] == "synthetic"),
            "summary_run_rows": len(summary_runs),
            "rows_with_reference_report": sum(1 for c in cases if c["reference_report"]),
            "rows_with_pass_b_output": sum(1 for c in cases if c["pass_b_output"]),
            "rows_with_summary_output": sum(1 for c in cases if c["summary_output"]),
            "rows_with_trace": sum(1 for c in cases if c["trace"]),
        },
        "notes": [
            "Counts are data rows, not independent clinical cases.",
            "Synthetic HK cases are clinical-document seeds, not colorectal pathology Summary samples.",
            "Real report OCR is a structure/length reference, not a field-level clinical Gold.",
            "Reference answers are not independent clinical Gold.",
        ],
    }


def eval_pass_a(workspace: Path) -> dict[str, Any]:
    base = workspace / "colostruct_phase2b_36800"
    raw_path = base / "asr_raw_diagnosis.json"
    clean_path = base / "asr_cleaned_segments.json"
    if not raw_path.exists() or not clean_path.exists():
        return {
            "status": "not_evaluable",
            "metrics": {},
            "not_evaluable": [{"metric": "pass_a_all", "reason": "No paired raw ASR / Pass A artifacts."}],
        }
    raw = load_json(raw_path)
    clean = load_json(clean_path)
    raw_segments = as_list(raw.get("segments"))
    clean_segments = as_list(clean)
    raw_text = " ".join(str(s.get("text") or "") for s in raw_segments)
    clean_text = " ".join(str(s.get("text") or "") for s in clean_segments)
    raw_nums = numbers(raw_text)
    clean_nums = numbers(clean_text)
    raw_neg = negations(raw_text)
    clean_neg = negations(clean_text)
    return {
        "status": "partial",
        "metrics": {
            "segments_raw": metric(value=len(raw_segments), sample_n=1),
            "segments_clean": metric(value=len(clean_segments), sample_n=1),
            "chars_raw": metric(value=len(raw_text), sample_n=1),
            "chars_clean": metric(value=len(clean_text), sample_n=1),
            "numeric_retention": metric(
                value=pct(len(set(raw_nums) & set(clean_nums)), len(set(raw_nums))) if raw_nums else None,
                numerator=len(set(raw_nums) & set(clean_nums)),
                denominator=len(set(raw_nums)),
                sample_n=1,
                status="evaluated" if raw_nums else "not_evaluable",
                note="Lexical numeric-token retention, not semantic correctness." if raw_nums else "No numeric tokens in raw ASR text.",
            ),
            "negation_retention": metric(
                value=pct(len(set(raw_neg) & set(clean_neg)), len(set(raw_neg))),
                numerator=len(set(raw_neg) & set(clean_neg)),
                denominator=len(set(raw_neg)),
                sample_n=1,
                note="Lexical negation-token retention, not fact-level correctness.",
            ),
        },
        "not_evaluable": [
            {"metric": "medical_term_correction", "reason": "No independent corrected reference."},
            {"metric": "critical_fact_retention_semantic", "reason": "No independent semantic Gold."},
            {"metric": "error_rewrite_rate", "reason": "No annotated Pass A error labels."},
            {"metric": "wer_cer", "reason": "Reports are edited documents, not verbatim ground truth."},
        ],
        "sample_n": 1,
        "data": "36800 raw ASR diagnosis vs Pass A clean segments",
    }


def eval_pass_b(workspace: Path) -> dict[str, Any]:
    baseline = workspace / "pass_b_baseline_10_cases"
    rows = []
    for p in sorted((baseline / "extractions").glob("*.json")):
        cid = p.stem
        input_path = baseline / "inputs" / f"{cid}.json"
        audited_path = baseline / "audited" / f"{cid}.json"
        if not input_path.exists():
            continue
        segments = load_json(input_path)
        fields = (load_json(p) or {}).get("fields") or {}
        check = evidence_check(fields, segments)
        audited_fields = ((load_json(audited_path).get("fields") if audited_path.exists() else {}) or {})
        rows.append({"case_id": cid, **check, "audited_fields": len(audited_fields)})
    phase2b = workspace / "colostruct_phase2b_36800"
    phase2b_input = phase2b / "api_response_final.json"
    if phase2b_input.exists():
        payload = load_json(phase2b_input)
        diag = (payload.get("diagnosis") or {}).get("data") or {}
        fields = diag.get("fields") or {}
        segments = diag.get("clean_segments") or []
        if fields:
            rows.append({"case_id": "36800", **evidence_check(fields, segments), "audited_fields": len(fields)})
    if not rows:
        return {
            "status": "not_evaluable",
            "metrics": {},
            "not_evaluable": [{"metric": "pass_b_all", "reason": "No extraction + input pairs."}],
        }
    field_counts = [r["field_count"] for r in rows]
    statuses = Counter()
    for r in rows:
        statuses.update(r["status_counts"])
    populated = sum(r["populated"] for r in rows)
    with_evidence = sum(r["populated_with_evidence"] for r in rows)
    evidence_items = sum(r["evidence_items"] for r in rows)
    valid = sum(r["valid_source_ids"] for r in rows)
    quote_items = sum(r["quote_items"] for r in rows)
    exact = sum(r["exact_quotes"] for r in rows)
    return {
        "status": "partial",
        "metrics": {
            "cases": metric(value=len(rows), sample_n=len(rows)),
            "field_count_15": metric(
                value=pct(sum(1 for n in field_counts if n == 15), len(rows)),
                numerator=sum(1 for n in field_counts if n == 15),
                denominator=len(rows),
                sample_n=len(rows),
            ),
            "status_valid_fields": metric(
                value=pct(sum(len(FIELD_KEYS) - len(r["invalid_status"]) for r in rows), len(rows) * len(FIELD_KEYS)),
                numerator=sum(len(FIELD_KEYS) - len(r["invalid_status"]) for r in rows),
                denominator=len(rows) * len(FIELD_KEYS),
                sample_n=len(rows),
            ),
            "populated_with_evidence": metric(
                value=pct(with_evidence, populated),
                numerator=with_evidence,
                denominator=populated,
                sample_n=len(rows),
            ),
            "source_id_validity": metric(
                value=pct(valid, evidence_items),
                numerator=valid,
                denominator=evidence_items,
                sample_n=len(rows),
            ),
            "exact_quote_match": metric(
                value=pct(exact, quote_items),
                numerator=exact,
                denominator=quote_items,
                sample_n=len(rows),
                note="Exact normalized substring check; paraphrased/OCR-shifted quotes fail.",
            ),
            "status_distribution": dict(statuses),
        },
        "not_evaluable": [
            {"metric": "field_value_accuracy", "reason": "Reference answers are not independent clinical Gold."},
            {"metric": "evidence_semantic_support", "reason": "Requires semantic/professional review."},
            {"metric": "medical_fact_correctness", "reason": "No clinical Gold."},
        ],
        "rows": rows,
        "sample_n": len(rows),
    }


def eval_audit(workspace: Path) -> dict[str, Any]:
    baseline = workspace / "pass_b_baseline_10_cases"
    rows = []
    for p in sorted((baseline / "audited").glob("*.json")):
        fields = (load_json(p) or {}).get("fields") or {}
        statuses = Counter(str(v.get("status") or "") for v in fields.values())
        rows.append(
            {
                "case_id": p.stem,
                "fields": len(fields),
                "statuses": dict(statuses),
                "flagged": statuses.get("flagged", 0),
                "has_block": bool((load_json(p) or {}).get("has_block")),
                "validation_msgs": sum(1 for v in fields.values() if v.get("validation_msg")),
            }
        )
    phase2b = workspace / "colostruct_phase2b_36800" / "audit_result.json"
    if phase2b.exists():
        d = load_json(phase2b)
        fields = d.get("fields") or {}
        statuses = Counter(str(v.get("status") or "") for v in fields.values())
        rows.append(
            {
                "case_id": "36800",
                "fields": len(fields),
                "statuses": dict(statuses),
                "flagged": statuses.get("flagged", 0),
                "has_block": bool(d.get("has_block")),
                "validation_msgs": sum(1 for v in fields.values() if v.get("validation_msg")),
            }
        )
    if not rows:
        return {"status": "not_evaluable", "metrics": {}, "not_evaluable": [{"metric": "audit_all", "reason": "No audit artifacts."}]}
    return {
        "status": "partial",
        "metrics": {
            "cases": metric(value=len(rows), sample_n=len(rows)),
            "field_schema_15": metric(
                value=pct(sum(1 for r in rows if r["fields"] == 15), len(rows)),
                numerator=sum(1 for r in rows if r["fields"] == 15),
                denominator=len(rows),
                sample_n=len(rows),
            ),
            "flagged_fields_total": metric(value=sum(r["flagged"] for r in rows), sample_n=len(rows)),
            "validation_messages_total": metric(value=sum(r["validation_msgs"] for r in rows), sample_n=len(rows)),
        },
        "not_evaluable": [
            {"metric": "audit_semantic_correctness", "reason": "No professional adjudication."},
            {"metric": "conflict_completeness", "reason": "Only explicit markers are detectable."},
        ],
        "rows": rows,
        "sample_n": len(rows),
    }


def find_v2_report_sections(report: dict) -> list[dict]:
    return report.get("sections") or []


def eval_summary(workspace: Path) -> dict[str, Any]:
    input_path = workspace / "colostruct_phase2b_36800" / "api_response_final.json"
    source = load_json(input_path) if input_path.exists() else {}
    diag = (source.get("diagnosis") or {}).get("data") or {}
    macro = (source.get("macro") or {}).get("data") or {}
    micro = (source.get("micro") or {}).get("data") or {}
    source_ids = set()
    for prefix, data in (("diagnosis", diag), ("macro", macro), ("micro", micro)):
        for seg in data.get("clean_segments") or []:
            source_ids.add(f"{prefix}:{seg.get('segment_id')}")
    runs = []
    for name, dirname, filename, version, expected in SUMMARY_RUNS:
        base = workspace / dirname
        path = base / filename
        record = {
            "run": name,
            "version": version,
            "expected_status": expected,
            "path": str(path) if path.exists() else None,
            "status": "missing",
            "schema_version": None,
            "sections": 0,
            "headings": [],
            "structured_fields": 0,
            "required_components": {},
            "provenance": {},
            "fallback_sections": [],
            "source_ids_valid": None,
            "field_coverage": None,
            "case_summary_present": False,
            "length_chars": 0,
            "length_words": 0,
            "failure_reason": None,
        }
        if not path.exists():
            runs.append(record)
            continue
        data = load_json(path)
        if "failure" in filename:
            record["status"] = "failed"
            record["version"] = version
            record["failure_reason"] = data.get("error") or data.get("failure_stage")
            runs.append(record)
            continue
        record["status"] = "success"
        record["schema_version"] = data.get("schema_version")
        actual_v2 = str(record["schema_version"] or "").endswith("/v2")
        record["version"] = "v2" if actual_v2 else "v1"
        if actual_v2:
            sections = find_v2_report_sections(data)
            record["sections"] = len(sections)
            record["headings"] = [s.get("heading") for s in sections]
            record["structured_fields"] = len((data.get("structured_diagnosis") or {}).get("fields") or {})
            record["required_components"] = {
                "macroscopic_findings": bool(data.get("macroscopic_findings")),
                "microscopic_findings": bool(data.get("microscopic_findings")),
                "integrated_diagnosis": bool(data.get("integrated_diagnosis")),
            }
            record["case_summary_present"] = bool(data.get("case_summary"))
            record["length_chars"] = sum(len(s.get("body") or "") for s in sections)
            record["length_words"] = sum(words(s.get("body") or "") for s in sections)
            for sec in sections:
                source_list = sec.get("source_segment_ids") or []
                record["source_ids_valid"] = True
                if any(sid not in source_ids for sid in source_list):
                    record["source_ids_valid"] = False
            coverage = data.get("structured_diagnosis") or {}
            populated = [k for k, v in (coverage.get("fields") or {}).items() if v.get("status") == "populated"]
            record["field_coverage"] = {
                "populated": len(populated),
                "missing": coverage.get("missing_information") or [],
            }
            record["provenance"] = {
                (s.get("heading") or ""): "present" for s in sections
            }
        else:
            sections = data.get("sections") or []
            record["sections"] = len(sections)
            record["headings"] = [s.get("heading") for s in sections]
            record["length_chars"] = sum(len(s.get("body") or "") for s in sections)
            record["length_words"] = sum(words(s.get("body") or "") for s in sections)
            record["structured_fields"] = 0
            record["field_coverage"] = None
            record["provenance"] = {"legacy_v1_sections": True}
            record["source_ids_valid"] = all(
                sid in source_ids for s in sections for sid in (s.get("source_segment_ids") or [])
            )
        runs.append(record)
    successes = [r for r in runs if r["status"] == "success"]
    v2 = [r for r in successes if r["version"] == "v2"]
    v2_status = "evaluated" if v2 else "not_evaluable"
    v2_note = None if v2 else "No real generated_report/v2 Summary artifact is available; Task 13 v2 exists in tests only."
    return {
        "status": "partial",
        "metrics": {
            "runs": metric(value=len(runs), sample_n=len(runs)),
            "successful_runs": metric(value=len(successes), sample_n=len(runs)),
            "failed_runs": metric(value=len(runs) - len(successes), sample_n=len(runs)),
            "v2_structured_fields_15": metric(
                value=pct(sum(1 for r in v2 if r["structured_fields"] == 15), len(v2)) if v2 else None,
                numerator=sum(1 for r in v2 if r["structured_fields"] == 15),
                denominator=len(v2),
                sample_n=len(v2),
                status=v2_status,
                note=v2_note,
            ),
            "v2_required_components": metric(
                value=sum(1 for r in v2 if all(r["required_components"].values())) if v2 else None,
                numerator=sum(1 for r in v2 if all(r["required_components"].values())),
                denominator=len(v2),
                sample_n=len(v2),
                status=v2_status,
                note=v2_note,
            ),
            "v2_case_summary_optional": metric(
                value=sum(1 for r in v2 if not r["case_summary_present"]) if v2 else None,
                sample_n=len(v2),
                status=v2_status,
                note="Number of v2 runs with optional Case Summary omitted." if v2 else v2_note,
            ),
            "v2_source_ids_valid": metric(
                value=pct(sum(1 for r in v2 if r["source_ids_valid"]), len(v2)) if v2 else None,
                numerator=sum(1 for r in v2 if r["source_ids_valid"]),
                denominator=len(v2),
                sample_n=len(v2),
                status=v2_status,
                note=v2_note,
            ),
        },
        "not_evaluable": [
            {"metric": "summary_medical_accuracy", "reason": "No independent clinical Gold."},
            {"metric": "summary_fact_fidelity_semantic", "reason": "Requires professional/semantic review."},
            {"metric": "asr_noise_rate", "reason": "No authoritative ASR reference for these outputs."},
            {"metric": "chapter_semantic_coherence", "reason": "No adjudicated quality labels."},
        ],
        "runs": runs,
        "sample_n": len(runs),
    }


def eval_pipeline(workspace: Path) -> dict[str, Any]:
    trace_path = workspace / "colostruct_phase2b_36800" / "final_native_trace.json"
    rows = []
    if trace_path.exists():
        trace = load_json(trace_path)
        stages = trace.get("stages") or []
        rows.append(
            {
                "case_id": "36800",
                "trace": str(trace_path),
                "status": "success" if all(s.get("status") == "success" for s in stages) else "failed",
                "stages": len(stages),
                "stage_names": [s.get("stage_name") for s in stages],
                "timings_ms": {s.get("stage_name"): s.get("elapsed_ms") for s in stages},
                "failed_stages": [s.get("stage_name") for s in stages if s.get("status") != "success"],
            }
        )
    summary_rows = []
    for name, dirname, filename, version, expected in SUMMARY_RUNS:
        base = workspace / dirname
        path = base / filename
        if not path.exists():
            continue
        if "failure" in filename:
            summary_rows.append(
                {
                    "run": name,
                    "status": "failed",
                    "trace": bool(list(base.glob("pipe-*.json"))),
                    "elapsed_ms": None,
                }
            )
            continue
        trace_files = list(base.glob("pipe-*.json"))
        trace = load_json(trace_files[0]) if trace_files else {}
        stage = next((s for s in trace.get("stages") or [] if s.get("stage_name") == "summary"), {})
        details = stage.get("details") or {}
        summary_rows.append(
            {
                "run": name,
                "status": stage.get("status"),
                "trace": bool(trace),
                "elapsed_ms": stage.get("elapsed_ms"),
                "model_calls": details.get("model_calls"),
                "fallback_used": details.get("fallback_used"),
                "model_call_traces": details.get("calls"),
                "code_version": trace.get("code_version"),
            }
        )
    success = sum(1 for r in rows if r["status"] == "success")
    summary_success = sum(1 for r in summary_rows if r["status"] == "success")
    return {
        "status": "partial",
        "metrics": {
            "full_pipeline_runs": metric(value=len(rows), sample_n=len(rows)),
            "full_pipeline_success": metric(value=success, numerator=success, denominator=len(rows), sample_n=len(rows)),
            "summary_runs": metric(value=len(summary_rows), sample_n=len(summary_rows)),
            "summary_success": metric(value=summary_success, numerator=summary_success, denominator=len(summary_rows), sample_n=len(summary_rows)),
            "trace_available": metric(
                value=pct(sum(1 for r in summary_rows if r["trace"]), len(summary_rows)),
                numerator=sum(1 for r in summary_rows if r["trace"]),
                denominator=len(summary_rows),
                sample_n=len(summary_rows),
            ),
        },
        "not_evaluable": [
            {"metric": "pipeline_success_across_cases", "reason": "Only one complete pipeline run is available; not a population estimate."},
            {"metric": "stage_latency_distribution", "reason": "Single 36800 trace; not a performance distribution."},
        ],
        "rows": rows,
        "summary_rows": summary_rows,
        "sample_n": len(rows) + len(summary_rows),
    }


def eval_summary_quality(workspace: Path) -> dict[str, Any]:
    # Prefer the latest Task 17A output, then the Task 15B-R2 baseline.
    candidates = [
        workspace / "colostruct_phase3_task17a_36800_summary_v2_only" / "summary_only_response.json",
        workspace / "colostruct_phase3_task15b_r2_36800_summary_v2_only" / "summary_only_response.json",
    ]
    response = next((p for p in candidates if p.exists()), None)
    source = workspace / "colostruct_phase2b_36800" / "api_response_final.json"
    if response is None or not source.exists():
        return {
            "status": "not_evaluable",
            "metrics": {},
            "not_evaluable": [{"metric": "summary_v2_quality", "reason": "No successful v2 output/source."}],
        }
    result = evaluate_summary_v2_quality(response, source)
    dims = result.get("dimensions") or {}

    def s(name: str) -> dict:
        value = (dims.get(name) or {}).get("score") or {}
        return {
            "value": value.get("value"),
            "numerator": value.get("numerator"),
            "denominator": value.get("denominator"),
            "sample_n": value.get("sample_n"),
            "status": value.get("status"),
            "note": value.get("note"),
        }

    return {
        "status": "partial",
        "metrics": {
            "engineering_structure": s("engineering_structure"),
            "key_fact_retention": s("key_fact_retention"),
            "measurement_object": s("measurement_object"),
            "terminology_asr_markers": s("terminology"),
            "integrated_completeness": s("integrated_completeness"),
            "safety_traceability": s("safety_traceability"),
        },
        "dimensions": dims,
        "not_evaluable": result.get("not_evaluable") or [],
        "sample_n": 1,
    }


def eval_quality_gate(workspace: Path) -> dict[str, Any]:
    source = workspace / "colostruct_phase2b_36800" / "api_response_final.json"
    candidates = {
        "task15b_r2": workspace / "colostruct_phase3_task15b_r2_36800_summary_v2_only" / "summary_only_response.json",
        "task17a": workspace / "colostruct_phase3_task17a_36800_summary_v2_only" / "summary_only_response.json",
    }
    runs = []
    for name, path in candidates.items():
        if not path.exists() or not source.exists():
            continue
        result = evaluate_v2_gates(path, source, expected_facts=EXPECTED)
        runs.append({"run": name, "result": result})
    if not runs:
        return {
            "status": "not_evaluable",
            "metrics": {},
            "not_evaluable": [{"metric": "summary_quality_gate", "reason": "No historical v2 output/source."}],
        }
    metrics = {
        "runs": metric(value=len(runs), sample_n=len(runs)),
        "blocked_runs": metric(
            value=sum(1 for r in runs if r["result"]["overall_status"] == "BLOCKED"),
            numerator=sum(1 for r in runs if r["result"]["overall_status"] == "BLOCKED"),
            denominator=len(runs),
            sample_n=len(runs),
        ),
        "warning_runs": metric(
            value=sum(1 for r in runs if r["result"]["overall_status"] == "WARNING"),
            numerator=sum(1 for r in runs if r["result"]["overall_status"] == "WARNING"),
            denominator=len(runs),
            sample_n=len(runs),
        ),
        "hard_failures_total": metric(value=sum(len(r["result"]["hard_failures"]) for r in runs), sample_n=len(runs)),
        "warnings_total": metric(value=sum(len(r["result"]["warnings"]) for r in runs), sample_n=len(runs)),
        "not_evaluable_total": metric(value=sum(len(r["result"]["not_evaluable"]) for r in runs), sample_n=len(runs)),
    }
    if any(r["result"]["overall_status"] == "BLOCKED" for r in runs):
        overall = "BLOCKED"
    elif any(r["result"]["overall_status"] == "WARNING" for r in runs):
        overall = "WARNING"
    else:
        overall = "PASS"
    return {
        "status": overall,
        "metrics": metrics,
        "gate_runs": runs,
        "sample_n": len(runs),
        "not_evaluable": [
            {"metric": "gate_medical_accuracy", "reason": "Gates do not adjudicate medical accuracy."},
            {"metric": "gate_upstream_consistency", "reason": "No upstream raw/Pass A artifact supplied."},
        ],
    }


def build_report(workspace: Path) -> dict[str, Any]:
    inventory = scan_inventory(workspace)
    modules = {
        "pass_a": eval_pass_a(workspace),
        "pass_b": eval_pass_b(workspace),
        "audit": eval_audit(workspace),
        "summary": eval_summary(workspace),
        "summary_quality": eval_summary_quality(workspace),
        "quality_gate": eval_quality_gate(workspace),
        "pipeline": eval_pipeline(workspace),
    }
    return {
        "schema_version": "phase3_evaluation/v1",
        "metadata": {
            "script_version": SCRIPT_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "workspace": str(workspace),
            "scope": "offline existing artifacts; no model/ASR/Pass A/B/Audit/Pipeline calls",
            "real_report_count": inventory["counts"]["real_report_rows"],
            "real_pipeline_count": inventory["counts"]["real_pipeline_rows"],
            "real_baseline_count": inventory["counts"]["real_baseline_rows"],
            "synthetic_count": inventory["counts"]["synthetic_rows"],
        },
        "inventory": inventory,
        "modules": modules,
        "limitations": [
            "No independent clinical Gold; no medical accuracy rate is claimed.",
            "36800 is one real engineering case, not a performance distribution.",
            "HK synthetic cases are 100 rows but not colorectal pathology Summary gold.",
            "OCR reports are structure/length references, not field-level Gold.",
            "Missing data is not treated as zero or PASS.",
        ],
    }


def _md_metric(name: str, m: dict) -> str:
    return f"- `{name}`: {m.get('value')} (numerator={m.get('numerator')}, denominator={m.get('denominator')}, sample_n={m.get('sample_n')}, status={m.get('status')})"


def render_markdown(report: dict[str, Any]) -> str:
    inv = report["inventory"]["counts"]
    lines = [
        "# Phase 3 Quality Evaluation Results",
        "",
        f"- Generated: {report['metadata']['generated_at']}",
        f"- Script: {report['metadata']['script_version']}",
        f"- Data rows: {inv['total_rows']}",
        f"- Real reports: {inv['real_report_rows']}",
        f"- Real pipeline rows: {inv['real_pipeline_rows']}",
        f"- Real baseline rows: {inv['real_baseline_rows']}",
        f"- Synthetic rows: {inv['synthetic_rows']}",
        f"- Rows with Pass B output: {inv['rows_with_pass_b_output']}",
        f"- Rows with Summary output: {inv['rows_with_summary_output']}",
        f"- Summary run rows: {inv.get('summary_run_rows', 0)}",
        f"- Rows with Trace: {inv['rows_with_trace']}",
        "",
        "> No independent clinical Gold; these are engineering/structural metrics only.",
        "",
    ]
    for module, data in report["modules"].items():
        lines.append(f"## {module}")
        lines.append(f"Status: **{data.get('status')}**")
        for name, m in (data.get("metrics") or {}).items():
            lines.append(_md_metric(name, m))
        if data.get("gate_runs"):
            lines.append("Gate runs:")
            for run in data["gate_runs"]:
                result = run["result"]
                lines.append(
                    f"- `{run['run']}`: {result.get('overall_status')} "
                    f"(blocked={len(result.get('hard_failures') or [])}, "
                    f"warnings={len(result.get('warnings') or [])}, "
                    f"not_evaluable={len(result.get('not_evaluable') or [])})"
                )
                if result.get("warnings"):
                    lines.append(
                        "  warning gates: "
                        + ", ".join(w["gate_id"] for w in result["warnings"])
                    )
        if data.get("not_evaluable"):
            lines.append("Not evaluable:")
            for item in data["not_evaluable"]:
                if isinstance(item, str):
                    lines.append(f"- `{item}`")
                else:
                    lines.append(f"- `{item['metric']}`: {item['reason']}")
        lines.append("")
    lines.append("## Limitations")
    for item in report["limitations"]:
        lines.append(f"- {item}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    report = build_report(args.workspace)
    args.out.mkdir(parents=True, exist_ok=True)
    json_path = args.out / "phase3_evaluation_results.json"
    md_path = args.out / "phase3_evaluation_results.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    (args.out / "phase3_data_inventory.json").write_text(
        json.dumps(report["inventory"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), "inventory": str(args.out / "phase3_data_inventory.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
