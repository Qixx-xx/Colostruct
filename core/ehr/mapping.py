"""FHIR R4 mapping for a ColoStruct pathology draft.

The mapping is deliberately conservative:

* DiagnosticReport.status is always ``preliminary``;
* all 15 fields are Observations with local code system (LOINC mapping must be
  confirmed with the hospital);
* ``[not mentioned]`` maps to dataAbsentReason, never to a negative value;
* evidence quotes are not exported by default;
* a mandatory AI watermark is attached as presentedForm Markdown.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from typing import Any

AI_WATERMARK = "AI-assisted draft — not for clinical use without review"
AI_EXTENSION_URL = "https://colostruct.local/fhir/StructureDefinition/ai-assisted-draft"
FIELD_CODE_SYSTEM = "https://colostruct.local/fhir/CodeSystem/pathology-fields"
DATA_ABSENT_SYSTEM = "http://terminology.hl7.org/CodeSystem/data-absent-reason"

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


def diagnosis_data(payload: dict[str, Any]) -> dict[str, Any]:
    """Accept either the API envelope or a diagnosis.data payload."""
    diagnosis = payload.get("diagnosis")
    if isinstance(diagnosis, dict):
        return diagnosis.get("data") or {}
    return payload


def _module_text(payload: dict[str, Any], module: str) -> str:
    item = payload.get(module) or {}
    if isinstance(item, dict):
        data = item.get("data") or {}
        return str(data.get("text") or "").strip()
    return ""


def build_report_text(payload: dict[str, Any]) -> str:
    data = diagnosis_data(payload)
    fields = data.get("fields") or {}
    lines = ["DIAGNOSIS:", ""]
    for key, label in FIELD_LABELS.items():
        item = fields.get(key) or {}
        value = item.get("value")
        lines.append(f"{label}: {value if value not in (None, '') else '[not mentioned]'}")
    macro = _module_text(payload, "macro")
    micro = _module_text(payload, "micro")
    lines += ["", "MACROSCOPIC EXAMINATION:", macro or "[not provided]"]
    lines += ["", "MICROSCOPIC EXAMINATION:", micro or "[not provided]"]
    lines += ["", AI_WATERMARK]
    return "\n".join(lines)


def _field_observation(
    case_id: str,
    key: str,
    item: dict[str, Any],
    patient_id: str | None,
) -> dict[str, Any]:
    value = item.get("value")
    absent = value in (None, "") or str(value).strip() == "[not mentioned]"
    observation: dict[str, Any] = {
        "resourceType": "Observation",
        "id": f"colostruct-{case_id}-{key}",
        "status": "preliminary",
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                        "code": "laboratory",
                        "display": "Laboratory",
                    }
                ]
            }
        ],
        "code": {
            "coding": [
                {
                    "system": FIELD_CODE_SYSTEM,
                    "code": key,
                    "display": FIELD_LABELS.get(key, key),
                }
            ],
            "text": FIELD_LABELS.get(key, key),
        },
        "subject": {"reference": f"Patient/{patient_id}"} if patient_id else None,
        "meta": {"tag": [{"system": "https://colostruct.local/fhir/CodeSystem/source", "code": "ai-draft"}]},
    }
    if absent:
        observation["dataAbsentReason"] = {
            "coding": [{"system": DATA_ABSENT_SYSTEM, "code": "unknown", "display": "Unknown"}]
        }
    else:
        observation["valueString"] = str(value)
    return {k: v for k, v in observation.items() if v is not None}


def build_bundle(
    case_id: str,
    payload: dict[str, Any],
    *,
    patient_id: str | None = None,
    accession: str | None = None,
    specimen_id: str | None = None,
    transaction: bool = False,
) -> dict[str, Any]:
    """Build a FHIR collection/transaction Bundle without writing anything."""
    if not case_id:
        raise ValueError("case_id is required")
    data = diagnosis_data(payload)
    fields = data.get("fields") or {}
    report_text = build_report_text(payload)
    report_id = f"colostruct-{case_id}"
    issued = datetime.now(timezone.utc).isoformat()
    observations = [
        _field_observation(case_id, key, fields.get(key) or {}, patient_id)
        for key in FIELD_LABELS
    ]
    report = {
        "resourceType": "DiagnosticReport",
        "id": report_id,
        "identifier": [{"system": "https://colostruct.local/fhir/identifier/case", "value": case_id}],
        "status": "preliminary",
        "category": [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/v2-0074",
                        "code": "SP",
                        "display": "Surgical pathology",
                    }
                ]
            }
        ],
        "code": {
            "coding": [
                {"system": "http://loinc.org", "code": "60568-3", "display": "Pathology report"}
            ],
            "text": "ColoStruct pathology draft",
        },
        "subject": {"reference": f"Patient/{patient_id}"} if patient_id else None,
        "issued": issued,
        "performer": [{"display": "ColoStruct AI-assisted draft"}],
        "result": [{"reference": f"Observation/{obs['id']}"} for obs in observations],
        "presentedForm": [
            {
                "contentType": "text/markdown",
                "title": "ColoStruct AI-assisted pathology draft",
                "data": base64.b64encode(report_text.encode("utf-8")).decode("ascii"),
            }
        ],
        "extension": [{"url": AI_EXTENSION_URL, "valueBoolean": True}],
    }
    if accession:
        report["identifier"].append(
            {"system": "https://colostruct.local/fhir/identifier/accession", "value": accession}
        )
    resources: list[dict[str, Any]] = [report, *observations]
    if specimen_id:
        resources.append(
            {
                "resourceType": "Specimen",
                "id": f"colostruct-{case_id}-specimen",
                "status": "available",
                "subject": {"reference": f"Patient/{patient_id}"} if patient_id else None,
                "identifier": [{"value": specimen_id}],
            }
        )
    entries = [{"resource": resource} for resource in resources]
    if transaction:
        for entry in entries:
            resource = entry["resource"]
            entry["request"] = {
                "method": "POST",
                "url": resource["resourceType"],
                "ifNoneExist": (
                    f"identifier={resource['identifier'][0]['value']}"
                    if resource.get("identifier") and resource["resourceType"] == "DiagnosticReport"
                    else None
                ),
            }
            if entry["request"]["ifNoneExist"] is None:
                entry["request"].pop("ifNoneExist")
    return {
        "resourceType": "Bundle",
        "type": "transaction" if transaction else "collection",
        "entry": entries,
    }
