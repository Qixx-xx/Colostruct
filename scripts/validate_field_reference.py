# -*- coding: utf-8 -*-
"""Validate a 15-field reference table before field-level F1 evaluation.

Validation is structural only: it never decides whether a clinical value is
correct.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any

FIELDS = [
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
STATUSES = {"present", "absent", "not_mentioned", "not_evaluable"}
POLARITY_FIELDS = {
    "tumour_perforation",
    "lymphatic_and_venous_invasion",
    "perineural_invasion",
    "lymph_node_status",
    "tumour_deposits",
    "proximal_and_distal_margins",
    "circumferential_margin",
}
POLARITIES = {"positive", "negative", "present", "absent", "not_applicable"}
UNITS = {"cm", "mm", "count", "ratio", "other"}
NUMERIC_REQUIRED = {"tumour_dimension", "lymph_node_status"}
TRUE_VALUES = {"1", "true", "yes", "y"}
FALSE_VALUES = {"0", "false", "no", "n", ""}
SEGMENT_RE = re.compile(r"^seg-\d+$")


def _read(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    raise ValueError("reference must be .csv or .jsonl")


def validate(rows: list[dict[str, Any]], *, expected_cases: int | None = None) -> dict[str, Any]:
    errors: list[str] = []
    by_case: dict[str, dict[str, dict[str, Any]]] = {}
    versions: set[str] = set()
    for index, row in enumerate(rows, start=2 if rows and "case_id" in rows[0] else 1):
        case_id = str(row.get("case_id") or "").strip()
        field = str(row.get("field_key") or "").strip()
        if not case_id:
            errors.append(f"row {index}: missing case_id")
            continue
        if field not in FIELDS:
            errors.append(f"row {index} ({case_id}): unknown field_key {field!r}")
            continue
        if field in by_case.setdefault(case_id, {}):
            errors.append(f"row {index}: duplicate {case_id}/{field}")
            continue
        by_case[case_id][field] = row
        versions.add(str(row.get("reference_version") or "").strip())

        status = str(row.get("status") or "").strip()
        normalized = str(row.get("normalized_value") or "").strip()
        notes = str(row.get("notes") or "").strip()
        annotator = str(row.get("annotator") or "").strip()
        adjudicated = str(row.get("adjudicated") or "").strip().lower()
        if not status:
            errors.append(f"{case_id}/{field}: status is required")
            continue
        if status not in STATUSES:
            errors.append(f"{case_id}/{field}: status must be one of {sorted(STATUSES)}")
            continue
        if status == "present" and not normalized:
            errors.append(f"{case_id}/{field}: present requires normalized_value")
        if status in {"absent", "not_mentioned"} and normalized:
            errors.append(f"{case_id}/{field}: {status} must not have normalized_value")
        if status == "not_evaluable" and not notes:
            errors.append(f"{case_id}/{field}: not_evaluable requires notes")
        if not annotator:
            errors.append(f"{case_id}/{field}: annotator is required")
        if adjudicated not in TRUE_VALUES | FALSE_VALUES:
            errors.append(f"{case_id}/{field}: adjudicated must be true/false")
        if adjudicated not in TRUE_VALUES:
            errors.append(f"{case_id}/{field}: not adjudicated")

        if field in POLARITY_FIELDS and status in {"present", "absent"}:
            polarity = str(row.get("polarity") or "").strip().lower()
            if polarity not in POLARITIES:
                errors.append(f"{case_id}/{field}: polarity required for {status}")
        if field in NUMERIC_REQUIRED and status == "present":
            numeric = str(row.get("numeric_value") or "").strip()
            unit = str(row.get("unit") or "").strip().lower()
            if not numeric:
                errors.append(f"{case_id}/{field}: numeric_value required")
            elif not re.fullmatch(r"-?\d+(?:\.\d+)?", numeric):
                errors.append(f"{case_id}/{field}: numeric_value must be numeric")
            if unit not in UNITS:
                errors.append(f"{case_id}/{field}: unit must be one of {sorted(UNITS)}")

        seg = str(row.get("evidence_segment_id") or "").strip()
        quote = str(row.get("evidence_quote") or "").strip()
        if seg and not SEGMENT_RE.fullmatch(seg):
            errors.append(f"{case_id}/{field}: invalid evidence_segment_id")
        if bool(seg) != bool(quote):
            errors.append(f"{case_id}/{field}: evidence segment_id and quote must be provided together")

    for case_id, fields in by_case.items():
        missing = [field for field in FIELDS if field not in fields]
        extra = [field for field in fields if field not in FIELDS]
        if missing:
            errors.append(f"{case_id}: missing fields: {', '.join(missing)}")
        if extra:
            errors.append(f"{case_id}: unexpected fields: {', '.join(extra)}")
    if expected_cases is not None and len(by_case) != expected_cases:
        errors.append(f"expected {expected_cases} cases, got {len(by_case)}")
    if len(versions) > 1:
        errors.append(f"multiple reference_version values: {sorted(versions)}")
    if "" in versions:
        errors.append("reference_version is required")

    return {
        "ok": not errors,
        "cases": len(by_case),
        "rows": len(rows),
        "fields_per_case": len(FIELDS),
        "errors": errors[:200],
        "error_count": len(errors),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    parser.add_argument("--expected-cases", type=int)
    parser.add_argument("--summary-out", type=Path)
    args = parser.parse_args()
    result = validate(_read(args.reference), expected_cases=args.expected_cases)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.summary_out:
        args.summary_out.write_text(text, encoding="utf-8")
    print(text)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
