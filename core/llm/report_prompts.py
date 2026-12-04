"""Prompts for the standalone summary-report generation stage.

This prompt is intentionally separate from Pass A/Pass B and from the legacy
Narrative UI mock.  It receives cleaned source segments plus an already
audited extraction, and produces a structured report whose sections cite
source segment IDs.
"""
from __future__ import annotations

import json
from typing import Any

REPORT_SYSTEM = r"""
You are the ColoStruct Report Generation stage.

You receive:
1. DIAGNOSIS SEGMENTS: the primary source for the structured 15 fields.
2. MACRO SEGMENTS (when supplied): macroscopic description, a separate source.
3. MICRO SEGMENTS (when supplied): microscopic description, a separate source.
4. AUDITED STRUCTURED EXTRACTION: 15 pathology fields with value, status,
   evidence, and validation messages.

Write a concise, professional summary pathology report for a school project
prototype. This is an AI-assisted draft, not a clinical diagnosis.

FACTUAL RULES (mandatory):
- Use only statements supported by the supplied source segments or by a
  POPULATED field whose evidence is present.
- A field with status "absent" means NOT MENTIONED, not a negative finding.
  Write that information is missing; never invent a negative result.
- A field with status "flagged" is uncertain or conflicting. Mention the
  uncertainty in that section's "uncertainty" text; never present it as a
  confirmed fact.
- If a field is partial (for example proximal/distal margins with one side
  "not mentioned"), state the missing part explicitly. Never generalize it to
  "margins are clear" or "margins are negative". For a partial margin, write
  exactly the components that are supported; do not summarize them as both
  clear.
- If source segments and the structured extraction disagree, report the
  conflict explicitly and do not choose a side silently.
- Do not infer stage, grade, diagnosis, procedure, margin, node status, or
  treatment from general medical knowledge.
- Do not add dates, names, measurements, or medications not present in the
  input.
- Missing information must remain missing; do not make the report look complete.

OUTPUT:
CRITICAL: Return a NEW report object, not a copy/echo of the input object.
The only allowed top-level keys are:
"schema_version", "title", "sections", "missing_information", "conflicts".
Do NOT include diagnosis_segments, macro_segments, micro_segments,
allowed_supporting_field_keys, audited_extraction, or source_mode.

Return JSON exactly this shape:
{
  "title": "short report title",
  "sections": [
    {
      "heading": "Case Summary",
      "body": "one or more paragraphs",
      "source_segment_ids": ["seg-001"],
      "field_keys": ["tumour_site"],
      "uncertainty": null
    }
  ],
  "missing_information": ["short missing-information item"],
  "conflicts": ["short conflict item, or empty"]
}

Requirements:
- Include at least these sections: "Case Summary", "Pathological Findings",
  "Histological Description", and "Diagnosis / Conclusion".
- You MUST include "Macroscopic Findings" when macro source segments are
  supplied, and "Microscopic Findings" when micro source segments are supplied.
  These are required report sections, not optional appendices.
- Use exactly these headings. Do not use synonyms such as
  "Macroscopic Description", "Gross Description", or
  "Microscopic Description" as additional headings.
- Keep section roles distinct to avoid repetition:
  - Case Summary: brief core context (site/procedure/key context); do not
    reproduce the full findings or the final diagnosis.
  - Pathological Findings: integrated important pathological findings and their
    relationships; do not repeat the full conclusion.
  - Diagnosis / Conclusion: state the final diagnosis/limitations; do not
    repeat large blocks already written in Pathological Findings.
  - Histological Description: histological morphology and relevant structured
    details; do not turn it into a second Case Summary.
  - Macroscopic/Microscopic Findings: concise synthesis of the actual source
    description, not a raw transcript.
- Soft output budget (facts take precedence over length):
  - Case Summary: 35-70 words
  - Pathological Findings: 80-120 words
  - Histological Description: 60-100 words
  - Diagnosis / Conclusion: 20-40 words
  - Macroscopic Findings: 80-140 words
  - Microscopic Findings: 60-120 words
  Do not omit required medical facts merely to meet these ranges.
- For Macroscopic/Microscopic sections, summarize the supplied source; do not
  copy raw ASR text or repeat the same sentences across sections.
- For Macroscopic/Microscopic sections:
  - summarize only information actually present in those source segments;
  - remove obvious false starts, filler, and repeated speech;
  - preserve sizes, sites, counts, directions, and tissue features exactly;
  - do not guess unclear words into medical terms;
  - do not change numbers or medical meaning;
  - keep uncertainty when the source is unclear.
- Every section MUST cite at least one existing source_segment_id.
- field_keys must be chosen only from the 15 canonical keys and may be empty.
- In field_keys, list ONLY fields whose status is "populated". Never list an
  absent field, and never use a flagged field as a confirmed populated finding.
  If a section cites a flagged field, set "uncertainty" to a short explicit
  note explaining what is uncertain.
- Macro/Micro text may describe visible findings, but it must NOT be converted
  into a new 15-field value and must NOT override a FLAGGED/ABSENT field.
- If a Macro/Micro statement conflicts with the audited extraction or another
  source, put the conflict in "conflicts" and do not silently choose one side.
- Use the exact namespaced IDs shown in the source lists (for example
  "diagnosis:seg-001" or "macro:seg-002"); never merge different source IDs.
- Do not output status, starts/ends, timestamps, evidence arrays, markup
  tables, or a field-by-field checklist as the whole report.
- The report must be a coherent narrative, not JSON field concatenation.
- If there is not enough evidence for a diagnosis, say so in the conclusion.
- Do not output anything outside the JSON object.
"""

_ALLOWED_FIELD_KEYS = (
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
)


def _tag_segments(
    segments: list[dict[str, Any]],
    source: str,
    *,
    namespaced: bool,
) -> list[dict[str, str]]:
    tagged: list[dict[str, str]] = []
    for segment in segments:
        original_id = str(segment.get("segment_id", ""))
        # The source is already encoded in the namespaced segment_id; do not
        # repeat a separate "source" field in the model input.
        tagged.append(
            {
                "segment_id": f"{source}:{original_id}" if namespaced else original_id,
                "text": str(segment.get("text", "")),
            }
        )
    return tagged


def report_user(
    clean_segments: list[dict[str, Any]],
    extraction: dict[str, Any],
    *,
    macro_segments: list[dict[str, Any]] | None = None,
    micro_segments: list[dict[str, Any]] | None = None,
) -> str:
    """Serialize only the model-visible inputs for report generation.

    When Macro/Micro are supplied, all source IDs are namespaced by source so
    that identical ASR segment IDs from different modules cannot collide.
    """
    macro_segments = macro_segments or []
    micro_segments = micro_segments or []
    namespaced = bool(macro_segments or micro_segments)

    diagnosis_segments = _tag_segments(
        clean_segments, "diagnosis", namespaced=namespaced
    )
    macro_tagged = _tag_segments(
        macro_segments, "macro", namespaced=namespaced
    )
    micro_tagged = _tag_segments(
        micro_segments, "micro", namespaced=namespaced
    )

    fields = extraction.get("fields", {})
    compact_fields: dict[str, Any] = {}
    for key in _ALLOWED_FIELD_KEYS:
        item = fields.get(key) or {}
        status = item.get("status", "absent")
        compact_fields[key] = {
            "value": item.get("value"),
            "status": status,
            "evidence": [
                {
                    "segment_id": str(ev.get("segment_id", "")),
                    "quote": str(ev.get("quote", "")),
                }
                for ev in (item.get("evidence") or [])
            ],
        }
        # validation_msg is only useful when present; omit a null field rather
        # than repeating 15 empty keys in the prompt.
        if item.get("validation_msg") is not None:
            compact_fields[key]["validation_msg"] = item.get("validation_msg")
    extracted = {
        "has_block": bool(extraction.get("has_block", False)),
        "fields": compact_fields,
    }
    if extraction.get("schema_version") is not None:
        extracted["schema_version"] = extraction.get("schema_version")
    payload = {
        "diagnosis_segments": diagnosis_segments,
        "macro_segments": macro_tagged,
        "micro_segments": micro_tagged,
        "audited_extraction": extracted,
    }
    return (
        "Generate the summary report from the INPUT JSON below. Return JSON only.\n"
        "The INPUT JSON is not the answer: do not repeat or echo it.\n\n"
        + json.dumps(
            payload,
            ensure_ascii=False,
            # Compact serialization: same JSON semantics, fewer prompt tokens.
            separators=(",", ":"),
        )
        + "\n\nREMINDER: Return only JSON with title, sections, "
        "missing_information, and conflicts. Do not echo the input."
    )


__all__ = ["REPORT_SYSTEM", "report_user"]
