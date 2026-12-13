"""Offline tests for the field-level annotation template/validator."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "validate_field_reference",
    ROOT / "scripts" / "validate_field_reference.py",
)
VALIDATOR = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(VALIDATOR)


def row(field: str, **overrides):
    base = {
        "case_id": "case-1",
        "field_key": field,
        "status": "not_mentioned",
        "normalized_value": "",
        "numeric_value": "",
        "unit": "",
        "polarity": "",
        "evidence_segment_id": "",
        "evidence_quote": "",
        "notes": "",
        "annotator": "clinician-1",
        "adjudicated": "true",
        "reference_version": "fields-v1",
    }
    base.update(overrides)
    return base


def test_valid_complete_reference() -> None:
    rows = [row(field) for field in VALIDATOR.FIELDS]
    for item in rows:
        if item["field_key"] == "tumour_site":
            item.update(status="present", normalized_value="sigmoid colon")
        if item["field_key"] == "tumour_dimension":
            item.update(status="present", normalized_value="4 cm", numeric_value="4", unit="cm")
        if item["field_key"] == "lymph_node_status":
            item.update(
                status="present",
                normalized_value="0 out of 22",
                numeric_value="0",
                unit="count",
                polarity="negative",
            )
        if item["field_key"] in VALIDATOR.POLARITY_FIELDS and item["status"] == "present":
            item.update(polarity="negative")
    result = VALIDATOR.validate(rows, expected_cases=1)
    assert result["ok"], result["errors"]


def test_missing_field_fails() -> None:
    rows = [row(field) for field in VALIDATOR.FIELDS[:-1]]
    result = VALIDATOR.validate(rows, expected_cases=1)
    assert not result["ok"]
    assert any("missing fields" in error for error in result["errors"])


def test_present_requires_value() -> None:
    rows = [row(field) for field in VALIDATOR.FIELDS]
    for item in rows:
        if item["field_key"] == "tumour_site":
            item.update(status="present", normalized_value="")
    result = VALIDATOR.validate(rows, expected_cases=1)
    assert not result["ok"]
    assert any("present requires normalized_value" in error for error in result["errors"])


def test_numeric_requires_unit() -> None:
    rows = [row(field) for field in VALIDATOR.FIELDS]
    for item in rows:
        if item["field_key"] == "tumour_dimension":
            item.update(status="present", normalized_value="4 cm", numeric_value="4", unit="")
    result = VALIDATOR.validate(rows, expected_cases=1)
    assert not result["ok"]
    assert any("unit must be one of" in error for error in result["errors"])
