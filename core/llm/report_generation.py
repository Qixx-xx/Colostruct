"""Standalone summary-report generation for ColoStruct.

This is a new stage.  It does not replace Pass A, Pass B, the audit layer, or
the existing UI mock/Narrative text.  It consumes cleaned source segments and
an audited ``ColoStructExtraction`` and calls the project's existing
``OllamaClient``.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..pathology_schema import ColoStructExtraction, PATHOLOGY_FIELD_KEYS, StatusEnum
from ..tracing import hash_payload, hash_text
from .client import LLMError, OllamaClient
from .report_prompts import REPORT_SYSTEM, report_user

__all__ = [
    "GeneratedClinicalReport",
    "ReportGenerationError",
    "ReportGenerationTrace",
    "ReportModelCallTrace",
    "ReportSection",
    "ReportSectionProvenance",
    "generate_clinical_report",
    "generate_clinical_report_trace",
]


class ReportGenerationError(ValueError):
    """The model replied, but the result was not a usable report."""


class _ReportModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class ReportSection(_ReportModel):
    """One narrative section with traceable source references."""

    heading: str = Field(min_length=1)
    body: str = Field(min_length=1)
    source_segment_ids: list[str] = Field(min_length=1)
    field_keys: list[str] = Field(default_factory=list)
    uncertainty: str | None = None

    @field_validator("source_segment_ids", "field_keys")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in value:
            item = str(item).strip()
            if item and item not in seen:
                seen.add(item)
                cleaned.append(item)
        return cleaned


class GeneratedClinicalReport(_ReportModel):
    """Validated model output for one summary report."""

    schema_version: str = "generated_report/v1"
    title: str = Field(min_length=1)
    sections: list[ReportSection] = Field(min_length=1)
    missing_information: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


#: Ollama structured-output schema for the report stage.  This is deliberately
#: passed only by report generation; Pass A/B keep using plain JSON mode.
REPORT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "schema_version": {"type": "string"},
        "title": {"type": "string"},
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "heading": {"type": "string"},
                    "body": {"type": "string"},
                    "source_segment_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                    },
                    "field_keys": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "uncertainty": {"type": ["string", "null"]},
                },
                "required": [
                    "heading",
                    "body",
                    "source_segment_ids",
                    "field_keys",
                    "uncertainty",
                ],
            },
            "minItems": 1,
        },
        "missing_information": {
            "type": "array",
            "items": {"type": "string"},
        },
        "conflicts": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["title", "sections", "missing_information", "conflicts"],
}


@dataclass(frozen=True)
class ReportModelCallTrace:
    """Safe metadata for one Summary model call; never stores prompt/response text."""

    call_index: int
    call_reason: str
    status: str
    elapsed_ms: int
    model: str | None
    prompt_sha256: str
    prompt_chars: int
    input_sha256: str
    output_sha256: str | None
    validation_result: str
    error_kind: str | None = None
    timing: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "call_index": self.call_index,
            "call_reason": self.call_reason,
            "status": self.status,
            "elapsed_ms": self.elapsed_ms,
            "model": self.model,
            "prompt_sha256": self.prompt_sha256,
            "prompt_chars": self.prompt_chars,
            "input_sha256": self.input_sha256,
            "output_sha256": self.output_sha256,
            "validation_result": self.validation_result,
            "error_kind": self.error_kind,
            "timing": dict(self.timing) if self.timing else None,
        }


@dataclass(frozen=True)
class ReportSectionProvenance:
    """Internal provenance for one final report section."""

    heading: str
    source: str
    required_section_filled: bool = False
    model_call_index: int | None = None
    field_coverage_added: bool = False
    field_coverage_fields: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "heading": self.heading,
            "source": self.source,
            "required_section_filled": self.required_section_filled,
            "model_call_index": self.model_call_index,
            "field_coverage_added": self.field_coverage_added,
            "field_coverage_fields": list(self.field_coverage_fields),
        }


@dataclass(frozen=True)
class ReportGenerationTrace:
    """Report plus safe call-level/provenance metadata.

    ``raw_response`` is retained for backward-compatible internal tests/demo
    scripts only.  Experiment artifacts should use ``model_call_traces`` and
    ``section_provenance``, which contain no source/model text.
    """

    report: GeneratedClinicalReport
    raw_response: dict[str, Any]
    model: str
    elapsed_seconds: float
    model_call_traces: tuple[ReportModelCallTrace, ...] = ()
    model_calls: int = 0
    fallback_used: bool = False
    fallback_reason: str | None = None
    final_assembly_mode: str = "model_only"
    section_provenance: tuple[ReportSectionProvenance, ...] = ()
    discarded_model_sections: tuple[str, ...] = ()
    field_coverage: dict[str, Any] = field(default_factory=dict)
    detected_conflicts: tuple[str, ...] = ()


_REQUIRED_HEADINGS = (
    "case summary",
    "pathological findings",
    "histological description",
    "diagnosis / conclusion",
)

#: The model is asked for exactly these top-level keys.  A model sometimes echoes
#: prompt input keys (macro_segments/micro_segments/audited_extraction); those
#: are not report content and must not turn a structurally valid report into a
#: schema error.  Unknown keys are ignored, but all required output keys remain
#: mandatory.
_OUTPUT_KEYS = ("schema_version", "title", "sections", "missing_information", "conflicts")


def _normalise_heading(value: str) -> str:
    return " ".join(value.casefold().replace("diagnosis/conclusion", "diagnosis / conclusion").split())


_CANONICAL_HEADING_ALIASES: dict[str, str] = {
    "case summary": "Case Summary",
    "clinical summary": "Case Summary",
    "summary": "Case Summary",
    "pathological findings": "Pathological Findings",
    "pathology findings": "Pathological Findings",
    "pathological finding": "Pathological Findings",
    "histological description": "Histological Description",
    "histology description": "Histological Description",
    "histological findings": "Histological Description",
    "diagnosis / conclusion": "Diagnosis / Conclusion",
    "diagnosis and conclusion": "Diagnosis / Conclusion",
    "diagnosis/conclusion": "Diagnosis / Conclusion",
    "final diagnosis": "Diagnosis / Conclusion",
    "final diagnosis / conclusion": "Diagnosis / Conclusion",
    "macroscopic findings": "Macroscopic Findings",
    "macroscopic description": "Macroscopic Findings",
    "macro findings": "Macroscopic Findings",
    "gross findings": "Macroscopic Findings",
    "gross description": "Macroscopic Findings",
    "microscopic findings": "Microscopic Findings",
    "microscopic description": "Microscopic Findings",
    "micro findings": "Microscopic Findings",
    "microscopic examination": "Microscopic Findings",
}


def _canonical_heading(value: str) -> str | None:
    key = _normalise_heading(value)
    return _CANONICAL_HEADING_ALIASES.get(key)


def _merge_section_pair(left: ReportSection, right: ReportSection) -> ReportSection:
    """Merge synonym/duplicate sections without dropping source content."""
    body = left.body.strip()
    incoming = right.body.strip()
    if incoming and incoming not in body:
        body = (body + "\n\n" + incoming).strip() if body else incoming
    sources = list(dict.fromkeys([*left.source_segment_ids, *right.source_segment_ids]))
    fields = list(dict.fromkeys([*left.field_keys, *right.field_keys]))
    uncertainty_parts = [
        text.strip()
        for text in (left.uncertainty, right.uncertainty)
        if text and text.strip()
    ]
    uncertainty = " ".join(dict.fromkeys(uncertainty_parts)) or None
    return left.model_copy(
        update={
            "body": body,
            "source_segment_ids": sources,
            "field_keys": fields,
            "uncertainty": uncertainty,
        }
    )


def _canonicalize_sections(
    report: GeneratedClinicalReport,
) -> GeneratedClinicalReport:
    """Normalize known synonym headings and coalesce duplicate canonicals."""
    ordered: list[ReportSection] = []
    index: dict[str, int] = {}
    for section in report.sections:
        canonical = _canonical_heading(section.heading)
        if canonical is None:
            # Keep unknown headings for the final structure check to reject
            # explicitly rather than silently deleting content.
            ordered.append(section)
            continue
        normalized_section = section.model_copy(update={"heading": canonical})
        if canonical in index:
            position = index[canonical]
            ordered[position] = _merge_section_pair(
                ordered[position], normalized_section
            )
        else:
            index[canonical] = len(ordered)
            ordered.append(normalized_section)
    return report.model_copy(update={"sections": ordered})


def _validate_report(
    report: GeneratedClinicalReport,
    *,
    allowed_segment_ids: set[str],
    extraction: ColoStructExtraction,
    source_segments: list[dict[str, Any]],
) -> None:
    """Enforce traceability, required sections, and flagged-field caution."""
    headings = {_canonical_heading(section.heading) for section in report.sections}
    expected = {
        _canonical_heading(heading) for heading in _REQUIRED_HEADINGS
    }
    missing_headings = [heading for heading in expected if heading not in headings]
    if missing_headings:
        raise ReportGenerationError(
            "Report is missing required sections: " + ", ".join(missing_headings)
        )

    for section in report.sections:
        unknown_segments = [
            segment_id
            for segment_id in section.source_segment_ids
            if segment_id not in allowed_segment_ids
        ]
        if unknown_segments:
            raise ReportGenerationError(
                "Report section cites unknown source segments: "
                + ", ".join(unknown_segments)
            )
        unknown_fields = [
            field_key
            for field_key in section.field_keys
            if field_key not in PATHOLOGY_FIELD_KEYS
        ]
        if unknown_fields:
            raise ReportGenerationError(
                "Report section cites unknown field keys: "
                + ", ".join(unknown_fields)
            )
        if not section.body.strip():
            raise ReportGenerationError("Report section body must not be empty.")

        for field_key in section.field_keys:
            status = extraction.fields[field_key].status
            if status == StatusEnum.FLAGGED and not (section.uncertainty or "").strip():
                raise ReportGenerationError(
                    f"Report section cites flagged field {field_key} without uncertainty text."
                )
            if status == StatusEnum.ABSENT:
                raise ReportGenerationError(
                    f"Report section cites absent field {field_key}; do not present it as a finding."
                )

    # A partial margin field must not be generalized into "margins clear".
    body = " ".join(section.body.casefold() for section in report.sections)
    margin_field = extraction.fields["proximal_and_distal_margins"]
    margin_value = (margin_field.value or "").casefold()
    claims_clear_margins = (
        "margin" in body
        and any(term in body for term in ("clear", "negative", "free of tumour", "free of tumor"))
    )
    source_has_clear_margins = any(
        "margin" in str(segment.get("text", "")).casefold()
        and any(
            term in str(segment.get("text", "")).casefold()
            for term in ("clear", "negative", "free of tumour", "free of tumor")
        )
        for segment in source_segments
    )
    if claims_clear_margins and not source_has_clear_margins and (
        margin_field.status != StatusEnum.POPULATED
        or "not mentioned" in margin_value
        or "not applicable" in margin_value
    ):
        raise ReportGenerationError(
            "Report claims clear/negative margins while the margin field is incomplete or flagged."
        )


def _validate_canonical_structure(
    report: GeneratedClinicalReport,
    *,
    require_macro: bool = False,
    require_micro: bool = False,
) -> None:
    """Require the canonical core (and supplied Macro/Micro) sections."""
    expected = {
        _canonical_heading(heading) for heading in _REQUIRED_HEADINGS
    }
    if require_macro:
        expected.add(_canonical_heading("Macroscopic Findings"))
    if require_micro:
        expected.add(_canonical_heading("Microscopic Findings"))

    headings: list[str] = []
    unknown: list[str] = []
    for section in report.sections:
        canonical = _canonical_heading(section.heading)
        if canonical is None:
            unknown.append(section.heading)
        else:
            headings.append(canonical)
    if unknown:
        raise ReportGenerationError(
            "Report contains noncanonical sections: " + ", ".join(unknown)
        )
    if len(headings) != len(set(headings)):
        raise ReportGenerationError("Report contains duplicate canonical sections.")
    actual = set(headings)
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing or extra:
        parts = []
        if missing:
            parts.append("missing: " + ", ".join(missing))
        if extra:
            parts.append("extra: " + ", ".join(extra))
        raise ReportGenerationError(
            "Report canonical section set is invalid (" + "; ".join(parts) + ")."
        )


_POPULATED_FIELD_SECTION: dict[str, str] = {
    "tumour_site": "Case Summary",
    "operative_procedure": "Case Summary",
    "tumour_dimension": "Case Summary",
    "tumour_perforation": "Pathological Findings",
    "relation_to_anterior_peritoneal_reflection": "Pathological Findings",
    "plane_of_mesorectal_excision": "Diagnosis / Conclusion",
    "histological_tumour_type": "Pathological Findings",
    "histological_tumour_grade": "Histological Description",
    "extent_of_invasion": "Histological Description",
    "lymphatic_and_venous_invasion": "Histological Description",
    "perineural_invasion": "Histological Description",
    "lymph_node_status": "Diagnosis / Conclusion",
    "tumour_deposits": "Pathological Findings",
    "proximal_and_distal_margins": "Diagnosis / Conclusion",
    "circumferential_margin": "Diagnosis / Conclusion",
}


def _ensure_populated_coverage(
    report: GeneratedClinicalReport,
    extraction: ColoStructExtraction,
) -> tuple[GeneratedClinicalReport, dict[str, tuple[str, ...]]]:
    """Register every populated field in a medically appropriate canonical section."""
    covered = {
        field_key for section in report.sections for field_key in section.field_keys
    }
    additions: dict[str, tuple[str, ...]] = {}
    sections = list(report.sections)
    for field_key in PATHOLOGY_FIELD_KEYS:
        field = extraction.fields[field_key]
        if field.status != StatusEnum.POPULATED or field_key in covered:
            continue
        heading = _POPULATED_FIELD_SECTION.get(field_key)
        if heading is None:
            raise ReportGenerationError(
                f"No safe section mapping for populated field {field_key}."
            )
        target_index = None
        for index, section in enumerate(sections):
            if _canonical_heading(section.heading) == heading:
                target_index = index
                break
        if target_index is None:
            raise ReportGenerationError(
                f"No section available to cover populated field {field_key}."
            )
        section = sections[target_index]
        sections[target_index] = section.model_copy(
            update={"field_keys": [*section.field_keys, field_key]}
        )
        additions.setdefault(heading, tuple())
        additions[heading] = (*additions[heading], field_key)
        covered.add(field_key)

    uncovered = [
        key
        for key in PATHOLOGY_FIELD_KEYS
        if extraction.fields[key].status == StatusEnum.POPULATED and key not in covered
    ]
    if uncovered:
        raise ReportGenerationError(
            "Populated fields are not covered by any section: " + ", ".join(uncovered)
        )
    return report.model_copy(update={"sections": sections}), additions


_CONFLICT_MARKERS = (
    "极性相反",
    "conflict",
    "contradict",
    "inconsistent",
    "矛盾",
)


def _detect_audit_conflicts(extraction: ColoStructExtraction) -> tuple[str, ...]:
    """Detect only explicit audit-reported conflicts; no semantic overclaiming."""
    findings: list[str] = []
    for key in PATHOLOGY_FIELD_KEYS:
        field = extraction.fields[key]
        if field.status != StatusEnum.FLAGGED:
            continue
        message = str(field.validation_msg or "").casefold()
        if any(marker in message for marker in _CONFLICT_MARKERS):
            findings.append(f"{key}: audit-reported conflicting evidence")
    return tuple(dict.fromkeys(findings))


def _merge_conflicts(
    report: GeneratedClinicalReport,
    extraction: ColoStructExtraction,
) -> tuple[GeneratedClinicalReport, tuple[str, ...]]:
    detected = _detect_audit_conflicts(extraction)
    if not detected:
        return report, ()
    existing = list(report.conflicts)
    for item in detected:
        if item not in existing:
            existing.append(item)
    return report.model_copy(update={"conflicts": existing}), detected


def _parse_report(
    raw: dict[str, Any],
    *,
    allowed_segment_ids: set[str],
    extraction: ColoStructExtraction,
    source_segments: list[dict[str, Any]],
    validate: bool = True,
) -> GeneratedClinicalReport:
    report_payload = {key: raw[key] for key in _OUTPUT_KEYS if key in raw}
    try:
        report = GeneratedClinicalReport.model_validate(report_payload)
    except ValidationError as exc:
        # Do not echo model contents: they may contain clinical text.
        locations = [
            ".".join(str(part) for part in error.get("loc", ()))
            for error in exc.errors()[:5]
        ]
        raise ReportGenerationError(
            "Model output does not match report schema"
            + (f" at {', '.join(locations)}" if locations else "")
            + " (top-level keys: "
            + ", ".join(sorted(str(key) for key in raw)[:12])
            + ")"
        ) from None
    report = _canonicalize_sections(report)
    if validate:
        _validate_report(
            report,
            allowed_segment_ids=allowed_segment_ids,
            extraction=extraction,
            source_segments=source_segments,
        )
    return report


def _classify_report_error(exc: ReportGenerationError) -> str:
    """Map a report validation failure to a bounded, safe category."""
    message = str(exc).casefold()
    if "missing required sections" in message:
        return "missing_required_sections"
    if "cites unknown source segments" in message:
        return "unknown_source_segments"
    if "cites unknown field keys" in message:
        return "unknown_field_keys"
    if "flagged field" in message and "uncertainty" in message:
        return "flagged_field_without_uncertainty"
    if "cites absent field" in message:
        return "absent_field_used"
    if "claims clear/negative margins" in message:
        return "partial_margin_generalized"
    if "does not match report schema" in message:
        return "schema_invalid"
    if "body must not be empty" in message:
        return "empty_section_body"
    return "other_validation"


def _attach_call_traces(
    exc: BaseException,
    calls: list[ReportModelCallTrace],
) -> None:
    """Attach safe call metadata to a propagating exception for API logging."""
    try:
        setattr(exc, "report_model_call_traces", tuple(calls))
    except Exception:
        # Never let diagnostics mask the original failure.
        pass


def _section_validation_error(
    section: ReportSection,
    *,
    allowed_segment_ids: set[str],
    extraction: ColoStructExtraction,
) -> str | None:
    """Return a bounded error for one unsafe model section, or None."""
    if not section.body.strip():
        return "empty_section_body"
    if any(sid not in allowed_segment_ids for sid in section.source_segment_ids):
        return "unknown_source_segments"
    if any(key not in PATHOLOGY_FIELD_KEYS for key in section.field_keys):
        return "unknown_field_keys"
    for field_key in section.field_keys:
        status = extraction.fields[field_key].status
        if status == StatusEnum.FLAGGED and not (section.uncertainty or "").strip():
            return "flagged_field_without_uncertainty"
        if status == StatusEnum.ABSENT:
            return "absent_field_used"
    return None


def _retain_safe_sections(
    report: GeneratedClinicalReport,
    *,
    allowed_segment_ids: set[str],
    extraction: ColoStructExtraction,
) -> tuple[GeneratedClinicalReport, tuple[str, ...]]:
    """Keep only individually safe primary sections; never keep unsafe content."""
    safe: list[ReportSection] = []
    discarded: list[str] = []
    for section in report.sections:
        if (
            _section_validation_error(
                section,
                allowed_segment_ids=allowed_segment_ids,
                extraction=extraction,
            )
            is None
        ):
            safe.append(section)
        else:
            discarded.append(section.heading)
    return report.model_copy(update={"sections": safe}), tuple(discarded)


def _extraction_payload(extraction: ColoStructExtraction) -> dict[str, Any]:
    return extraction.model_dump(mode="json")


def _source_ids(
    segments: list[dict[str, Any]],
    source: str,
    *,
    namespaced: bool,
) -> list[str]:
    return [
        f"{source}:{str(segment.get('segment_id', '')).strip()}"
        if namespaced
        else str(segment.get("segment_id", "")).strip()
        for segment in segments
        if str(segment.get("segment_id", "")).strip()
    ]


def _append_source_sections(
    report: GeneratedClinicalReport,
    *,
    macro_segments: list[dict[str, Any]],
    micro_segments: list[dict[str, Any]],
    namespaced: bool,
) -> GeneratedClinicalReport:
    """Append verbatim source-derived sections when the model omits them.

    This is a conservative fallback for a model that returns required core
    sections but ignores the separate Macro/Micro sources.  It does not invent
    facts: bodies are the supplied source text, and every body cites its actual
    source segment IDs.  A separate step can later replace these with a
    model-written summary.
    """
    existing = {_canonical_heading(section.heading) for section in report.sections}
    sections = list(report.sections)

    for heading, source, segments in (
        ("Macroscopic Findings", "macro", macro_segments),
        ("Microscopic Findings", "micro", micro_segments),
    ):
        normalized = _canonical_heading(heading)
        if normalized in existing:
            continue
        body = " ".join(
            str(segment.get("text", "")).strip()
            for segment in segments
            if str(segment.get("text", "")).strip()
        ).strip()
        ids = _source_ids(segments, source, namespaced=namespaced)
        if not body or not ids:
            continue
        sections.append(
            ReportSection(
                heading=heading,
                body=body,
                source_segment_ids=ids,
                field_keys=[],
                uncertainty=(
                    "Verbatim source-derived section; it is not a confirmed "
                    "structured-field conclusion."
                ),
            )
        )
    return report.model_copy(update={"sections": sections})


def _ensure_required_sections(
    report: GeneratedClinicalReport,
    *,
    clean_segments: list[dict[str, Any]],
    extraction: ColoStructExtraction,
    namespaced: bool,
) -> GeneratedClinicalReport:
    """Fill only missing required headings from audited structured fields.

    This is a conservative fallback for a model that returns a subset of the
    required section list.  It never invents a value: the body is assembled
    from populated fields and cites those fields' actual evidence segment IDs.
    Missing-section bodies are flagged in ``uncertainty`` when any source field
    is FLAGGED.
    """
    section_fields: dict[str, tuple[str, ...]] = {
        "Case Summary": (
            "tumour_site",
            "operative_procedure",
            "tumour_dimension",
            "tumour_perforation",
        ),
        "Pathological Findings": (
            "tumour_site",
            "histological_tumour_type",
            "histological_tumour_grade",
            "extent_of_invasion",
            "lymph_node_status",
            "tumour_deposits",
        ),
        "Histological Description": (
            "histological_tumour_type",
            "histological_tumour_grade",
            "extent_of_invasion",
            "lymphatic_and_venous_invasion",
            "perineural_invasion",
        ),
        "Diagnosis / Conclusion": (
            "histological_tumour_type",
            "histological_tumour_grade",
            "lymph_node_status",
            "circumferential_margin",
        ),
    }
    existing = {_canonical_heading(section.heading) for section in report.sections}
    sections = list(report.sections)
    all_diagnosis_ids = _source_ids(
        clean_segments, "diagnosis", namespaced=namespaced
    )

    for heading, keys in section_fields.items():
        if _canonical_heading(heading) in existing:
            continue
        values: list[str] = []
        field_keys: list[str] = []
        evidence_ids: list[str] = []
        has_flagged = False
        for key in keys:
            field = extraction.fields[key]
            if not field.value:
                continue
            values.append(str(field.value))
            field_keys.append(key)
            if field.status == StatusEnum.FLAGGED:
                has_flagged = True
            for evidence in field.evidence:
                segment_id = str(evidence.segment_id).strip()
                if segment_id:
                    evidence_ids.append(
                        f"diagnosis:{segment_id}" if namespaced else segment_id
                    )
        body = "; ".join(values).strip()
        if not body:
            if heading == "Diagnosis / Conclusion":
                raise ReportGenerationError(
                    "Insufficient audited fields to assemble Diagnosis / Conclusion."
                )
            body = "No structured evidence is available for this section."
        sections.append(
            ReportSection(
                heading=heading,
                body=body,
                source_segment_ids=sorted(set(evidence_ids or all_diagnosis_ids)),
                field_keys=field_keys,
                uncertainty=(
                    "Some cited structured fields are FLAGGED and require review."
                    if has_flagged
                    else "Section assembled from audited structured fields."
                ),
            )
        )
    return report.model_copy(update={"sections": sections})


def generate_clinical_report_trace(
    clean_segments: list[dict[str, Any]],
    extraction: ColoStructExtraction | dict[str, Any],
    *,
    macro_segments: list[dict[str, Any]] | None = None,
    micro_segments: list[dict[str, Any]] | None = None,
    client: OllamaClient | None = None,
) -> ReportGenerationTrace:
    """Generate a report and retain raw response/model/timing.

    ``extraction`` should normally be the object returned by the B audit layer.
    Macro/Micro segments are optional independent sources; when present they
    are namespaced so their segment IDs cannot collide with diagnosis IDs.
    """
    if not clean_segments:
        raise ValueError("clean_segments must not be empty")
    ids = [str(segment.get("segment_id", "")).strip() for segment in clean_segments]
    if any(not segment_id for segment_id in ids) or len(set(ids)) != len(ids):
        raise ValueError("Every segment must have a unique non-empty segment_id")
    if any(not isinstance(segment.get("text"), str) for segment in clean_segments):
        raise ValueError("Every segment must contain text as a string")

    macro_segments = macro_segments or []
    micro_segments = micro_segments or []
    for source, segments in (("macro", macro_segments), ("micro", micro_segments)):
        source_ids = [str(segment.get("segment_id", "")).strip() for segment in segments]
        if any(not segment_id for segment_id in source_ids) or len(set(source_ids)) != len(source_ids):
            raise ValueError(f"Every {source} segment must have a unique non-empty segment_id")
        if any(not isinstance(segment.get("text"), str) for segment in segments):
            raise ValueError(f"Every {source} segment must contain text as a string")

    if isinstance(extraction, dict):
        extraction = ColoStructExtraction.model_validate(extraction)
    if not isinstance(extraction, ColoStructExtraction):
        raise TypeError("extraction must be a ColoStructExtraction or a field mapping")

    if not any(field.value for field in extraction.fields.values()):
        # A report over a completely empty extraction would be a plausible-looking
        # empty success; reject it instead.
        raise ReportGenerationError(
            "Cannot generate a report: audited extraction has no populated values."
        )

    namespaced = bool(macro_segments or micro_segments)

    def _ids(source: str, segments: list[dict[str, Any]]) -> set[str]:
        result: set[str] = set()
        for segment in segments:
            original_id = str(segment.get("segment_id", "")).strip()
            result.add(f"{source}:{original_id}" if namespaced else original_id)
        return result

    allowed_segment_ids = (
        _ids("diagnosis", clean_segments)
        | _ids("macro", macro_segments)
        | _ids("micro", micro_segments)
    )
    source_segments = [*clean_segments, *macro_segments, *micro_segments]

    model_client = client or OllamaClient()
    extraction_payload = _extraction_payload(extraction)
    model_name = str(
        getattr(getattr(model_client, "config", None), "model", "unknown")
    )
    call_traces: list[ReportModelCallTrace] = []
    fallback_used = False
    fallback_reason: str | None = None
    discarded_model_sections: tuple[str, ...] = ()
    started = time.perf_counter()

    primary_user = report_user(
        clean_segments,
        extraction_payload,
        macro_segments=macro_segments,
        micro_segments=micro_segments,
    )
    primary_prompt = REPORT_SYSTEM + "\n\n" + primary_user
    primary_input_hash = hash_payload(
        {
            "diagnosis": clean_segments,
            "extraction": extraction_payload,
            "macro": macro_segments,
            "micro": micro_segments,
        }
    )
    primary_started = time.perf_counter()
    try:
        raw = model_client.generate_json(
            system=REPORT_SYSTEM,
            user=primary_user,
            json_schema=REPORT_JSON_SCHEMA,
        )
    except Exception as exc:
        call_traces.append(
            ReportModelCallTrace(
                call_index=1,
                call_reason="primary",
                status="failed",
                elapsed_ms=int(round((time.perf_counter() - primary_started) * 1000)),
                model=model_name,
                prompt_sha256=hash_text(primary_prompt),
                prompt_chars=len(primary_prompt),
                input_sha256=primary_input_hash,
                output_sha256=None,
                validation_result="not_run",
                error_kind=getattr(exc, "kind", type(exc).__name__),
                timing=dict(getattr(model_client, "last_timing", {}) or {}) or None,
            )
        )
        _attach_call_traces(exc, call_traces)
        raise
    call_traces.append(
        ReportModelCallTrace(
            call_index=1,
            call_reason="primary",
            status="success",
            elapsed_ms=int(round((time.perf_counter() - primary_started) * 1000)),
            model=model_name,
            prompt_sha256=hash_text(primary_prompt),
            prompt_chars=len(primary_prompt),
            input_sha256=primary_input_hash,
            output_sha256=hash_payload(raw),
            validation_result="pending",
            timing=dict(getattr(model_client, "last_timing", {}) or {}) or None,
        )
    )

    primary_error: str | None = None
    try:
        # Parse structure first.  A structurally valid primary is never allowed
        # to trigger a second model call merely because a required heading is
        # missing; safe sections are retained and missing headings are filled
        # deterministically below.
        report = _parse_report(
            raw,
            allowed_segment_ids=allowed_segment_ids,
            extraction=extraction,
            source_segments=source_segments,
            validate=False,
        )
    except ReportGenerationError as exc:
        call_traces[-1] = replace(
            call_traces[-1],
            validation_result="failed",
            error_kind=_classify_report_error(exc),
        )
        _attach_call_traces(exc, call_traces)
        raise

    try:
        _validate_report(
            report,
            allowed_segment_ids=allowed_segment_ids,
            extraction=extraction,
            source_segments=source_segments,
        )
        call_traces[-1] = replace(call_traces[-1], validation_result="passed")
    except ReportGenerationError as exc:
        primary_error = _classify_report_error(exc)
        call_traces[-1] = replace(
            call_traces[-1],
            validation_result="failed",
            error_kind=primary_error,
        )
        # Only a missing-heading failure is repairable from audited fields.
        # Citation/field/FLAGGED/ABSENT/schema errors must fail rather than
        # silently dropping medical content or presenting a misleading report.
        if primary_error != "missing_required_sections":
            _attach_call_traces(exc, call_traces)
            raise
        safe_report, discarded_model_sections = _retain_safe_sections(
            report,
            allowed_segment_ids=allowed_segment_ids,
            extraction=extraction,
        )
        # Unsafe model sections are not restored.  Continue with the safe
        # remainder and deterministic repair; the discarded headings are
        # recorded in the trace instead of aborting the whole report.
        report = safe_report

    model_section_headings = [section.heading for section in report.sections]
    assembled_headings: list[str] = []
    source_headings: list[str] = []

    # Deterministic repair/assembly is intentionally local to this same model
    # call.  No diagnosis-only fallback request is made.
    if primary_error is not None or macro_segments or micro_segments:
        before_ensure_count = len(report.sections)
        try:
            report = _ensure_required_sections(
                report,
                clean_segments=clean_segments,
                extraction=extraction,
                namespaced=namespaced,
            )
        except Exception as exc:
            _attach_call_traces(exc, call_traces)
            raise
        assembled_headings = [
            section.heading for section in report.sections[before_ensure_count:]
        ]
        before_append_count = len(report.sections)
        try:
            report = _append_source_sections(
                report,
                macro_segments=macro_segments,
                micro_segments=micro_segments,
                namespaced=namespaced,
            )
        except Exception as exc:
            _attach_call_traces(exc, call_traces)
            raise
        source_headings = [
            section.heading for section in report.sections[before_append_count:]
        ]
        try:
            _validate_report(
                report,
                allowed_segment_ids=allowed_segment_ids,
                extraction=extraction,
                source_segments=source_segments,
            )
        except ReportGenerationError as exc:
            _attach_call_traces(exc, call_traces)
            raise

    # Populated fields must be registered in a medically appropriate canonical
    # section even when the model omitted them from field_keys.
    try:
        report, coverage_additions = _ensure_populated_coverage(
            report, extraction
        )
        report, detected_conflicts = _merge_conflicts(report, extraction)
    except Exception as exc:
        _attach_call_traces(exc, call_traces)
        raise
    populated_keys = [
        key
        for key in PATHOLOGY_FIELD_KEYS
        if extraction.fields[key].status == StatusEnum.POPULATED
    ]
    covered_keys = {
        key for section in report.sections for key in section.field_keys
    }
    uncovered_populated = [key for key in populated_keys if key not in covered_keys]
    field_coverage = {
        "populated_count": len(populated_keys),
        "covered_count": len([key for key in populated_keys if key in covered_keys]),
        "coverage_ratio": (
            round(
                len([key for key in populated_keys if key in covered_keys])
                / len(populated_keys),
                4,
            )
            if populated_keys
            else 1.0
        ),
        "uncovered_populated_fields": uncovered_populated,
        "added_by_section": {
            heading: list(keys) for heading, keys in coverage_additions.items()
        },
    }
    try:
        _validate_report(
            report,
            allowed_segment_ids=allowed_segment_ids,
            extraction=extraction,
            source_segments=source_segments,
        )
        _validate_canonical_structure(
            report,
            require_macro=bool(macro_segments),
            require_micro=bool(micro_segments),
        )
    except ReportGenerationError as exc:
        _attach_call_traces(exc, call_traces)
        raise

    provenance: list[ReportSectionProvenance] = []
    for section in report.sections:
        coverage_fields = coverage_additions.get(section.heading, ())
        if section.heading in model_section_headings:
            provenance.append(
                ReportSectionProvenance(
                    heading=section.heading,
                    source="generated_by_model",
                    required_section_filled=False,
                    model_call_index=1,
                    field_coverage_added=bool(coverage_fields),
                    field_coverage_fields=coverage_fields,
                )
            )
        elif section.heading in assembled_headings:
            provenance.append(
                ReportSectionProvenance(
                    heading=section.heading,
                    source="assembled_from_audited_fields",
                    required_section_filled=True,
                    field_coverage_added=bool(coverage_fields),
                    field_coverage_fields=coverage_fields,
                )
            )
        elif section.heading in source_headings:
            provenance.append(
                ReportSectionProvenance(
                    heading=section.heading,
                    source="source_text_fallback",
                    required_section_filled=False,
                    field_coverage_added=bool(coverage_fields),
                    field_coverage_fields=coverage_fields,
                )
            )
        else:
            # Conservative fallback for an unexpected assembly path; never
            # label an unclassified section as pure model output.
            provenance.append(
                ReportSectionProvenance(
                    heading=section.heading,
                    source="assembled_from_audited_fields",
                    required_section_filled=True,
                    field_coverage_added=bool(coverage_fields),
                    field_coverage_fields=coverage_fields,
                )
            )

    has_assembled = any(
        item.source == "assembled_from_audited_fields" for item in provenance
    )
    has_source_fallback = any(
        item.source == "source_text_fallback" for item in provenance
    )
    if has_assembled and has_source_fallback:
        final_assembly_mode = "model_plus_assembled_fields_plus_source_text"
    elif has_assembled:
        final_assembly_mode = "model_plus_assembled_fields"
    elif has_source_fallback:
        final_assembly_mode = "model_plus_source_text"
    else:
        final_assembly_mode = "model_only"

    fallback_used = primary_error is not None or has_source_fallback
    if primary_error is not None:
        fallback_reason = primary_error
    elif has_source_fallback:
        fallback_reason = "source_text_missing"

    elapsed = time.perf_counter() - started
    return ReportGenerationTrace(
        report=report,
        raw_response=raw,
        model=model_name,
        elapsed_seconds=elapsed,
        model_call_traces=tuple(call_traces),
        model_calls=len(call_traces),
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        final_assembly_mode=final_assembly_mode,
        section_provenance=tuple(provenance),
        discarded_model_sections=discarded_model_sections,
        field_coverage=field_coverage,
        detected_conflicts=detected_conflicts,
    )


def generate_clinical_report(
    clean_segments: list[dict[str, Any]],
    extraction: ColoStructExtraction | dict[str, Any],
    *,
    macro_segments: list[dict[str, Any]] | None = None,
    micro_segments: list[dict[str, Any]] | None = None,
    client: OllamaClient | None = None,
) -> GeneratedClinicalReport:
    """Generate and validate one summary report.

    Raises:
        ValueError: invalid source segments/extraction.
        LLMError: Ollama unreachable, timeout, empty message, or invalid JSON.
        ReportGenerationError: valid JSON but missing sections/schema/citations.
    """
    return generate_clinical_report_trace(
        clean_segments,
        extraction,
        macro_segments=macro_segments,
        micro_segments=micro_segments,
        client=client,
    ).report
