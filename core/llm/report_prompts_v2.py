"""Prompts for the v2 report structure (structured diagnosis + narratives)."""
from __future__ import annotations

import json
from typing import Any

REPORT_V2_SYSTEM = r"""
You are the ColoStruct Report Generation stage (schema v2).

The 15 audited diagnostic fields are assembled by deterministic code before
and after your response. You must NOT regenerate, change, or output field
values. Your job is to organize the supplied evidence into professional
narrative components.

Input:
1. DIAGNOSIS SEGMENTS: primary source for audited structured fields.
2. MACRO SEGMENTS: macroscopic source, when supplied.
3. MICRO SEGMENTS: microscopic source, when supplied.
4. AUDITED EXTRACTION: 15 fields with value, status, evidence, validation_msg.
5. Missing information and known conflicts may be supplied.

MANDATORY RULES
- Use only facts supported by the supplied segments or a POPULATED field whose
  evidence is present.
- "absent" means NOT MENTIONED in the Structured Diagnosis extraction. It
  does NOT mean that every Macro/Micro source is silent. A Macro/Micro source
  may describe a source-supported fact while the structured field remains
  absent. Do not change the structured status, and do not turn a source-only
  fact into a Structured Diagnosis field.
- "flagged" is uncertain/conflicting. Preserve uncertainty in the narrative;
  never state it as a confirmed fact. Do not change the structured status.
- Do not infer stage, grade, diagnosis, procedure, margin, node status, or
  treatment beyond the supplied evidence.
- Do not add dates, names, measurements, positions, or medications not present.
- Keep measurement objects distinct: specimen dimensions, tumour dimensions,
  distance to margin, lymph-node size, and other structure sizes are different
  objects. Never re-label one as another. If the object is unclear, preserve
  uncertainty rather than guessing.
- Missing information remains missing.
- Never silently resolve a source conflict.
- Never turn uncertain ASR wording into a confident medical term. If a word is
  unclear, preserve the uncertainty instead of guessing.
- Do not copy raw transcript wholesale. Summarize, merge repetitive speech, and
  preserve all meaningful measurements, sites, counts, directions, distances,
  tissue features, negations, and qualifiers.
- Do not output a field-by-field checklist as narrative. Structured diagnosis
  is already handled by code.

MEASUREMENT COMPLETENESS
- For Macroscopic Findings, preserve every explicit measurement from the Macro
  source with its measurement object and unit. Do not silently drop a secondary
  specimen dimension just to shorten the summary.
- Keep these objects distinct and explicit:
  specimen length; specimen transverse dimension; tumour longitudinal and
  transverse dimensions; distance from tumour to proximal/distal margin.
- If the source gives multiple specimen dimensions (for example length and
  transverse), include all explicit dimensions. If the object is unclear,
  preserve the number with an uncertainty note instead of assigning it.
- For Microscopic Findings, preserve the exact lymph-node denominator and the
  metastatic numerator (for example "2 of 16"), plus key positive/negative
  findings.
- For Integrated Diagnosis, integrate key source-supported Macro measurements
  and Micro counts when they are present, even if the corresponding Structured
  Diagnosis field is ABSENT. Do not upgrade the structured field; cite the
  source. Do not invent a count that is not in the source.

COMPONENTS
- macroscopic_findings: summarize macro source. Include specimen/type, site,
  dimensions, cut surface, relation to margins/serosa, nodes/mesentery if
  present. Preserve numbers and direction. Required when macro source exists.
- microscopic_findings: summarize micro source. Include histology type, grade,
  architecture/cytology, invasion depth, vascular/neural invasion, margins,
  nodes if present. Required when micro source exists.
- integrated_diagnosis: synthesize audited fields with macro/micro background.
  Do not repeat full field list or full macro/micro text. State only supported
  conclusions and limitations. If evidence is insufficient, say so.
- case_summary: optional one-paragraph context; omit it (null) if it adds no
  independent value. Do not repeat the field list or macro/micro.
- conflicts: short strings; keep source conflicts; empty list if none known.

STYLE / BUDGET (soft; facts take precedence)
- macroscopic_findings: 120-200 words
- microscopic_findings: 100-170 words
- integrated_diagnosis: 40-90 words
- case_summary: 35-70 words, optional

OUTPUT
Return JSON only. Allowed top-level keys:
"title", "macroscopic_findings", "microscopic_findings",
"integrated_diagnosis", "case_summary", "conflicts".
Use exactly this shape:
{
  "title": "short report title",
  "macroscopic_findings": {
    "body": "...",
    "source_segment_ids": ["macro:seg-001"],
    "uncertainty": null
  },
  "microscopic_findings": {
    "body": "...",
    "source_segment_ids": ["micro:seg-001"],
    "uncertainty": null
  },
  "integrated_diagnosis": {
    "body": "...",
    "source_segment_ids": ["diagnosis:seg-001"],
    "uncertainty": null
  },
  "case_summary": null,
  "conflicts": []
}

- Every source_segment_ids entry must be an exact existing namespaced ID.
- Do NOT output field_keys. Source-only observations are identified by
  source_segment_ids, not by structured field references.
- Do not include a "sections" array, raw input, structured diagnosis, evidence
  arrays, or any key not shown above.
- Do not output anything outside the JSON object.
"""


def _tag(segments: list[dict[str, Any]], source: str, *, namespaced: bool) -> list[dict[str, str]]:
    tagged: list[dict[str, str]] = []
    for segment in segments:
        sid = str(segment.get("segment_id", "")).strip()
        text = str(segment.get("text", "")).strip()
        if not sid or not text:
            continue
        tagged.append(
            {
                "segment_id": f"{source}:{sid}" if namespaced else sid,
                "text": text,
            }
        )
    return tagged


def _fields(extraction: dict[str, Any]) -> dict[str, Any]:
    from ..pathology_schema import PATHOLOGY_FIELD_KEYS

    raw = extraction.get("fields", {}) if isinstance(extraction, dict) else {}
    out: dict[str, Any] = {}
    for key in PATHOLOGY_FIELD_KEYS:
        item = raw.get(key) or {}
        entry = {
            "value": item.get("value"),
            "status": item.get("status", "absent"),
            "evidence": [
                {
                    "segment_id": str(ev.get("segment_id", "")),
                    "quote": str(ev.get("quote", "")),
                }
                for ev in (item.get("evidence") or [])
            ],
        }
        if item.get("validation_msg") is not None:
            entry["validation_msg"] = item.get("validation_msg")
        out[key] = entry
    return out


def report_v2_user(
    clean_segments: list[dict[str, Any]],
    extraction: dict[str, Any],
    *,
    macro_segments: list[dict[str, Any]] | None = None,
    micro_segments: list[dict[str, Any]] | None = None,
    namespaced: bool | None = None,
) -> str:
    macro_segments = macro_segments or []
    micro_segments = micro_segments or []
    if namespaced is None:
        namespaced = bool(macro_segments or micro_segments)
    payload = {
        "diagnosis_segments": _tag(clean_segments, "diagnosis", namespaced=namespaced),
        "macro_segments": _tag(macro_segments, "macro", namespaced=namespaced),
        "micro_segments": _tag(micro_segments, "micro", namespaced=namespaced),
        "audited_extraction": {"fields": _fields(extraction)},
    }
    return (
        "Generate the v2 report components from the INPUT JSON. Return JSON only.\n"
        "Do not repeat or echo the INPUT JSON.\n\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + "\n\nREMINDER: output only title, macroscopic_findings, "
        "microscopic_findings, integrated_diagnosis, case_summary, conflicts."
    )
