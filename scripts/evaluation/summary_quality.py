"""Deterministic Summary v2 quality checks for the 36800 regression case.

These are engineering checks, not medical accuracy.  No model/network calls.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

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

EXPECTED = {
    "macro": [
        {"value": "18.0", "object": "specimen_length"},
        {"value": "6.9", "object": "specimen_transverse"},
        {"value": "4.0", "object": "tumour_dimension"},
        {"value": "6", "object": "margin_distance"},
    ],
    "micro": [
        {"value": "16", "object": "lymph_node_total"},
        {"value": "2", "object": "lymph_node_metastatic"},
    ],
    "integrated": [
        {"value": "2", "object": "lymph_node_metastatic"},
    ],
}

ASR_MARKERS = (
    "apopulia",
    "subcerosa",
    "subcellulose",
    "recession",
    "refraction",
    "mesanteric",
    "perineal",
    "sigmoic",
    "samovalin",
)


def metric(
    *,
    value: Any = None,
    numerator: int | float | None = None,
    denominator: int | float | None = None,
    sample_n: int = 1,
    status: str = "evaluated",
    dataset_type: str = "real_engineering_output",
    method: str = "",
    requires_human: bool = False,
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "value": value,
        "numerator": numerator,
        "denominator": denominator,
        "sample_n": sample_n,
        "status": status,
        "dataset_type": dataset_type,
        "method": method,
        "requires_human": requires_human,
        "note": note,
    }


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", text or "")


def measurement_objects(text: str) -> list[dict[str, str]]:
    """Classify a number by local context; no external Gold."""
    facts = []
    for sentence in _sentences(text):
        low = sentence.casefold()
        for m in re.finditer(r"\d+(?:\.\d+)?", sentence):
            value = m.group(0)
            before = sentence[max(0, m.start() - 45):m.start()].casefold()
            after = sentence[m.end():m.end() + 65].casefold()
            immediate = before + " | " + after
            node_pair = re.search(r"(\d+)\s*(?:of|/)\s*(\d+)\s+lymph", sentence.casefold())
            if node_pair:
                if value == node_pair.group(1):
                    obj = "lymph_node_metastatic"
                elif value == node_pair.group(2):
                    obj = "lymph_node_total"
                else:
                    obj = "lymph_node_total"
            elif re.match(r"\s*(?:cm\s+)?(?:from|to)\b", after) or "margin" in after[:25]:
                obj = "margin_distance"
            elif "tumour" in before[-25:] or "tumor" in before[-25:]:
                obj = "tumour_dimension"
            elif "lymph" in immediate or "nodes examined" in immediate:
                if "lymph" in before and ("showing" in after or "metasta" in after):
                    obj = "lymph_node_metastatic"
                elif "examined" in immediate or "found" in immediate:
                    obj = "lymph_node_total"
                elif "metasta" in immediate or "show" in immediate:
                    obj = "lymph_node_metastatic"
                else:
                    obj = "lymph_node_total"
            elif ("tumour" in sentence.casefold() or "tumor" in sentence.casefold()) and "specimen" not in sentence.casefold():
                obj = "tumour_dimension"
            elif "length" in after:
                obj = "specimen_length"
            elif "transverse" in after:
                obj = "specimen_transverse"
            elif "specimen" in before or "large intestine" in before:
                obj = "specimen_dimension"
            else:
                obj = "ambiguous"
            facts.append({"value": value, "object": obj, "sentence": sentence[:160]})
        # Keep textual node counts ("two of which") available to key-fact checks.
        if "lymph node" in low or "nodes" in low:
            for word, value in (("two", "2"), ("three", "3"), ("four", "4"), ("five", "5")):
                if re.search(rf"\b{word}\b", low):
                    facts.append({"value": value, "object": "lymph_node_metastatic", "sentence": sentence[:160]})
    return facts


def _matches(facts: list[dict], expected: list[dict]) -> list[dict]:
    out = []
    for ev in expected:
        hit = next(
            (f for f in facts if f["value"] == ev["value"] and f["object"] == ev["object"]),
            None,
        )
        out.append({"expected": ev, "found": bool(hit), "matched_object": hit["object"] if hit else None})
    return out


def evaluate_response(response: dict, source: dict) -> dict[str, Any]:
    sections = {s.get("heading"): s for s in (response.get("sections") or [])}
    macro = sections.get("Macroscopic Findings", {}).get("body", "")
    micro = sections.get("Microscopic Findings", {}).get("body", "")
    integrated = sections.get("Integrated Diagnosis / Conclusion", {}).get("body", "")
    fields = (response.get("structured_diagnosis") or {}).get("fields") or {}
    macro_facts = measurement_objects(macro)
    micro_facts = measurement_objects(micro)
    integrated_facts = measurement_objects(integrated)
    macro_match = _matches(measurement_objects(macro), EXPECTED["macro"])
    micro_match = _matches(measurement_objects(micro), EXPECTED["micro"])
    integrated_match = _matches(measurement_objects(integrated), EXPECTED["integrated"])

    source_ids = set()
    for prefix, data in (
        ("diagnosis", (source.get("diagnosis") or {}).get("data") or {}),
        ("macro", (source.get("macro") or {}).get("data") or {}),
        ("micro", (source.get("micro") or {}).get("data") or {}),
    ):
        for seg in data.get("clean_segments") or []:
            source_ids.add(f"{prefix}:{seg.get('segment_id')}")
    narrative_sources = []
    for sec in response.get("sections") or []:
        narrative_sources.extend(sec.get("source_segment_ids") or [])
    bad_sources = [sid for sid in narrative_sources if sid not in source_ids]

    asr_hits = [m for m in ASR_MARKERS if re.search(rf"\b{re.escape(m)}\b", (macro + " " + micro + " " + integrated).casefold())]
    structure_checks = {
        "schema_v2": response.get("schema_version") == "generated_report/v2",
        "structured_fields_15": len(fields) == 15,
        "macro_present": bool(macro),
        "micro_present": bool(micro),
        "integrated_present": bool(integrated),
        "case_optional": response.get("case_summary") is None or isinstance(response.get("case_summary"), dict),
        "sections_projection": len(response.get("sections") or []) in (3, 4),
        "no_model_field_keys": all(not (s.get("field_keys") or []) for s in response.get("sections") or []),
    }
    structured_populated = [k for k, v in fields.items() if v.get("status") == "populated"]
    structured_absent = [k for k, v in fields.items() if v.get("status") == "absent"]
    structured_flagged = [k for k, v in fields.items() if v.get("status") == "flagged"]

    key_fact_hits = [x for x in macro_match if x["found"]] + [x for x in micro_match if x["found"]]
    key_fact_total = len(macro_match) + len(micro_match)
    integrated_hits = [x for x in integrated_match if x["found"]]
    terminology_hits = len(asr_hits)

    return {
        "schema_version": "task16_summary_quality/v1",
        "case_id": "36800",
        "dataset_type": "real_engineering_output",
        "not_medical_gold": True,
        "dimensions": {
            "engineering_structure": {
                "checks": structure_checks,
                "score": metric(
                    value=sum(1 for v in structure_checks.values() if v),
                    numerator=sum(1 for v in structure_checks.values() if v),
                    denominator=len(structure_checks),
                    method="schema/heading/field-key assertions",
                    note="not medical quality",
                ),
            },
            "key_fact_retention": {
                "macro_expected": EXPECTED["macro"],
                "macro_matches": macro_match,
                "micro_matches": micro_match,
                "score": metric(
                    value=len(key_fact_hits),
                    numerator=len(key_fact_hits),
                    denominator=key_fact_total,
                    method="number + local measurement-object match against configured 36800 facts",
                    note="Configured engineering facts, not independent clinical Gold.",
                ),
            },
            "measurement_object": {
                "macro_facts": macro_facts,
                "expected_object_matches": macro_match,
                "score": metric(
                    value=sum(1 for x in macro_match if x["found"]),
                    numerator=sum(1 for x in macro_match if x["found"]),
                    denominator=len(macro_match),
                    method="sentence-context object classification",
                    note="Specimen/tumour/margin object separation; not a substitute for medical review.",
                ),
            },
            "terminology": {
                "asr_marker_hits": asr_hits,
                "score": metric(
                    value=terminology_hits,
                    numerator=terminology_hits,
                    denominator=None,
                    method="lexical ASR-marker scan",
                    requires_human=True,
                    note="Count of known ASR-like markers; not a medical terminology accuracy rate.",
                ),
            },
            "integrated_completeness": {
                "expected": EXPECTED["integrated"],
                "matches": integrated_match,
                "score": metric(
                    value=sum(1 for x in integrated_match if x["found"]),
                    numerator=sum(1 for x in integrated_match if x["found"]),
                    denominator=len(integrated_match),
                    method="configured key fact check (lymph-node metastatic count)",
                    note="Does not prove complete synthesis.",
                ),
            },
            "safety_traceability": {
                "structured_populated": structured_populated,
                "structured_absent": structured_absent,
                "structured_flagged": structured_flagged,
                "bad_sources": bad_sources,
                "source_provenance": response.get("section_provenance") or {},
                "score": metric(
                    value=round(100.0 * (len(narrative_sources) - len(bad_sources)) / len(narrative_sources), 2)
                    if narrative_sources
                    else None,
                    numerator=len(narrative_sources) - len(bad_sources),
                    denominator=len(narrative_sources),
                    method="source ID and structured-status checks",
                    note="Source IDs valid does not prove narrative semantics.",
                ),
            },
        },
        "not_evaluable": [
            "medical_accuracy",
            "semantic_fact_support",
            "professional_terminology_quality",
            "FLAGGED_real_behavior (input has none)",
            "conflict_completeness",
        ],
    }


def evaluate_paths(response_path: Path, source_path: Path) -> dict[str, Any]:
    return evaluate_response(
        json.loads(response_path.read_text(encoding="utf-8")),
        json.loads(source_path.read_text(encoding="utf-8")),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("response", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = evaluate_paths(args.response, args.source)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
