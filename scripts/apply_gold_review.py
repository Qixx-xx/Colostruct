# -*- coding: utf-8 -*-
"""Apply a filled ``review_template.csv`` back into the A2 gold JSON files."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from .export_gold import DECISIONS
except ImportError:  # pragma: no cover - script mode
    from export_gold import DECISIONS


def apply_review(
    gold_dir: Path,
    csv_path: Path,
    *,
    reviewer: str | None = None,
    require_complete: bool = False,
) -> dict[str, int]:
    if not csv_path.is_file():
        raise FileNotFoundError(f"missing review CSV: {csv_path}")
    manifest_path = gold_dir / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.is_file()
        else {"cases": []}
    )
    cases: dict[str, dict[str, Any]] = {}
    for path in sorted((gold_dir / "cases").glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        cases[case["case_id"]] = case

    counts = {"accepted": 0, "edited": 0, "excluded": 0, "pending": 0, "skipped": 0}
    touched: set[str] = set()
    now = datetime.now(timezone.utc).isoformat()

    with csv_path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for line_no, row in enumerate(reader, start=2):
            decision = (row.get("decision") or "").strip().lower()
            if not decision:
                counts["skipped"] += 1
                continue
            if decision not in DECISIONS:
                raise ValueError(f"line {line_no}: invalid decision {decision!r}")
            case_id = (row.get("case_id") or "").strip()
            if case_id not in cases:
                raise ValueError(f"line {line_no}: unknown case_id {case_id!r}")
            try:
                index = int(row.get("index") or "")
            except ValueError as exc:
                raise ValueError(f"line {line_no}: invalid index") from exc

            case = cases[case_id]
            segments = case.get("segments") or []
            if index < 0 or index >= len(segments):
                raise ValueError(f"line {line_no}: index {index} out of range for {case_id}")
            segment = segments[index]

            if row.get("start") not in (None, ""):
                if abs(float(row["start"]) - float(segment["start"])) > 1e-3:
                    raise ValueError(f"line {line_no}: start does not match segment")
            if row.get("end") not in (None, ""):
                if abs(float(row["end"]) - float(segment["end"])) > 1e-3:
                    raise ValueError(f"line {line_no}: end does not match segment")

            final_text = (row.get("final_text") or "").strip()
            if decision == "accepted" and not final_text:
                final_text = str(segment.get("draft_text", "")).strip()
            if decision in {"accepted", "edited"} and not final_text:
                raise ValueError(f"line {line_no}: {decision} needs final_text")
            if decision == "edited" and not (row.get("final_text") or "").strip():
                raise ValueError(f"line {line_no}: edited needs an explicit final_text")
            if decision == "excluded":
                final_text = ""

            row_reviewer = (row.get("reviewer") or "").strip() or reviewer
            segment["review"] = {
                "decision": decision,
                "final_text": final_text if decision in {"accepted", "edited"} else None,
                "reviewer": row_reviewer,
                "reviewed_at": now if decision != "pending" else None,
                "notes": (row.get("notes") or "").strip(),
            }
            segment["usable_for_metrics"] = decision in {"accepted", "edited"} and bool(final_text)
            counts[decision] += 1
            touched.add(case_id)

    for case_id, case in cases.items():
        segments = case.get("segments") or []
        pending = sum(
            1 for segment in segments if segment.get("review", {}).get("decision") == "pending"
        )
        if case_id in touched:
            reviewer_values = [
                segment.get("review", {}).get("reviewer")
                for segment in segments
                if segment.get("review", {}).get("reviewer")
            ]
            case["review"] = {
                "status": "pending" if pending else "reviewed",
                "reviewer": reviewer_values[-1] if reviewer_values else reviewer,
                "reviewed_at": None if pending else now,
            }
        (gold_dir / "cases" / f"{case_id}.json").write_text(
            json.dumps(case, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    total_pending = 0
    for entry in manifest.get("cases", []):
        case = cases.get(entry["case_id"])
        if case is None:
            continue
        pending = sum(
            1
            for segment in case.get("segments") or []
            if segment.get("review", {}).get("decision") == "pending"
        )
        entry["pending_count"] = pending
        total_pending += pending
    manifest["review_updated_at"] = now
    if manifest_path.is_file():
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if require_complete and total_pending:
        raise ValueError(f"{total_pending} segment(s) still pending")
    counts["pending_total"] = total_pending
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply review CSV to A2 gold JSON")
    parser.add_argument("--gold-dir", default="tests/data/gold_asr")
    parser.add_argument("--csv", default=None)
    parser.add_argument("--reviewer", default=None)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)

    gold_dir = Path(args.gold_dir)
    csv_path = Path(args.csv) if args.csv else gold_dir / "review_template.csv"
    try:
        counts = apply_review(
            gold_dir,
            csv_path,
            reviewer=args.reviewer,
            require_complete=args.require_complete,
        )
    except (OSError, ValueError) as exc:
        print(f"[apply_gold_review] ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        "[apply_gold_review] "
        f"accepted={counts['accepted']} edited={counts['edited']} "
        f"excluded={counts['excluded']} pending={counts['pending_total']} "
        f"skipped={counts['skipped']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
