# -*- coding: utf-8 -*-
"""Validate the A2 gold-standard JSON package before evaluation."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

try:  # direct script execution and package/test import both work
    from .export_gold import DECISIONS, STATUSES
except ImportError:  # pragma: no cover - script mode
    from export_gold import DECISIONS, STATUSES

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _require(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def validate_gold(gold_dir: Path, *, allow_pending: bool = False) -> list[str]:
    errors: list[str] = []
    manifest_path = gold_dir / "manifest.json"
    cases_dir = gold_dir / "cases"
    if not manifest_path.is_file():
        return [f"missing {manifest_path}"]
    if not cases_dir.is_dir():
        return [f"missing {cases_dir}"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"manifest is not valid JSON: {exc}"]

    _require(manifest.get("schema_version") == "1.0", "manifest schema_version must be 1.0", errors)
    manifest_cases = manifest.get("cases")
    _require(isinstance(manifest_cases, list) and bool(manifest_cases), "manifest.cases is empty", errors)
    if not isinstance(manifest_cases, list):
        return errors

    seen: set[str] = set()
    pending_total = 0
    for entry in manifest_cases:
        case_id = str(entry.get("case_id", ""))
        _require(bool(case_id), "manifest case without case_id", errors)
        _require(case_id not in seen, f"duplicate manifest case {case_id}", errors)
        seen.add(case_id)
        path = cases_dir / f"{case_id}.json"
        if not path.is_file():
            errors.append(f"{case_id}: missing case file {path}")
            continue
        try:
            case = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"{case_id}: invalid JSON: {exc}")
            continue

        _require(case.get("schema_version") == "1.0", f"{case_id}: schema_version must be 1.0", errors)
        _require(case.get("case_id") == case_id, f"{case_id}: case_id mismatch", errors)

        audio = case.get("audio") or {}
        sha = str(audio.get("sha256", ""))
        _require(bool(SHA256_RE.fullmatch(sha)), f"{case_id}: invalid audio sha256", errors)
        _require(sha == entry.get("audio_sha256"), f"{case_id}: manifest sha256 mismatch", errors)
        duration = audio.get("duration_seconds")
        _require(
            isinstance(duration, (int, float)) and float(duration) > 0,
            f"{case_id}: duration_seconds must be > 0",
            errors,
        )
        _require(
            audio.get("file_name") == entry.get("audio_file"),
            f"{case_id}: audio file name mismatch",
            errors,
        )

        models = case.get("models")
        _require(isinstance(models, dict) and bool(models), f"{case_id}: models is empty", errors)
        if not isinstance(models, dict):
            continue
        model_names = set(models)
        _require(
            set(entry.get("model_names") or []) == model_names,
            f"{case_id}: manifest model_names mismatch",
            errors,
        )
        for name, meta in models.items():
            _require(isinstance(meta, dict), f"{case_id}: model {name} metadata is not an object", errors)
            if isinstance(meta, dict):
                _require("timed" in meta, f"{case_id}: model {name} missing timed", errors)
                _require("role" in meta, f"{case_id}: model {name} missing role", errors)

        model_segments = case.get("model_segments")
        if model_segments is not None:
            _require(
                isinstance(model_segments, dict),
                f"{case_id}: model_segments must be an object",
                errors,
            )
            if isinstance(model_segments, dict):
                _require(
                    set(model_segments).issubset(model_names),
                    f"{case_id}: model_segments has unknown model",
                    errors,
                )
                for name, segments in model_segments.items():
                    _require(
                        isinstance(segments, list),
                        f"{case_id}: model_segments[{name}] must be a list",
                        errors,
                    )
                    if isinstance(segments, list):
                        for segment in segments:
                            try:
                                start = float(segment["start"])
                                end = float(segment["end"])
                            except (KeyError, TypeError, ValueError):
                                errors.append(f"{case_id}: bad model segment for {name}")
                                continue
                            _require(
                                end > start,
                                f"{case_id}: model segment for {name} has end <= start",
                                errors,
                            )

        segments = case.get("segments")
        if not isinstance(segments, list) or not segments:
            errors.append(f"{case_id}: segments is empty")
            continue
        _require(
            len(segments) == entry.get("segment_count"),
            f"{case_id}: manifest segment_count mismatch",
            errors,
        )

        previous_end = -1.0
        previous_start = -1.0
        pending_here = 0
        for index, segment in enumerate(segments):
            prefix = f"{case_id} segment {index}"
            _require(segment.get("index") == index, f"{prefix}: index mismatch", errors)
            try:
                start = float(segment["start"])
                end = float(segment["end"])
            except (KeyError, TypeError, ValueError):
                errors.append(f"{prefix}: invalid start/end")
                continue
            _require(start >= 0, f"{prefix}: start < 0", errors)
            _require(end > start, f"{prefix}: end <= start", errors)
            _require(
                end <= float(duration) + 0.05,
                f"{prefix}: end beyond duration",
                errors,
            )
            _require(
                start >= previous_start - 1e-6,
                f"{prefix}: starts before previous segment",
                errors,
            )
            _require(
                start >= previous_end - 1e-3,
                f"{prefix}: overlaps previous segment",
                errors,
            )
            previous_start = start
            previous_end = end

            status = segment.get("status")
            _require(status in STATUSES, f"{prefix}: unknown status {status!r}", errors)
            if status == "agree":
                _require(bool(str(segment.get("draft_text", "")).strip()), f"{prefix}: agree without draft_text", errors)

            candidates = segment.get("candidates")
            _require(isinstance(candidates, dict) and bool(candidates), f"{prefix}: candidates is empty", errors)
            reference_model = segment.get("reference_model")
            _require(
                reference_model in (candidates or {}),
                f"{prefix}: reference_model not in candidates",
                errors,
            )
            similarities = segment.get("similarities") or {}
            for name, value in similarities.items():
                _require(name in (candidates or {}), f"{prefix}: similarity for unknown model {name}", errors)
                _require(
                    isinstance(value, (int, float)) and 0.0 <= float(value) <= 1.0,
                    f"{prefix}: invalid similarity for {name}",
                    errors,
                )

            review = segment.get("review") or {}
            decision = review.get("decision")
            _require(decision in DECISIONS, f"{prefix}: invalid decision {decision!r}", errors)
            usable = segment.get("usable_for_metrics")
            _require(isinstance(usable, bool), f"{prefix}: usable_for_metrics must be bool", errors)
            if decision == "pending":
                pending_here += 1
                _require(usable is False, f"{prefix}: pending segment cannot be usable", errors)
            elif decision in {"accepted", "edited"}:
                final_text = review.get("final_text")
                _require(
                    isinstance(final_text, str) and bool(final_text.strip()),
                    f"{prefix}: {decision} requires final_text",
                    errors,
                )
                _require(usable is True, f"{prefix}: {decision} must be usable", errors)
            elif decision == "excluded":
                _require(usable is False, f"{prefix}: excluded segment cannot be usable", errors)

        pending_total += pending_here
        _require(
            pending_here == entry.get("pending_count"),
            f"{case_id}: manifest pending_count mismatch",
            errors,
        )
        case_review = case.get("review") or {}
        if not isinstance(case_review, dict):
            errors.append(f"{case_id}: top-level review must be an object")
            case_review = {}
        expected_status = "pending" if pending_here else "reviewed"
        _require(
            case_review.get("status") == expected_status,
            f"{case_id}: top-level review status should be {expected_status}",
            errors,
        )
        if not allow_pending and pending_here:
            errors.append(f"{case_id}: {pending_here} pending segment(s); finish review or pass --allow-pending")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate A2 gold JSON")
    parser.add_argument("--gold-dir", default="tests/data/gold_asr")
    parser.add_argument("--allow-pending", action="store_true")
    args = parser.parse_args(argv)

    errors = validate_gold(Path(args.gold_dir), allow_pending=args.allow_pending)
    if errors:
        print(f"[validate_gold] {len(errors)} error(s):", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"[validate_gold] OK: {args.gold_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
