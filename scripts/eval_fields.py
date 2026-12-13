# -*- coding: utf-8 -*-
"""Per-field precision/recall/F1 against a 15-field reference.

Primary matching is normalized clinical value matching (including numeric
equivalence); exact matching is reported separately.  This script never
changes model output or reference values.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any

FIELDS = [
    "tumour_site", "operative_procedure", "tumour_dimension", "tumour_perforation",
    "relation_to_anterior_peritoneal_reflection", "plane_of_mesorectal_excision",
    "histological_tumour_type", "histological_tumour_grade", "extent_of_invasion",
    "lymphatic_and_venous_invasion", "perineural_invasion", "lymph_node_status",
    "tumour_deposits", "proximal_and_distal_margins", "circumferential_margin",
]
NEGATIVE = ("absent", "negative", "no metastasis", "no tumour", "no tumor", "no perforation", "no ", "none", "not applicable")
POSITIVE = ("present", "positive", "metastasis")
POLARITY_FIELDS = {
    "tumour_perforation", "lymphatic_and_venous_invasion", "perineural_invasion",
    "lymph_node_status", "tumour_deposits", "proximal_and_distal_margins",
    "circumferential_margin",
}
BINARY_SEMANTIC_FIELDS = POLARITY_FIELDS - {"proximal_and_distal_margins"}


def raw_norm(value: Any) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def canon(value: Any) -> str:
    text = raw_norm(value).casefold()
    text = text.replace("centimetres", "cm").replace("centimeters", "cm")
    text = text.replace("centimetre", "cm").replace("centimeter", "cm")
    text = text.replace("millimetres", "mm").replace("millimeters", "mm")
    text = text.replace("millimetre", "mm").replace("millimeter", "mm")
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", "", text)
    text = re.sub(r"[^a-z0-9./:;\-]+", " ", text)
    return " ".join(text.split())


def semantic_canon(field: str, value: Any) -> str:
    low = canon(value)
    if field in BINARY_SEMANTIC_FIELDS:
        if any(token in low for token in NEGATIVE):
            return "__negative__"
        if any(token in low for token in POSITIVE):
            return "__positive__"
    return low


def negative(value: Any) -> bool:
    low = canon(value)
    return any(token in low for token in NEGATIVE)


def polarity(value: Any) -> str:
    low = canon(value)
    if "not applicable" in low:
        return "not_applicable"
    if negative(value):
        return "negative"
    if any(token in low for token in POSITIVE):
        return "positive"
    return ""


def status_from_value(value: Any) -> str:
    text = raw_norm(value)
    if not text or canon(text) in {"not mentioned", "not mentioned."}:
        return "not_mentioned"
    return "absent" if negative(text) else "present"


def number(value: Any) -> tuple[float, str] | None:
    text = canon(value).replace("o out of", "0 out of")
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*(cm|mm)", text)
    if m:
        number_value = float(m.group(1))
        unit = m.group(2)
        return (number_value / 10.0 if unit == "mm" else number_value, "cm")
    m = re.search(r"(\d+)\s*(?:out\s+of|/)\s*(\d+)", text)
    if m:
        return (float(m.group(1)), "count")
    return None


def numeric_match(ref: dict[str, Any], pred_value: Any) -> bool:
    ref_num = number(ref.get("reference_value")) or number(ref.get("numeric_value"))
    pred_num = number(pred_value)
    if ref_num is None or pred_num is None:
        return False
    ref_value, ref_unit = ref_num
    pred_value, pred_unit = pred_num
    if ref_unit == "cm" and pred_unit == "cm":
        return abs(ref_value - pred_value) <= 0.1 + 1e-9
    return ref_value == pred_value and ref_unit == pred_unit


def value_match(ref: dict[str, Any], pred_value: str, allow_containment: bool = True) -> bool:
    if numeric_match(ref, pred_value):
        return True
    ref_key = ref["field_key"]
    ref_text = semantic_canon(ref_key, ref.get("reference_value"))
    pred_text = semantic_canon(ref_key, pred_value)
    if ref_text == pred_text:
        return True
    if ref_key == "extent_of_invasion":
        ref_text = re.sub(r"^invasion\s+", "", ref_text)
        pred_text = re.sub(r"^invasion\s+", "", pred_text)
        if ref_text == pred_text:
            return True
    # Clinical containment is used only when polarity does not conflict.
    if allow_containment and ref_key in {"tumour_site", "histological_tumour_type", "relation_to_anterior_peritoneal_reflection", "plane_of_mesorectal_excision", "extent_of_invasion"}:
        if ref_text and pred_text and (ref_text in pred_text or pred_text in ref_text):
            rp, pp = polarity(ref.get("reference_value")), polarity(pred_value)
            if not (rp and pp and rp != pp):
                return True
    return False


def classify(ref: dict[str, Any], pred_value: str, allow_containment: bool = True) -> str:
    ref_has = ref["status"] in {"present", "absent"} and bool(raw_norm(ref.get("reference_value")))
    pred_has = bool(raw_norm(pred_value)) and status_from_value(pred_value) != "not_mentioned"
    if ref_has and not pred_has:
        return "missing"
    if not ref_has and pred_has:
        return "extra"
    if not ref_has and not pred_has:
        return "true_negative"
    if raw_norm(ref.get("reference_value")).casefold() == raw_norm(pred_value).casefold():
        return "exact"
    if value_match(ref, pred_value, allow_containment=allow_containment):
        return "normalized"
    ref_tokens = set(canon(ref.get("reference_value")).split())
    pred_tokens = set(canon(pred_value).split())
    if ref_tokens and pred_tokens:
        overlap = len(ref_tokens & pred_tokens) / len(ref_tokens | pred_tokens)
        if overlap >= 0.5 or canon(ref.get("reference_value")) in canon(pred_value) or canon(pred_value) in canon(ref.get("reference_value")):
            return "partial"
    return "wrong"


def read_reference(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_prediction(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if "extraction" in data:
        return data["extraction"].get("fields") or {}
    return ((data.get("diagnosis") or {}).get("data") or {}).get("fields") or {}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--model-label", default="current")
    parser.add_argument("--match-mode", choices=("strict", "containment"), default="containment")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    refs = read_reference(args.reference)
    by_case: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in refs:
        by_case[str(row["case_id"])][str(row["field_key"])] = row

    field_stats = {field: defaultdict(int) for field in FIELDS}
    rows = []
    failures = []
    for case_id in sorted(by_case):
        pred = read_prediction(args.predictions / f"{case_id}.json")
        for field in FIELDS:
            ref = by_case[case_id].get(field)
            if ref is None:
                failures.append({"case": case_id, "field": field, "reason": "reference_missing"})
                continue
            pred_field = pred.get(field) or {}
            pred_value = raw_norm(pred_field.get("value"))
            category = classify(ref, pred_value, allow_containment=args.match_mode == "containment")
            ref_has = ref["status"] in {"present", "absent"} and bool(raw_norm(ref.get("reference_value")))
            pred_has = bool(pred_value) and status_from_value(pred_value) != "not_mentioned"
            match = category in {"exact", "normalized"}
            tp = int(ref_has and match)
            fp = int(pred_has and not match)
            fn = int(ref_has and not match)
            ref_polarity = str(ref.get("polarity") or "").strip().lower()
            pred_polarity = polarity(pred_value)
            ref_unit = str(ref.get("unit") or "").strip().lower()
            pred_num = number(pred_value)
            pred_unit = pred_num[1] if pred_num else ""
            polarity_ok = bool(ref_polarity and pred_polarity and ref_polarity == pred_polarity)
            polarity_conflict = bool(ref_polarity and pred_polarity and ref_polarity != pred_polarity)
            unit_ok = bool(ref_unit and pred_unit and ref_unit == pred_unit)
            ref_status = str(ref.get("status") or "")
            pred_status = status_from_value(pred_value)
            stats = field_stats[field]
            stats["ref_has"] += int(ref_has)
            stats["pred_has"] += int(pred_has)
            stats["tp"] += tp
            stats["fp"] += fp
            stats["fn"] += fn
            stats[category] += 1
            stats["status_match"] += int(ref_status == pred_status)
            stats["status_total"] += 1
            stats["polarity_ok"] += int(polarity_ok)
            stats["polarity_conflict"] += int(polarity_conflict)
            stats["polarity_total"] += int(bool(ref_polarity and pred_polarity))
            stats["unit_ok"] += int(unit_ok)
            stats["unit_total"] += int(bool(ref_unit and pred_unit))
            stats["numeric_ok"] += int(numeric_match(ref, pred_value))
            stats["numeric_total"] += int(number(ref.get("reference_value")) is not None)
            rows.append(
                {
                    "case_id": case_id,
                    "field_key": field,
                    "reference_status": ref_status,
                    "reference_value": ref.get("reference_value", ""),
                    "prediction_value": pred_value,
                    "category": category,
                    "tp": tp,
                    "fp": fp,
                    "fn": fn,
                    "status_match": int(ref_status == pred_status),
                    "numeric_match": int(numeric_match(ref, pred_value)),
                    "unit_match": int(unit_ok),
                    "polarity_match": int(polarity_ok),
                    "polarity_conflict": int(polarity_conflict),
                }
            )

    per_field = []
    for field in FIELDS:
        s = field_stats[field]
        precision = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 0.0
        recall = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_field.append(
            {
                "field": field,
                "support": s["ref_has"],
                "tp": s["tp"],
                "fp": s["fp"],
                "fn": s["fn"],
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "exact": s["exact"],
                "normalized": s["normalized"],
                "partial": s["partial"],
                "wrong": s["wrong"],
                "missing": s["missing"],
                "extra": s["extra"],
                "status_accuracy": s["status_match"] / s["status_total"] if s["status_total"] else None,
                "polarity_accuracy": s["polarity_ok"] / s["polarity_total"] if s["polarity_total"] else None,
                "polarity_conflicts": s["polarity_conflict"],
                "unit_accuracy": s["unit_ok"] / s["unit_total"] if s["unit_total"] else None,
                "numeric_accuracy": s["numeric_ok"] / s["numeric_total"] if s["numeric_total"] else None,
            }
        )
    totals = {key: sum(x[key] for x in per_field) for key in ("tp", "fp", "fn")}
    precision = totals["tp"] / (totals["tp"] + totals["fp"]) if totals["tp"] + totals["fp"] else 0.0
    recall = totals["tp"] / (totals["tp"] + totals["fn"]) if totals["tp"] + totals["fn"] else 0.0
    micro_f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    macro_f1 = sum(x["f1"] for x in per_field) / len(FIELDS)
    summary = {
        "cases": len(by_case),
        "fields": len(FIELDS),
        "rows": len(rows),
        "micro_precision": precision,
        "micro_recall": recall,
        "micro_f1": micro_f1,
        "macro_f1": macro_f1,
        "exact": sum(x["exact"] for x in per_field),
        "normalized": sum(x["normalized"] for x in per_field),
        "partial": sum(x["partial"] for x in per_field),
        "wrong": sum(x["wrong"] for x in per_field),
        "missing": sum(x["missing"] for x in per_field),
        "extra": sum(x["extra"] for x in per_field),
        "status_accuracy": sum(x["status_accuracy"] * next(s["status_total"] for s in [field_stats[x["field"]]]) for x in per_field) / max(1, sum(field_stats[x["field"]]["status_total"] for x in per_field)),
        "polarity_accuracy": sum(field_stats[x["field"]]["polarity_ok"] for x in per_field) / max(1, sum(field_stats[x["field"]]["polarity_total"] for x in per_field)),
        "polarity_conflicts": sum(field_stats[x["field"]]["polarity_conflict"] for x in per_field),
        "unit_accuracy": sum(field_stats[x["field"]]["unit_ok"] for x in per_field) / max(1, sum(field_stats[x["field"]]["unit_total"] for x in per_field)),
        "numeric_accuracy": sum(field_stats[x["field"]]["numeric_ok"] for x in per_field) / max(1, sum(field_stats[x["field"]]["numeric_total"] for x in per_field)),
        "failures": failures,
        "model": args.model_label,
        "match_mode": args.match_mode,
        "reference": str(args.reference),
    }
    result = {"summary": summary, "per_field": per_field, "rows": rows}
    (args.out_dir / "field_metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with (args.out_dir / "field_predictions.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# 15-field evaluation",
        "",
        f"- model: `{args.model_label}`",
        f"- match mode: `{args.match_mode}`",
        f"- cases: {len(by_case)}",
        f"- fields: {len(FIELDS)}",
        f"- macro F1: **{macro_f1:.4f}**",
        f"- micro F1: **{micro_f1:.4f}**",
        f"- precision: {precision:.4f} / recall: {recall:.4f}",
        f"- status accuracy: {summary['status_accuracy']:.4f}",
        f"- numeric accuracy: {summary['numeric_accuracy']:.4f}",
        f"- unit accuracy: {summary['unit_accuracy']:.4f}",
        f"- polarity accuracy: {summary['polarity_accuracy']:.4f} / conflicts: {summary['polarity_conflicts']}",
        "",
        "| category | count |",
        "|---|---:|",
        f"| exact | {summary['exact']} |",
        f"| normalized | {summary['normalized']} |",
        f"| partial | {summary['partial']} |",
        f"| wrong | {summary['wrong']} |",
        f"| missing | {summary['missing']} |",
        f"| extra | {summary['extra']} |",
        "",
        "| field | support | P | R | F1 | exact | normalized | partial | wrong | missing | extra |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for x in per_field:
        lines.append(
            f"| {x['field']} | {x['support']} | {x['precision']:.3f} | {x['recall']:.3f} | {x['f1']:.3f} | {x['exact']} | {x['normalized']} | {x['partial']} | {x['wrong']} | {x['missing']} | {x['extra']} |"
        )
    (args.out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
