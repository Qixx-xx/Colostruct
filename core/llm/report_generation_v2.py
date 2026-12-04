"""Summary report v2: deterministic structured diagnosis + model narratives."""
from __future__ import annotations

from dataclasses import replace
import json
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..pathology_schema import ColoStructExtraction, FieldModel, PATHOLOGY_FIELD_KEYS, StatusEnum
from ..tracing import hash_payload, hash_text
from .client import LLMError, OllamaClient
from .report_generation import (
    ReportGenerationError,
    ReportGenerationTrace,
    ReportModelCallTrace,
    ReportSection,
    ReportSectionProvenance,
    _detect_audit_conflicts,
)
from .report_prompts_v2 import REPORT_V2_SYSTEM, report_v2_user

__all__ = [
    "GeneratedClinicalReportV2",
    "StructuredDiagnosis",
    "generate_clinical_report_v2",
    "generate_clinical_report_v2_trace",
]

_REQUIRED_NARRATIVE = ("macroscopic_findings", "microscopic_findings", "integrated_diagnosis")


class _V2Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NarrativeDraft(_V2Model):
    body: str = Field(min_length=1)
    source_segment_ids: list[str] = Field(min_length=1)
    uncertainty: str | None = None

    @field_validator("source_segment_ids")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


class StructuredDiagnosis(_V2Model):
    fields: dict[str, FieldModel]
    missing_information: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    provenance: Literal["deterministic_audited_extraction"] = "deterministic_audited_extraction"

    @field_validator("fields")
    @classmethod
    def _all_fields(cls, value: dict[str, FieldModel]) -> dict[str, FieldModel]:
        missing = sorted(set(PATHOLOGY_FIELD_KEYS) - set(value))
        extra = sorted(set(value) - set(PATHOLOGY_FIELD_KEYS))
        if missing or extra:
            raise ValueError(f"structured fields mismatch: missing={missing}, extra={extra}")
        return value


class GeneratedClinicalReportV2(_V2Model):
    schema_version: str = "generated_report/v2"
    title: str
    structured_diagnosis: StructuredDiagnosis
    macroscopic_findings: ReportSection | None = None
    microscopic_findings: ReportSection | None = None
    integrated_diagnosis: ReportSection | None = None
    case_summary: ReportSection | None = None
    sections: list[ReportSection] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class ModelReportV2(_V2Model):
    title: str
    macroscopic_findings: NarrativeDraft | None = None
    microscopic_findings: NarrativeDraft | None = None
    integrated_diagnosis: NarrativeDraft
    case_summary: NarrativeDraft | None = None
    conflicts: list[str] = Field(default_factory=list)


REPORT_V2_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string"},
        "macroscopic_findings": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "properties": {
                "body": {"type": "string"},
                "source_segment_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "uncertainty": {"type": ["string", "null"]},
            },
            "required": ["body", "source_segment_ids", "uncertainty"],
        },
        "microscopic_findings": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "properties": {
                "body": {"type": "string"},
                "source_segment_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "uncertainty": {"type": ["string", "null"]},
            },
            "required": ["body", "source_segment_ids", "uncertainty"],
        },
        "integrated_diagnosis": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "body": {"type": "string"},
                "source_segment_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "uncertainty": {"type": ["string", "null"]},
            },
            "required": ["body", "source_segment_ids", "uncertainty"],
        },
        "case_summary": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "properties": {
                "body": {"type": "string"},
                "source_segment_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "uncertainty": {"type": ["string", "null"]},
            },
            "required": ["body", "source_segment_ids", "uncertainty"],
        },
        "conflicts": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "integrated_diagnosis", "conflicts"],
}


def _source_ids(source: str, segments: list[dict[str, Any]]) -> list[str]:
    return [f"{source}:{str(s.get('segment_id', '')).strip()}" for s in segments if str(s.get('segment_id', '')).strip()]


def _structured_diagnosis(extraction: ColoStructExtraction, conflicts: list[str]) -> StructuredDiagnosis:
    fields = {key: FieldModel.model_validate(extraction.fields[key].model_dump()) for key in PATHOLOGY_FIELD_KEYS}
    missing = [key for key in PATHOLOGY_FIELD_KEYS if fields[key].status == StatusEnum.ABSENT]
    return StructuredDiagnosis(fields=fields, missing_information=missing, conflicts=conflicts)


def _section_from_draft(heading: str, draft: NarrativeDraft) -> ReportSection:
    return ReportSection(
        heading=heading,
        body=draft.body,
        source_segment_ids=draft.source_segment_ids,
        field_keys=[],
        uncertainty=draft.uncertainty,
    )


def _flagged_source_ids(extraction: ColoStructExtraction) -> set[str]:
    flagged: set[str] = set()
    for key in PATHOLOGY_FIELD_KEYS:
        field = extraction.fields[key]
        if field.status != StatusEnum.FLAGGED:
            continue
        for ev in field.evidence:
            sid = str(ev.segment_id or "").strip()
            if sid:
                flagged.add(sid)
                flagged.add(f"diagnosis:{sid}")
    return flagged


def _validate_narrative(
    section: ReportSection,
    *,
    allowed_ids: set[str],
    extraction: ColoStructExtraction,
) -> None:
    if not section.body.strip():
        raise ReportGenerationError(f"{section.heading} body must not be empty.")
    bad = [sid for sid in section.source_segment_ids if sid not in allowed_ids]
    if bad:
        raise ReportGenerationError(f"{section.heading} cites unknown source segments: {', '.join(bad)}")
    # Narrative sections no longer carry model-generated field_keys.  The
    # deterministic Structured Diagnosis remains the only source of field
    # status; source-only observations are validated by their source IDs.
    # FLAGGED is a structured-diagnosis status, not a source-only fact.  If a
    # narrative directly reuses a flagged field's evidence segment, require it
    # to carry explicit uncertainty.
    flagged_sources = _flagged_source_ids(extraction)
    if set(section.source_segment_ids) & flagged_sources and not (section.uncertainty or "").strip():
        raise ReportGenerationError(
            f"{section.heading} cites source evidence of a FLAGGED field without uncertainty."
        )


def _fallback_source_section(
    heading: str,
    segments: list[dict[str, Any]],
    *,
    source: str,
) -> ReportSection | None:
    body = " ".join(str(s.get("text", "")).strip() for s in segments if str(s.get("text", "")).strip()).strip()
    ids = _source_ids(source, segments)
    if not body or not ids:
        return None
    return ReportSection(
        heading=heading,
        body=body,
        source_segment_ids=ids,
        field_keys=[],
        uncertainty="Verbatim source-derived fallback; not a model summary.",
    )


def generate_clinical_report_v2_trace(
    clean_segments: list[dict[str, Any]],
    extraction: ColoStructExtraction | dict[str, Any],
    *,
    macro_segments: list[dict[str, Any]] | None = None,
    micro_segments: list[dict[str, Any]] | None = None,
    client: OllamaClient | None = None,
) -> ReportGenerationTrace:
    if not clean_segments:
        raise ValueError("clean_segments must not be empty")
    ids = [str(s.get("segment_id", "")).strip() for s in clean_segments]
    if any(not sid for sid in ids) or len(set(ids)) != len(ids):
        raise ValueError("Every diagnosis segment must have a unique non-empty segment_id")
    if any(not isinstance(s.get("text"), str) for s in clean_segments):
        raise ValueError("Every diagnosis segment must contain text")
    macro_segments = macro_segments or []
    micro_segments = micro_segments or []
    for source, segments in (("macro", macro_segments), ("micro", micro_segments)):
        source_ids = [str(s.get("segment_id", "")).strip() for s in segments]
        if any(not sid for sid in source_ids) or len(set(source_ids)) != len(source_ids):
            raise ValueError(f"Every {source} segment must have a unique non-empty segment_id")
        if any(not isinstance(s.get("text"), str) for s in segments):
            raise ValueError(f"Every {source} segment must contain text")
    if isinstance(extraction, dict):
        extraction = ColoStructExtraction.model_validate(extraction)
    if not isinstance(extraction, ColoStructExtraction):
        raise TypeError("extraction must be ColoStructExtraction or field mapping")
    if not any(field.value for field in extraction.fields.values()):
        raise ReportGenerationError("audited extraction has no populated values.")

    namespaced = bool(macro_segments or micro_segments)
    allowed = set(_source_ids("diagnosis", clean_segments))
    allowed |= set(_source_ids("macro", macro_segments))
    allowed |= set(_source_ids("micro", micro_segments))
    user = report_v2_user(
        clean_segments,
        extraction.model_dump(mode="json"),
        macro_segments=macro_segments,
        micro_segments=micro_segments,
        namespaced=namespaced,
    )
    prompt = REPORT_V2_SYSTEM + "\n\n" + user
    model_client = client or OllamaClient()
    model_name = str(getattr(getattr(model_client, "config", None), "model", "unknown"))
    started = time.perf_counter()
    call_started = time.perf_counter()
    try:
        raw = model_client.generate_json(
            system=REPORT_V2_SYSTEM,
            user=user,
            json_schema=REPORT_V2_JSON_SCHEMA,
        )
    except Exception as exc:
        timing = dict(getattr(model_client, "last_timing", {}) or {}) or None
        call = ReportModelCallTrace(
            call_index=1,
            call_reason="primary",
            status="failed",
            elapsed_ms=int(round((time.perf_counter() - call_started) * 1000)),
            model=model_name,
            prompt_sha256=hash_text(prompt),
            prompt_chars=len(prompt),
            input_sha256=hash_payload({"diagnosis": clean_segments, "macro": macro_segments, "micro": micro_segments, "extraction": extraction.model_dump(mode="json")}),
            output_sha256=None,
            validation_result="not_run",
            error_kind=getattr(exc, "kind", type(exc).__name__),
            timing=timing,
        )
        setattr(exc, "report_model_call_traces", (call,))
        raise
    call = ReportModelCallTrace(
        call_index=1,
        call_reason="primary",
        status="success",
        elapsed_ms=int(round((time.perf_counter() - call_started) * 1000)),
        model=model_name,
        prompt_sha256=hash_text(prompt),
        prompt_chars=len(prompt),
        input_sha256=hash_payload({"diagnosis": clean_segments, "macro": macro_segments, "micro": micro_segments, "extraction": extraction.model_dump(mode="json")}),
        output_sha256=hash_payload(raw),
        validation_result="pending",
        timing=dict(getattr(model_client, "last_timing", {}) or {}) or None,
    )
    try:
        parsed = ModelReportV2.model_validate(raw)
    except ValidationError as exc:
        call = replace(call, validation_result="failed", error_kind="schema_invalid")
        safe = ReportGenerationError("Model output does not match generated_report/v2 schema")
        setattr(safe, "report_model_call_traces", (call,))
        raise safe from None

    conflicts = list(parsed.conflicts)
    audit_conflicts = list(_detect_audit_conflicts(extraction))
    for conflict in audit_conflicts:
        if conflict not in conflicts:
            conflicts.append(conflict)
    sections: dict[str, ReportSection | None] = {
        "macroscopic_findings": _section_from_draft("Macroscopic Findings", parsed.macroscopic_findings) if parsed.macroscopic_findings else None,
        "microscopic_findings": _section_from_draft("Microscopic Findings", parsed.microscopic_findings) if parsed.microscopic_findings else None,
        "integrated_diagnosis": _section_from_draft("Integrated Diagnosis / Conclusion", parsed.integrated_diagnosis),
        "case_summary": _section_from_draft("Case Summary", parsed.case_summary) if parsed.case_summary else None,
    }
    provenance: list[ReportSectionProvenance] = []
    for key in ("macroscopic_findings", "microscopic_findings", "integrated_diagnosis", "case_summary"):
        section = sections[key]
        if section is None:
            continue
        try:
            _validate_narrative(section, allowed_ids=allowed, extraction=extraction)
        except ReportGenerationError as exc:
            setattr(exc, "report_model_call_traces", (replace(call, validation_result="failed", error_kind="safety_validation"),))
            raise
        provenance.append(
            ReportSectionProvenance(
                heading=section.heading,
                source="generated_by_model",
                model_call_index=1,
            )
        )
        call = replace(call, validation_result="passed")

    # Safe compatibility: Macro/Micro missing from the model may use marked
    # source text. Integrated diagnosis is required; no fabricated conclusion.
    if macro_segments and sections["macroscopic_findings"] is None:
        fallback = _fallback_source_section("Macroscopic Findings", macro_segments, source="macro")
        if fallback is None:
            safe = ReportGenerationError("Macroscopic source exists but no usable Macro section.")
            setattr(safe, "report_model_call_traces", (replace(call, validation_result="failed", error_kind="safety_validation"),))
            raise safe
        sections["macroscopic_findings"] = fallback
        provenance.append(ReportSectionProvenance(heading=fallback.heading, source="source_text_fallback"))
    if micro_segments and sections["microscopic_findings"] is None:
        fallback = _fallback_source_section("Microscopic Findings", micro_segments, source="micro")
        if fallback is None:
            safe = ReportGenerationError("Microscopic source exists but no usable Micro section.")
            setattr(safe, "report_model_call_traces", (replace(call, validation_result="failed", error_kind="safety_validation"),))
            raise safe
        sections["microscopic_findings"] = fallback
        provenance.append(ReportSectionProvenance(heading=fallback.heading, source="source_text_fallback"))
    if sections["integrated_diagnosis"] is None:
        safe = ReportGenerationError("Integrated Diagnosis / Conclusion is required.")
        setattr(safe, "report_model_call_traces", (replace(call, validation_result="failed", error_kind="missing_required_sections"),))
        raise safe
    if not any(section is not None and section.heading == "Integrated Diagnosis / Conclusion" for section in sections.values()):
        safe = ReportGenerationError("Integrated Diagnosis / Conclusion is required.")
        setattr(safe, "report_model_call_traces", (replace(call, validation_result="failed", error_kind="missing_required_sections"),))
        raise safe

    conflicts = list(dict.fromkeys(conflicts))
    structured = _structured_diagnosis(extraction, conflicts)
    projection = [
        sections[key]
        for key in ("case_summary", "macroscopic_findings", "microscopic_findings", "integrated_diagnosis")
        if sections[key] is not None
    ]
    report = GeneratedClinicalReportV2(
        title=parsed.title,
        structured_diagnosis=structured,
        macroscopic_findings=sections["macroscopic_findings"],
        microscopic_findings=sections["microscopic_findings"],
        integrated_diagnosis=sections["integrated_diagnosis"],
        case_summary=sections["case_summary"],
        sections=projection,
        missing_information=structured.missing_information,
        conflicts=conflicts,
    )
    elapsed = time.perf_counter() - started
    return ReportGenerationTrace(
        report=report,
        raw_response=raw,
        model=model_name,
        elapsed_seconds=elapsed,
        model_call_traces=(call,),
        model_calls=1,
        fallback_used=any(p.source == "source_text_fallback" for p in provenance),
        fallback_reason="source_text_fallback" if any(p.source == "source_text_fallback" for p in provenance) else None,
        final_assembly_mode="model_narratives_plus_deterministic_structured_diagnosis",
        section_provenance=tuple(provenance),
        field_coverage={
            "populated_count": sum(1 for f in structured.fields.values() if f.status == StatusEnum.POPULATED),
            "covered_count": sum(1 for f in structured.fields.values() if f.status == StatusEnum.POPULATED),
            "coverage_ratio": 1.0,
            "uncovered_populated_fields": [],
            "added_by_section": {},
        },
        detected_conflicts=tuple(audit_conflicts),
    )


def generate_clinical_report_v2(
    clean_segments: list[dict[str, Any]],
    extraction: ColoStructExtraction | dict[str, Any],
    *,
    macro_segments: list[dict[str, Any]] | None = None,
    micro_segments: list[dict[str, Any]] | None = None,
    client: OllamaClient | None = None,
) -> GeneratedClinicalReportV2:
    return generate_clinical_report_v2_trace(
        clean_segments,
        extraction,
        macro_segments=macro_segments,
        micro_segments=micro_segments,
        client=client,
    ).report
