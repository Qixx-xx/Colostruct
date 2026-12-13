"""Offline tests for field-level matching."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("eval_fields", ROOT / "scripts" / "eval_fields.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def ref(**overrides):
    base = {
        "case_id": "c1",
        "field_key": "tumour_dimension",
        "status": "present",
        "reference_value": "4 cm",
        "numeric_value": "4",
        "unit": "cm",
        "polarity": "",
    }
    base.update(overrides)
    return base


def test_numeric_forms() -> None:
    assert MODULE.number("4cm") == (4.0, "cm")
    assert MODULE.number("O out of 12") == (0.0, "count")
    assert MODULE.number("0 out of 12") == (0.0, "count")


def test_numeric_value_match() -> None:
    assert MODULE.value_match(ref(), "4.0 cm")
    assert MODULE.value_match(ref(), "40 mm")
    assert not MODULE.value_match(ref(), "5 cm")


def test_negative_semantic_match() -> None:
    item = ref(field_key="tumour_perforation", reference_value="absent")
    assert MODULE.value_match(item, "no perforation")
    assert MODULE.polarity("no perforation") == "negative"


def test_missing_and_extra() -> None:
    item = ref(field_key="tumour_deposits", status="not_mentioned", reference_value="")
    assert MODULE.classify(item, "absent") == "extra"
    assert MODULE.classify(item, "") == "true_negative"
    item2 = ref()
    assert MODULE.classify(item2, "") == "missing"
