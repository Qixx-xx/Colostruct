"""Pass B: extraction of the fixed 15-field pathology structure."""
from __future__ import annotations

import re
from typing import Any

from .client import OllamaClient, LLMError
from .parsing import require_object
from .prompts import PASS_B_SYSTEM, pass_b_user
from ..pathology_schema import (
    PATHOLOGY_FIELD_KEYS,
    ColoStructExtraction,
)


def _source_texts(
    original_clean_segments: list[dict],
    corrected_segments: list[dict],
) -> dict[str, str]:
    """Map known segment IDs to source/corrected text for evidence repair."""
    texts: dict[str, str] = {}
    for segment in original_clean_segments:
        segment_id = str(segment.get("segment_id") or "").strip()
        if segment_id:
            texts[segment_id] = str(segment.get("text") or "")
    for segment in corrected_segments:
        segment_id = str(segment.get("segment_id") or "").strip()
        if segment_id:
            texts.setdefault(segment_id, "")
            corrected = segment.get("corrected_text")
            if isinstance(corrected, str) and corrected.strip():
                texts[segment_id] = corrected
    return texts


def _resolve_missing_segment_id(ev: dict[str, Any], texts: dict[str, str]) -> str | None:
    """Resolve a missing evidence segment_id only when the quote is unique.

    This is a deterministic repair of a shape omission, not a semantic
    correction: the quote must be verbatim in exactly one known segment.
    """
    quote = ev.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        return None
    matches = [sid for sid, text in texts.items() if quote in text]
    return matches[0] if len(matches) == 1 else None


def _split_type_grade(fields: dict[str, Any]) -> None:
    """Move an explicit grade phrase out of histological_tumour_type.

    The prompt already requires this boundary.  This deterministic repair only
    handles an explicit string overlap; it never invents a grade or evidence.
    """
    type_field = fields.get("histological_tumour_type") or {}
    grade_field = fields.get("histological_tumour_grade") or {}
    type_value = str(type_field.get("value") or "").strip()
    grade_value = str(grade_field.get("value") or "").strip()
    if not type_value:
        return
    candidates = [grade_value] if grade_value else []
    candidates += ["well differentiated", "moderately differentiated", "poorly differentiated", "moderately to poorly differentiated"]
    # Prefer the longest explicit phrase: "moderately to poorly differentiated"
    # must win over a shorter "poorly differentiated" grade value.
    candidates = sorted({p for p in candidates if p}, key=len, reverse=True)
    for phrase in candidates:
        if not phrase or phrase.casefold() not in type_value.casefold():
            continue
        remainder = type_value
        # Remove the phrase without claiming any other clinical fact.
        remainder = re.sub(re.escape(phrase), "", remainder, flags=re.I).strip(" ,;-")
        if not remainder:
            continue
        type_field["value"] = remainder
        if not grade_value or len(phrase) > len(grade_value):
            grade_field["value"] = phrase
            grade_field["evidence"] = list(type_field.get("evidence") or [])
            fields["histological_tumour_grade"] = grade_field
        fields["histological_tumour_type"] = type_field
        return


def run_pass_b(
    original_clean_segments: list[dict],
    corrected_segments: list[dict],
    client: OllamaClient,
) -> ColoStructExtraction:
    raw = require_object(
        client.generate_json(
            system=PASS_B_SYSTEM,
            user=pass_b_user(original_clean_segments, corrected_segments),
        ),
        "Pass B response",
    )
    fields = raw.get("fields")
    if not isinstance(fields, dict):
        raise LLMError("Pass B response must contain a 'fields' object.")

    # Ignore unknown keys, but fail if the model omits canonical keys. This
    # catches truncated model output before tolerant schema defaults hide it.
    missing = [key for key in PATHOLOGY_FIELD_KEYS if key not in fields]
    if missing:
        raise LLMError("Pass B omitted canonical fields: " + ", ".join(missing))

    clean_fields: dict[str, Any] = {}
    source_texts = _source_texts(original_clean_segments, corrected_segments)
    for key in PATHOLOGY_FIELD_KEYS:
        item = fields[key]
        if not isinstance(item, dict):
            raise LLMError(f"Pass B field {key!r} must be an object.")
        value = item.get("value")
        evidence = item.get("evidence", [])
        if value is not None and not isinstance(value, (str, int, float)):
            raise LLMError(f"Pass B field {key!r} value must be text, numeric, or null.")
        if not isinstance(evidence, list):
            raise LLMError(f"Pass B field {key!r} evidence must be a list.")
        clean_evidence: list[dict[str, Any]] = []
        for j, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                raise LLMError(f"Pass B field {key!r} evidence[{j}] must be an object.")
            # Reject timestamps rather than silently letting the model own them.
            if "start" in ev or "end" in ev:
                raise LLMError(f"Pass B field {key!r} evidence must not contain timestamps.")
            if not isinstance(ev.get("quote"), str) or not ev["quote"].strip():
                raise LLMError(f"Pass B field {key!r} evidence[{j}] needs a non-empty quote.")
            segment_id = ev.get("segment_id")
            if not isinstance(segment_id, (str, int)) or not str(segment_id).strip():
                repaired = _resolve_missing_segment_id(ev, source_texts)
                if repaired is None:
                    raise LLMError(f"Pass B field {key!r} evidence[{j}] needs segment_id.")
                ev = {**ev, "segment_id": repaired}
            clean_evidence.append(
                {"segment_id": str(ev["segment_id"]), "quote": ev["quote"]}
            )
        clean_fields[key] = {"value": value, "evidence": clean_evidence}

    _split_type_grade(clean_fields)
    return ColoStructExtraction(fields=clean_fields)
