# -*- coding: utf-8 -*-
"""Export a build_gold run into the A2 gold-standard JSON package.

Input: ``outputs/gold_build/transcripts.json`` (or another build_gold run).
Output: ``tests/data/gold_asr/manifest.json``, ``cases/<case_id>.json`` and a
``review_template.csv`` for human adjudication.

The exporter never invents final text.  Every segment starts as ``pending``;
``apply_gold_review.py`` merges the reviewer's CSV decisions back into the
case JSON.  Re-exporting preserves existing review decisions by segment
timestamps.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
AUDIO_EXTS = {".wav", ".mp3", ".wma", ".m4a", ".flac"}
STATUSES = {"agree", "majority", "disagree", "uncovered", "unverified"}
DECISIONS = {"pending", "accepted", "edited", "excluded"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def case_id_from_stem(stem: str) -> str:
    """``b2536800 diagnosis`` -> ``b2536800``; keep other names intact."""
    parts = stem.strip().split()
    return parts[0] if parts else stem.strip()


def find_audio(audio_dir: Path, stem: str) -> Path:
    matches = [
        path
        for path in audio_dir.iterdir()
        if path.is_file()
        and path.suffix.lower() in AUDIO_EXTS
        and path.stem.casefold() == stem.casefold()
    ]
    if not matches:
        raise FileNotFoundError(f"no audio file for transcript stem {stem!r} in {audio_dir}")
    if len(matches) > 1:
        raise RuntimeError(f"multiple audio files for {stem!r}: {matches}")
    return matches[0]


def blank_review() -> dict[str, Any]:
    return {
        "decision": "pending",
        "final_text": None,
        "reviewer": None,
        "reviewed_at": None,
        "notes": "",
    }


def normalise_review(value: Any) -> dict[str, Any]:
    review = blank_review()
    if isinstance(value, dict):
        decision = value.get("decision", "pending")
        review["decision"] = decision if decision in DECISIONS else "pending"
        final_text = value.get("final_text")
        review["final_text"] = final_text if isinstance(final_text, str) else None
        reviewer = value.get("reviewer")
        review["reviewer"] = reviewer if isinstance(reviewer, str) else None
        reviewed_at = value.get("reviewed_at")
        review["reviewed_at"] = reviewed_at if isinstance(reviewed_at, str) else None
        notes = value.get("notes")
        review["notes"] = notes if isinstance(notes, str) else ""
    return review


def _load_existing(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def export_gold(
    transcripts_path: Path,
    audio_dir: Path,
    out_dir: Path,
    *,
    language: str = "en",
    preserve: bool = True,
    reviewer: str | None = None,
    refresh_template: bool = False,
) -> dict[str, Any]:
    data = json.loads(transcripts_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError("transcripts JSON must be a non-empty object")

    cases_dir = out_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    manifest_cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    manifest_models: dict[str, dict[str, Any]] = {}

    for stem, item in sorted(data.items()):
        case_id = case_id_from_stem(stem)
        if case_id in seen:
            raise ValueError(f"duplicate case id {case_id!r}")
        seen.add(case_id)

        audio_path = find_audio(audio_dir, stem)
        windows = list(item.get("windows") or [])
        models = item.get("models") or {}
        reference_model = None
        if windows:
            reference_model = next(iter(windows[0].get("versions") or {}), None)
        if reference_model is None:
            reference_model = next(iter(models), None)

        existing = _load_existing(cases_dir / f"{case_id}.json") if preserve else None
        existing_by_key: dict[tuple[float, float], dict[str, Any]] = {}
        existing_by_index: dict[int, dict[str, Any]] = {}
        existing_top_review: dict[str, Any] | None = None
        expected_terms: list[str] = []
        if existing:
            for index, segment in enumerate(existing.get("segments") or []):
                try:
                    key = (round(float(segment["start"]), 3), round(float(segment["end"]), 3))
                    existing_by_key[key] = segment
                except (KeyError, TypeError, ValueError):
                    pass
                existing_by_index[index] = segment
            top_review = existing.get("review")
            if isinstance(top_review, dict) and top_review.get("status") in {"pending", "reviewed"}:
                existing_top_review = top_review
            if isinstance(existing.get("expected_terms"), list):
                expected_terms = [str(term) for term in existing["expected_terms"]]

        case_models: dict[str, dict[str, Any]] = {}
        model_segments: dict[str, list[dict[str, Any]]] = {}
        for name, model in models.items():
            role = "candidate"
            if name == reference_model:
                role = "alignment_reference"
            elif name == "whisper-large-v3":
                role = "consensus_text"
            case_models[name] = {
                "timed": bool(model.get("timed", True)),
                "error": model.get("error"),
                "role": role,
            }
            model_segments[name] = [
                {
                    "start": round(float(segment.get("start", 0.0)), 3),
                    "end": round(float(segment.get("end", 0.0)), 3),
                    "text": str(segment.get("text", "")),
                }
                for segment in (model.get("segments") or [])
            ]
            manifest_models.setdefault(
                name,
                {
                    "timed": bool(model.get("timed", True)),
                    "role": role,
                },
            )

        segments: list[dict[str, Any]] = []
        previous_end = -1.0
        for source_index, window in enumerate(windows):
            start = round(float(window.get("start", 0.0)), 3)
            end = round(float(window.get("end", 0.0)), 3)
            status = str(window.get("status", "unverified"))
            if status not in STATUSES:
                raise ValueError(f"{case_id} segment {source_index}: unknown status {status!r}")

            # `uncovered` windows are auxiliary hints and can overlap the
            # reference window. Keep the gold timeline non-overlapping so
            # metrics never double-count the same audio.
            if start < previous_end - 1e-3:
                if status == "uncovered":
                    continue
                start = round(previous_end, 3)
                if end <= start:
                    continue

            previous = existing_by_key.get((start, end)) or existing_by_index.get(source_index)
            if previous:
                review = normalise_review(previous.get("review"))
                usable = bool(previous.get("usable_for_metrics", False))
            else:
                review = blank_review()
                review["reviewer"] = reviewer
                usable = False

            versions = {
                str(name): str(text)
                for name, text in (window.get("versions") or {}).items()
            }
            sims = {
                str(name): float(value)
                for name, value in (window.get("sims") or {}).items()
                if isinstance(value, (int, float))
            }
            window_reference_model = next(iter(versions), reference_model)

            segments.append(
                {
                    "index": len(segments),
                    "start": start,
                    "end": end,
                    "status": status,
                    "agreement": str(window.get("agreement", "")),
                    "reference_model": window_reference_model,
                    "reference_text": versions.get(window_reference_model or "", ""),
                    "draft_text": str(window.get("consensus", "") or ""),
                    "candidates": versions,
                    "similarities": sims,
                    "review": review,
                    "usable_for_metrics": usable,
                }
            )
            previous_end = end

        case_doc = {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "source_stem": stem,
            "audio": {
                "file_name": audio_path.name,
                "sha256": sha256_file(audio_path),
                "duration_seconds": round(float(item.get("duration", 0.0)), 3),
                "language": language,
            },
            "models": case_models,
            "model_segments": model_segments,
            "expected_terms": expected_terms,
            "segments": segments,
            "review": existing_top_review
            if existing_top_review
            else {
                "status": "pending",
                "reviewer": reviewer,
                "reviewed_at": None,
            },
        }
        pending_here = sum(
            1 for segment in segments if segment["review"]["decision"] == "pending"
        )
        case_doc["review"]["status"] = "pending" if pending_here else "reviewed"

        (cases_dir / f"{case_id}.json").write_text(
            json.dumps(case_doc, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        pending = sum(1 for segment in segments if segment["review"]["decision"] == "pending")
        manifest_cases.append(
            {
                "case_id": case_id,
                "audio_file": audio_path.name,
                "audio_sha256": case_doc["audio"]["sha256"],
                "duration_seconds": case_doc["audio"]["duration_seconds"],
                "segment_count": len(segments),
                "pending_count": pending,
                "model_names": list(case_models),
            }
        )

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "transcripts": str(transcripts_path),
            "audio_dir": str(audio_dir),
            "language": language,
        },
        "models": manifest_models,
        "cases": sorted(manifest_cases, key=lambda case: case["case_id"]),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    template_path = out_dir / "review_template.csv"
    if refresh_template or not template_path.exists():
        _write_review_template(cases_dir, template_path)
    return manifest

def _write_review_template(cases_dir: Path, path: Path) -> None:
    fieldnames = [
        "case_id",
        "index",
        "start",
        "end",
        "status",
        "agreement",
        "reference_text",
        "draft_text",
        "decision",
        "final_text",
        "notes",
        "reviewer",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for case_path in sorted(cases_dir.glob("*.json")):
            case = json.loads(case_path.read_text(encoding="utf-8"))
            for segment in case.get("segments") or []:
                review = segment.get("review") or {}
                writer.writerow(
                    {
                        "case_id": case["case_id"],
                        "index": segment.get("index"),
                        "start": segment.get("start"),
                        "end": segment.get("end"),
                        "status": segment.get("status"),
                        "agreement": segment.get("agreement", ""),
                        "reference_text": segment.get("reference_text", ""),
                        "draft_text": segment.get("draft_text", ""),
                        "decision": review.get("decision", "pending"),
                        "final_text": review.get("final_text") or "",
                        "notes": review.get("notes") or "",
                        "reviewer": review.get("reviewer") or "",
                    }
                )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export build_gold output to A2 gold JSON")
    parser.add_argument("--transcripts", default="outputs/gold_build/transcripts.json")
    parser.add_argument("--audio-dir", required=True)
    parser.add_argument("--out-dir", default="tests/data/gold_asr")
    parser.add_argument("--language", default="en")
    parser.add_argument("--reviewer", default=None)
    parser.add_argument("--no-preserve", action="store_true")
    parser.add_argument(
        "--refresh-template",
        action="store_true",
        help="overwrite review_template.csv (default: keep an existing filled template)",
    )
    args = parser.parse_args(argv)

    manifest = export_gold(
        Path(args.transcripts),
        Path(args.audio_dir),
        Path(args.out_dir),
        language=args.language,
        preserve=not args.no_preserve,
        reviewer=args.reviewer,
        refresh_template=args.refresh_template,
    )
    total = sum(case["segment_count"] for case in manifest["cases"])
    pending = sum(case["pending_count"] for case in manifest["cases"])
    print(
        f"[export_gold] {len(manifest['cases'])} cases, {total} segments, "
        f"{pending} pending -> {args.out_dir}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"[export_gold] ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
