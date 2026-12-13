# -*- coding: utf-8 -*-
"""Build a draft 12x15 field-level reference template.

The output contains clinical values and MUST stay in a local gitignored
directory (default: storage/field_eval).  Reference columns are intentionally
blank: the model value is only a drafting aid, never a reference label.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

FIELD_LABELS = {
    "tumour_site": "Tumour Site",
    "operative_procedure": "Operative Procedure",
    "tumour_dimension": "Tumour Dimension",
    "tumour_perforation": "Tumour Perforation",
    "relation_to_anterior_peritoneal_reflection": "Relation to Anterior Peritoneal Reflection",
    "plane_of_mesorectal_excision": "Plane of Mesorectal Excision",
    "histological_tumour_type": "Histological Tumour Type",
    "histological_tumour_grade": "Histological Tumour Grade",
    "extent_of_invasion": "Extent of Invasion",
    "lymphatic_and_venous_invasion": "Lymphatic and Venous Invasion",
    "perineural_invasion": "Perineural Invasion",
    "lymph_node_status": "Lymph Node Status",
    "tumour_deposits": "Tumour Deposits",
    "proximal_and_distal_margins": "Proximal and Distal Margins",
    "circumferential_margin": "Circumferential Margin",
}

COLUMNS = [
    "case_id",
    "field_key",
    "field_label",
    "status",
    "reference_value",
    "normalized_value",
    "numeric_value",
    "unit",
    "polarity",
    "evidence_segment_id",
    "evidence_quote",
    "notes",
    "annotator",
    "adjudicated",
    "reference_version",
    "model_value",
    "model_evidence_segment_id",
    "model_evidence_quote",
    "existing_report_corrections",
]


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _first_evidence(evidence: object) -> tuple[str, str]:
    if not isinstance(evidence, list) or not evidence:
        return "", ""
    item = evidence[0]
    if not isinstance(item, dict):
        return "", ""
    return _text(item.get("segment_id")), _text(item.get("quote"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold-dir", type=Path, required=True)
    parser.add_argument("--pred-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=Path("storage/field_eval"))
    parser.add_argument("--version", default="fields-v1")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    cases = []
    for path in sorted(args.gold_dir.glob("*.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        usable = [
            segment
            for segment in gold.get("segments", [])
            if segment.get("usable_for_metrics", True)
            and str((segment.get("review") or {}).get("final_text") or "").strip()
        ]
        if usable:
            cases.append(path.stem)
    if not cases:
        raise SystemExit(f"no usable gold cases in {args.gold_dir}")

    for case_id in cases:
        gold = json.loads((args.gold_dir / f"{case_id}.json").read_text(encoding="utf-8"))
        pred_path = args.pred_dir / f"{case_id}.json"
        pred = json.loads(pred_path.read_text(encoding="utf-8")) if pred_path.exists() else {}
        pred_fields = (pred.get("extraction") or {}).get("fields") or {}
        corrections = (gold.get("report_validation") or {}).get("corrections") or []
        for field_key, label in FIELD_LABELS.items():
            model = pred_fields.get(field_key) or {}
            seg_id, quote = _first_evidence(model.get("evidence"))
            rows.append(
                {
                    "case_id": case_id,
                    "field_key": field_key,
                    "field_label": label,
                    "status": "",
                    "reference_value": "",
                    "normalized_value": "",
                    "numeric_value": "",
                    "unit": "",
                    "polarity": "",
                    "evidence_segment_id": "",
                    "evidence_quote": "",
                    "notes": "",
                    "annotator": "",
                    "adjudicated": "",
                    "reference_version": args.version,
                    "model_value": _text(model.get("value")),
                    "model_evidence_segment_id": seg_id,
                    "model_evidence_quote": quote,
                    "existing_report_corrections": " | ".join(map(str, corrections)),
                }
            )

    csv_path = args.out_dir / f"field_reference_draft_{len(cases)}.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    jsonl_path = args.out_dir / f"field_reference_draft_{len(cases)}.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "cases": len(cases),
                "fields_per_case": len(FIELD_LABELS),
                "rows": len(rows),
                "csv": str(csv_path),
                "jsonl": str(jsonl_path),
                "note": "reference columns are blank; fill status/value manually",
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
