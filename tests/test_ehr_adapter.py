"""FHIR mapping / dry-run tests for the EHR adapter (no network)."""
from __future__ import annotations

import base64

import pytest

from core.ehr import EHRAdapter, EHRConfig, EHRNotConfigured, build_bundle
from core.ehr.mapping import AI_WATERMARK, FIELD_LABELS


def sample_payload() -> dict:
    fields = {}
    for key in FIELD_LABELS:
        fields[key] = {
            "value": None if key == "histological_tumour_grade" else f"value-{key}",
            "evidence": [],
            "status": "absent" if key == "histological_tumour_grade" else "populated",
            "validation_msg": None,
        }
    return {
        "diagnosis": {"status": "success", "data": {"fields": fields}},
        "macro": {"status": "success", "data": {"text": "Macro text"}},
        "micro": {"status": "success", "data": {"text": "Micro text"}},
    }


def test_bundle_is_preliminary_and_maps_all_fields() -> None:
    bundle = build_bundle("case-1", sample_payload(), patient_id="p1", accession="A1")
    assert bundle["type"] == "collection"
    resources = [entry["resource"] for entry in bundle["entry"]]
    report = next(r for r in resources if r["resourceType"] == "DiagnosticReport")
    observations = [r for r in resources if r["resourceType"] == "Observation"]
    assert report["status"] == "preliminary"
    assert report["extension"][0]["valueBoolean"] is True
    assert len(observations) == 15
    missing = next(o for o in observations if o["id"].endswith("histological_tumour_grade"))
    assert "dataAbsentReason" in missing
    assert "valueString" not in missing
    presented = report["presentedForm"][0]["data"]
    text = base64.b64decode(presented).decode("utf-8")
    assert AI_WATERMARK in text
    assert "[not mentioned]" in text
    assert "final" not in report["status"]


def test_transaction_has_requests() -> None:
    bundle = build_bundle("case-1", sample_payload(), patient_id="p1", transaction=True)
    assert bundle["type"] == "transaction"
    assert all("request" in entry for entry in bundle["entry"])


def test_preview_does_not_need_a_server() -> None:
    adapter = EHRAdapter(EHRConfig())
    result = adapter.preview(case_id="case-1", payload=sample_payload())
    assert result["mode"] == "preview"
    assert result["write"] is False
    assert result["bundle"]["resourceType"] == "Bundle"


def test_export_without_ehr_is_rejected_when_write_is_enabled() -> None:
    adapter = EHRAdapter(EHRConfig(write_enabled=True, dry_run=False))
    with pytest.raises(EHRNotConfigured):
        adapter.export_draft(case_id="case-1", payload=sample_payload(), patient_id="p1")


def test_export_defaults_to_dry_run_without_a_server() -> None:
    adapter = EHRAdapter(EHRConfig())
    result = adapter.export_draft(case_id="case-1", payload=sample_payload(), patient_id="p1")
    assert result["mode"] == "dry_run"
    assert result["write"] is False


def test_health_does_not_expose_secrets() -> None:
    adapter = EHRAdapter(
        EHRConfig(base_url="https://ehr.example/fhir", token="secret-token", auth_mode="bearer")
    )
    health = adapter.health()
    assert health["configured"] is True
    assert "secret-token" not in str(health)
