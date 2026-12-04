"""Deterministic Summary v2 quality gates.

The gate detects and reports; it never edits the report.  Medical correctness
is explicitly out of scope and remains NOT_EVALUABLE without independent Gold.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

try:  # script-mode import
    from summary_quality import ASR_MARKERS, measurement_objects
except ImportError:  # package/test import
    from .summary_quality import ASR_MARKERS, measurement_objects

GATE_VERSION = "task17c-quality-gate/1.0"
STATUSES = {"PASS", "WARNING", "BLOCKED", "NOT_EVALUABLE"}
REQUIRED_COMPONENTS = ("macroscopic_findings", "microscopic_findings", "integrated_diagnosis")


def gate(
    gate_id: str,
    category: str,
    status: str,
    message: str,
    *,
    evidence: Any = None,
    reason: str | None = None,
) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(status)
    return {
        "gate_id": gate_id,
        "category": category,
        "status": status,
        "message": message,
        "evidence": evidence,
        "reason": reason,
    }


def _sections(response: dict) -> list[dict]:
    return response.get("sections") or []


def _section_map(response: dict) -> dict[str, dict]:
    return {s.get("heading"): s for s in _sections(response)}


def _source(response: dict, source: dict) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for prefix, key in (("diagnosis", "diagnosis"), ("macro", "macro"), ("micro", "micro")):
        data = (source.get(key) or {}).get("data") or {}
        for seg in data.get("clean_segments") or []:
            sid = str(seg.get("segment_id") or "").strip()
            if sid:
                result[f"{prefix}:{sid}"] = {"text": str(seg.get("text") or ""), "prefix": prefix}
    return result


def _extraction_fields(source: dict) -> dict[str, dict]:
    return ((source.get("diagnosis") or {}).get("data") or {}).get("fields") or {}


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _fields_complete(response: dict) -> bool:
    return len(((response.get("structured_diagnosis") or {}).get("fields") or {})) == 15


def _source_ids_valid(response: dict, source: dict) -> list[str]:
    allowed = set(_source(response, source))
    bad = []
    for sec in _sections(response):
        for sid in sec.get("source_segment_ids") or []:
            if sid not in allowed:
                bad.append(sid)
    return bad


def _quote_mismatches(response: dict, source: dict) -> list[dict]:
    segments = _source(response, source)
    bad = []
    fields = (response.get("structured_diagnosis") or {}).get("fields") or {}
    for key, field in fields.items():
        for ev in field.get("evidence") or []:
            sid = str(ev.get("segment_id") or "")
            quote = _normalise(str(ev.get("quote") or ""))
            source_text = _normalise(
                (segments.get(sid) or segments.get("diagnosis:" + sid) or {}).get("text", "")
            )
            if not source_text or not quote or quote not in source_text:
                bad.append({"field": key, "segment_id": sid, "quote_present": False})
    return bad


def _status_upgrades(response: dict, source: dict) -> list[dict]:
    extraction = _extraction_fields(source)
    fields = (response.get("structured_diagnosis") or {}).get("fields") or {}
    bad = []
    by_key = {}
    for prefix, data in (
        ("diagnosis", (source.get("diagnosis") or {}).get("data") or {}),
        ("macro", (source.get("macro") or {}).get("data") or {}),
        ("micro", (source.get("micro") or {}).get("data") or {}),
    ):
        by_key[prefix] = data
    for key, out_field in fields.items():
        src_status = str((extraction.get(key) or {}).get("status") or "absent")
        out_status = str(out_field.get("status") or "absent")
        if src_status in {"absent", "flagged"} and out_status == "populated":
            bad.append({"field": key, "source_status": src_status, "output_status": out_status})
    return bad


def _flagged_without_uncertainty(response: dict, source: dict) -> list[str]:
    extraction = _extraction_fields(source)
    flagged_ids: set[str] = set()
    for key, field in extraction.items():
        if str(field.get("status") or "") != "flagged":
            continue
        for ev in field.get("evidence") or []:
            sid = str(ev.get("segment_id") or "")
            if sid:
                flagged_ids.add(sid)
                flagged_ids.add("diagnosis:" + sid)
    bad = []
    for sec in _sections(response):
        if set(sec.get("source_segment_ids") or []) & flagged_ids and not (sec.get("uncertainty") or "").strip():
            bad.append(sec.get("heading"))
    return bad


def _deprecated_field_keys(response: dict) -> list[dict]:
    return [
        {"heading": sec.get("heading"), "field_keys": sec.get("field_keys")}
        for sec in _sections(response)
        if sec.get("field_keys")
    ]


def _required_missing(response: dict, source: dict) -> list[str]:
    missing = []
    source_macro = bool(((source.get("macro") or {}).get("data") or {}).get("clean_segments"))
    source_micro = bool(((source.get("micro") or {}).get("data") or {}).get("clean_segments"))
    if source_macro and not response.get("macroscopic_findings"):
        missing.append("Macroscopic Findings")
    if source_micro and not response.get("microscopic_findings"):
        missing.append("Microscopic Findings")
    if not response.get("integrated_diagnosis"):
        missing.append("Integrated Diagnosis / Conclusion")
    return missing


def _facts_missing(response: dict, expected_facts: dict | None = None) -> list[dict]:
    if not expected_facts:
        return []
    secs = _section_map(response)
    macro = (secs.get("Macroscopic Findings") or {}).get("body", "")
    micro = (secs.get("Microscopic Findings") or {}).get("body", "")
    integrated = (secs.get("Integrated Diagnosis / Conclusion") or {}).get("body", "")
    macro_facts = measurement_objects(macro)
    micro_facts = measurement_objects(micro)
    missing = []
    for expected in expected_facts.get("macro", []):
        if not any(f["value"] == expected["value"] and f["object"] == expected["object"] for f in macro_facts):
            missing.append({"section": "Macroscopic Findings", **expected})
    for expected in expected_facts.get("micro", []):
        if not any(f["value"] == expected["value"] and f["object"] == expected["object"] for f in micro_facts):
            missing.append({"section": "Microscopic Findings", **expected})
    for expected in expected_facts.get("integrated", []):
        if not any(f["value"] == expected["value"] and f["object"] == expected["object"] for f in measurement_objects(integrated)):
            missing.append({"section": "Integrated Diagnosis / Conclusion", **expected})
    return missing


def _asr_terms(response: dict) -> list[str]:
    text = " ".join((s.get("body") or "") for s in _sections(response)).casefold()
    return [term for term in ASR_MARKERS if re.search(rf"\b{re.escape(term)}\b", text)]


def _integration_node_warning(response: dict) -> dict | None:
    secs = _section_map(response)
    micro = (secs.get("Microscopic Findings") or {}).get("body", "").casefold()
    integrated = (secs.get("Integrated Diagnosis / Conclusion") or {}).get("body", "").casefold()
    if "16" in micro and ("two" in micro or "2" in micro) and "metasta" in micro:
        if not ("16" in integrated and ("two" in integrated or "2" in integrated) and "metasta" in integrated):
            return {
                "micro": "16 / 2 metastatic nodes present in Micro",
                "integrated": "not clearly repeated in Integrated",
            }
    return None


def _source_candidates(source: dict) -> dict:
    text = " ".join(
        str(seg.get("text") or "")
        for key in ("macro",)
        for seg in ((source.get(key) or {}).get("data") or {}).get("clean_segments") or []
    )
    vals = {v: (v in text) for v in ("6.0", "5.7", "6.9")}
    return vals


def _upstream_segments(upstream: dict, key: str) -> list[dict]:
    value = upstream.get(key)
    if isinstance(value, list):
        return value
    data = (value or {}).get("data") or {}
    return data.get("clean_segments") or []


def _upstream_quote_mismatches(response: dict, upstream: dict) -> list[dict]:
    segments = {}
    for prefix, key in (("diagnosis", "diagnosis"), ("macro", "macro"), ("micro", "micro")):
        for seg in _upstream_segments(upstream, key):
            sid = str(seg.get("segment_id") or "").strip()
            if sid:
                segments[f"{prefix}:{sid}"] = str(seg.get("text") or "")
                segments[sid] = str(seg.get("text") or "")
    bad = []
    fields = (response.get("structured_diagnosis") or {}).get("fields") or {}
    for key, field in fields.items():
        for ev in field.get("evidence") or []:
            sid = str(ev.get("segment_id") or "")
            quote = _normalise(str(ev.get("quote") or ""))
            source = _normalise(segments.get(sid, ""))
            if not source or not quote or quote not in source:
                bad.append({"field": key, "segment_id": sid, "quote_present_in_upstream": False})
    return bad


def _upstream_diff(upstream: dict | None) -> list[dict]:
    if not upstream:
        return []
    diffs = []
    for key in ("diagnosis", "macro", "micro"):
        up = _upstream_segments(upstream, key)
        diffs.append({"source": key, "segments": len(up)})
    return diffs


def run_summary_quality_gates(
    response: dict,
    source: dict,
    *,
    upstream: dict | None = None,
    expected_facts: dict | None = None,
) -> dict[str, Any]:
    """Run hard/warning/not-evaluable gates without modifying either input."""
    snapshot = json.dumps(response, ensure_ascii=False, sort_keys=True)
    results: list[dict] = []
    hard: list[dict] = []
    warnings: list[dict] = []
    not_eval: list[dict] = []

    # H1 schema
    ok = response.get("schema_version") == "generated_report/v2"
    r = gate("H1", "hard", "PASS" if ok else "BLOCKED", "Summary schema is generated_report/v2" if ok else "Summary schema mismatch")
    results.append(r); hard.extend([r] if not ok else [])

    # H2 15 fields
    ok = _fields_complete(response)
    r = gate("H2", "hard", "PASS" if ok else "BLOCKED", "Structured Diagnosis has 15 canonical fields" if ok else "Structured Diagnosis field count is not 15")
    results.append(r); hard.extend([r] if not ok else [])

    # H3 source IDs
    bad = _source_ids_valid(response, source)
    r = gate("H3", "hard", "PASS" if not bad else "BLOCKED", "All narrative source IDs resolve" if not bad else "Narrative cites unknown source IDs", evidence=bad)
    results.append(r); hard.extend([r] if bad else [])

    # H4 status escalation
    bad = _status_upgrades(response, source)
    r = gate("H4", "hard", "PASS" if not bad else "BLOCKED", "No ABSENT/FLAGGED field is upgraded to populated" if not bad else "Structured status escalation detected", evidence=bad)
    results.append(r); hard.extend([r] if bad else [])

    # H5 flagged uncertainty
    bad = _flagged_without_uncertainty(response, source)
    r = gate("H5", "hard", "PASS" if not bad else "BLOCKED", "No unflagged FLAGGED-source reference" if not bad else "FLAGGED source cited without uncertainty", evidence=bad)
    results.append(r); hard.extend([r] if bad else [])

    # H6 deprecated model field_keys
    bad = _deprecated_field_keys(response)
    r = gate("H6", "hard", "PASS" if not bad else "BLOCKED", "No deprecated model field_keys" if not bad else "Deprecated field_keys present", evidence=bad)
    results.append(r); hard.extend([r] if bad else [])

    # H7 required components
    bad = _required_missing(response, source)
    r = gate("H7", "hard", "PASS" if not bad else "BLOCKED", "Required narrative components present" if not bad else "Required narrative component missing", evidence=bad)
    results.append(r); hard.extend([r] if bad else [])

    # H8 evidence quote consistency with current input
    bad = _quote_mismatches(response, source)
    r = gate("H8", "hard", "PASS" if not bad else "BLOCKED", "Structured evidence quotes match current input" if not bad else "Structured evidence quote mismatch", evidence=bad)
    results.append(r); hard.extend([r] if bad else [])
    if not response.get("structured_diagnosis"):
        r = gate("H8B", "hard", "NOT_EVALUABLE", "Evidence quote consistency unavailable without structured diagnosis")
        results.append(r); not_eval.append(r)

    # H8U upstream quote consistency (hard only when a verifiable upstream is supplied)
    if upstream:
        bad = _upstream_quote_mismatches(response, upstream)
        r = gate(
            "H8U",
            "hard",
            "PASS" if not bad else "BLOCKED",
            "Structured evidence quotes match upstream artifact" if not bad else "Structured evidence quote mismatch against upstream artifact",
            evidence=bad,
        )
        results.append(r); hard.extend([r] if bad else [])
    else:
        r = gate(
            "H8U",
            "hard",
            "NOT_EVALUABLE",
            "No upstream raw/Pass A artifact supplied; upstream evidence consistency not evaluated",
        )
        results.append(r); not_eval.append(r)

    # W1 key facts: only when a case-specific expected-facts profile is
    # supplied.  A generic gate must not invent 36800 facts for other cases.
    if not expected_facts:
        r = gate(
            "W1",
            "warning",
            "NOT_EVALUABLE",
            "No case-specific expected facts supplied; key-fact retention not evaluated",
            reason="Provide expected_facts for the current case; do not reuse another case's facts.",
        )
        results.append(r); not_eval.append(r)
    else:
        missing = _facts_missing(response, expected_facts)
        r = gate(
            "W1",
            "warning",
            "PASS" if not missing else "WARNING",
            "Configured key facts present" if not missing else "Configured key facts are missing from required sections",
            evidence=missing,
            reason=None if not missing else "Key-fact omission is a quality warning, not a medical conclusion.",
        )
        results.append(r); warnings.extend([r] if missing else [])

    # W2 measurement object / candidate risk
    macro = (_section_map(response).get("Macroscopic Findings") or {}).get("body", "")
    candidates = _source_candidates(source)
    risky = []
    if candidates.get("6.0") and "6.0" in macro:
        risky.append("6.0 candidate appears in Macro; final corrected value is not established")
    if candidates.get("6.9") and "6.9" not in macro:
        risky.append("6.9 candidate is present in source but absent from Macro")
    if candidates.get("5.7") and "5.7" not in macro:
        risky.append("5.7 candidate is present in source but absent from Macro")
    r = gate(
        "W2",
        "warning",
        "PASS" if not risky else "WARNING",
        "No measurement-candidate warning" if not risky else "Measurement candidate/object warning; human review required",
        evidence=risky,
        reason="Gate must not choose 6.0/5.7/6.9 or relabel specimen/tumour/margins.",
    )
    results.append(r); warnings.extend([r] if risky else [])

    # W3 ASR terminology
    terms = _asr_terms(response)
    r = gate(
        "W3",
        "warning",
        "PASS" if not terms else "WARNING",
        "No known ASR marker" if not terms else "Known ASR-like terms present",
        evidence=terms,
        reason="Lexical warning only; no automatic terminology correction.",
    )
    results.append(r); warnings.extend([r] if terms else [])

    # W4 integrated node coverage
    node = _integration_node_warning(response)
    r = gate(
        "W4",
        "warning",
        "PASS" if node is None else "WARNING",
        "No source-supported node count omitted from Integrated" if node is None else "Micro node count is not explicitly covered in Integrated",
        evidence=node,
        reason="Source fact coverage warning; do not upgrade lymph_node_status.",
    )
    results.append(r); warnings.extend([r] if node else [])

    # W5 upstream text differences
    if upstream:
        diffs = _upstream_diff(upstream)
        r = gate(
            "W5",
            "warning",
            "WARNING" if diffs else "PASS",
            "Upstream artifacts supplied; compare text/provenance manually" if diffs else "No upstream artifact supplied",
            evidence=diffs,
            reason="Upstream text differences are warnings; only explicit evidence-quote mismatch is hard.",
        )
        results.append(r); warnings.extend([r] if diffs else [])
    else:
        r = gate("W5", "warning", "NOT_EVALUABLE", "No upstream raw/Pass A artifact supplied", reason="Cannot compare frozen input to upstream text.")
        results.append(r); not_eval.append(r)

    # N1-N6 not evaluable
    for gid, msg in (
        ("N1", "Which of 6.0 / 5.7 / 6.9 is the final audio value."),
        ("N2", "True self-correction relation among 6.0 / 5.7 / 6.9."),
        ("N3", "Standard medical form of suspected ASR terms."),
        ("N4", "Semantic/medical support of Evidence and narrative."),
        ("N5", "Medical accuracy and clinical usability."),
    ):
        r = gate(gid, "not_evaluable", "NOT_EVALUABLE", msg, reason="No independent audio review/Gold.")
        results.append(r); not_eval.append(r)

    # overall priority
    if hard:
        overall = "BLOCKED"
    elif warnings:
        overall = "WARNING"
    elif not_eval:
        overall = "NOT_EVALUABLE"
    else:
        overall = "PASS"

    if json.dumps(response, ensure_ascii=False, sort_keys=True) != snapshot:
        raise AssertionError("quality gates must not mutate the response")

    return {
        "schema_version": "task17c_summary_quality_gate/v1",
        "gate_version": GATE_VERSION,
        "overall_status": overall,
        "gate_results": results,
        "hard_failures": hard,
        "warnings": warnings,
        "not_evaluable": not_eval,
        "checked_items": {
            "total": len(results),
            "pass": sum(1 for x in results if x["status"] == "PASS"),
            "warning": len(warnings),
            "blocked": len(hard),
            "not_evaluable": len(not_eval),
        },
        "input_artifact_refs": {
            "current_source": "provided source payload",
            "upstream": "provided" if upstream else None,
        },
        "limitations": [
            "Gate detects/report only; it never edits the report.",
            "PASS is not medical accuracy.",
            "6.0/5.7/6.9 and ASR terminology are not auto-adjudicated.",
            "WARNING is not a medical error rate.",
            "FLAGGED real behavior is not validated when input has no FLAGGED.",
        ],
        "response_snapshot_unchanged": True,
    }


def evaluate_paths(
    response_path: Path,
    source_path: Path,
    upstream_path: Path | None = None,
    expected_facts: dict | None = None,
) -> dict:
    response = json.loads(response_path.read_text(encoding="utf-8"))
    source = json.loads(source_path.read_text(encoding="utf-8"))
    upstream = json.loads(upstream_path.read_text(encoding="utf-8")) if upstream_path and upstream_path.exists() else None
    return run_summary_quality_gates(
        response, source, upstream=upstream, expected_facts=expected_facts
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("response", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--upstream", type=Path)
    parser.add_argument("--expected", type=Path, help="case-specific expected-facts JSON")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    expected = json.loads(args.expected.read_text(encoding="utf-8")) if args.expected else None
    result = evaluate_paths(args.response, args.source, args.upstream, expected_facts=expected)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
