# -*- coding: utf-8 -*-
"""Evaluate ASR output against the A2 gold package.

Metrics
-------
CER  character error rate on normalised text (lower is better).
MER  mixed error rate: English words + individual CJK characters + numbers.
Term term/keyword recall on the lexicon terms present in the gold reference.

Only segments with a reviewed ``final_text`` are used by default.  Pass
``--allow-draft`` to use the ``draft_text`` of ``agree`` segments while the
human review is still in progress; such numbers are explicitly marked
provisional in the report.

When the gold case contains ``model_segments`` (the raw per-model transcript),
A3 selects each model segment once if it overlaps a usable gold window. This
avoids counting a long segment in two adjacent windows. Older packages without
``model_segments`` fall back to per-window ``candidates``.

The gold JSON is produced by ``scripts/export_gold.py`` and filled by
``scripts/apply_gold_review.py``.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

TOKEN_RE = re.compile(r"[a-z]+(?:'[a-z]+)?|[\u3400-\u9fff]|\d+(?:\.\d+)?")
PUNCT_RE = re.compile(r"[^\w\u3400-\u9fff.]+", re.UNICODE)
SPACE_RE = re.compile(r"\s+")
ASCII_WORD_RE = re.compile(r"^[a-z0-9 ]+$")


def normalise(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    value = PUNCT_RE.sub(" ", value)
    value = value.replace("_", " ")
    return SPACE_RE.sub(" ", value).strip()


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(normalise(text))


def edit_distance(reference: Iterable[Any], hypothesis: Iterable[Any]) -> int:
    left = list(reference)
    right = list(hypothesis)
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for i, ref_item in enumerate(left, start=1):
        current = [i]
        for j, hyp_item in enumerate(right, start=1):
            cost = 0 if ref_item == hyp_item else 1
            current.append(
                min(
                    previous[j] + 1,  # delete
                    current[j - 1] + 1,  # insert
                    previous[j - 1] + cost,  # substitute
                )
            )
        previous = current
    return previous[-1]


def cer(reference: str, hypothesis: str) -> float | None:
    ref = normalise(reference)
    hyp = normalise(hypothesis)
    if not ref:
        return None
    return edit_distance(ref, hyp) / len(ref)


def mer(reference: str, hypothesis: str) -> float | None:
    ref_tokens = tokenize(reference)
    hyp_tokens = tokenize(hypothesis)
    if not ref_tokens:
        return None
    return edit_distance(ref_tokens, hyp_tokens) / len(ref_tokens)


def contains_term(text: str, term: str, *, min_chars: int = 1) -> bool:
    needle = normalise(term)
    if len(needle.replace(" ", "")) < min_chars:
        return False
    haystack = normalise(text)
    if not needle or not haystack:
        return False
    if ASCII_WORD_RE.fullmatch(needle):
        pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
        return re.search(pattern, haystack) is not None
    return needle in haystack


def load_lexicon(path: Path, category: str | None = None) -> list[dict[str, Any]]:
    """Load term rows from a CSV with Chinese/English/Cantonese variant columns.

    ``category`` filters the ``分类`` column, e.g. ``结直肠病理`` for the A1
    pathology subset of HOTWORDS.csv.
    """
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("lexicon has no header")
        variant_columns = [
            name
            for name in reader.fieldnames
            if name
            in {
                "中文标准名",
                "英文",
                "粤语口语表达",
                "同义词/变体",
                "同义词",
                "变体",
                "term",
                "terms",
                "variant",
                "variants",
            }
        ]
        if not variant_columns:
            raise ValueError(
                "lexicon needs one of: 中文标准名/英文/粤语口语表达/同义词/变体/term"
            )
        rows: list[dict[str, Any]] = []
        for row in reader:
            if category and (row.get("分类") or "").strip() != category:
                continue
            variants: list[str] = []
            for column in variant_columns:
                value = (row.get(column) or "").strip()
                if not value or value in {"—", "-", "–"}:
                    continue
                for part in re.split(r"[/／,，;；|]", value):
                    part = part.strip()
                    if part and part not in {"—", "-", "–"}:
                        variants.append(part)
            if not variants:
                continue
            key = (
                (row.get("中文标准名") or "").strip()
                or (row.get("英文") or "").strip()
                or variants[0]
            )
            rows.append({"key": key, "variants": list(dict.fromkeys(variants))})
    return rows


def load_cases(gold_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest_path = gold_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"missing {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = []
    for entry in manifest.get("cases", []):
        path = gold_dir / "cases" / f"{entry['case_id']}.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing case file {path}")
        cases.append(json.loads(path.read_text(encoding="utf-8")))
    return manifest, cases


def load_predictions(path: Path) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Load a build_gold transcripts.json as {case_id: {model: segments}}."""
    data = json.loads(path.read_text(encoding="utf-8"))
    predictions: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for stem, item in data.items():
        case_id = str(stem).split()[0]
        models = predictions.setdefault(case_id, {})
        for name, model in (item.get("models") or {}).items():
            if model.get("error"):
                continue
            models[name] = [
                {
                    "start": float(segment.get("start", 0.0)),
                    "end": float(segment.get("end", 0.0)),
                    "text": str(segment.get("text", "")),
                }
                for segment in (model.get("segments") or [])
            ]
    return predictions


def _segment_reference(segment: dict[str, Any], allow_draft: bool) -> str | None:
    review = segment.get("review") or {}
    decision = review.get("decision")
    final_text = review.get("final_text")
    if decision in {"accepted", "edited"} and isinstance(final_text, str) and final_text.strip():
        return final_text
    if allow_draft and segment.get("status") == "agree":
        draft = segment.get("draft_text")
        if isinstance(draft, str) and draft.strip():
            return draft
    return None


def _usable_segments(case: dict[str, Any], allow_draft: bool) -> list[dict[str, Any]]:
    return [
        segment
        for segment in case.get("segments") or []
        if _segment_reference(segment, allow_draft) is not None
    ]


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _hypothesis_from_segments(
    raw_segments: list[dict[str, Any]], usable: list[dict[str, Any]]
) -> tuple[str, str]:
    intervals = [
        (float(segment["start"]), float(segment["end"]))
        for segment in usable
    ]
    selected: list[dict[str, Any]] = []
    seen: set[tuple[float, float, str]] = set()
    for segment in raw_segments:
        try:
            start = float(segment["start"])
            end = float(segment["end"])
        except (KeyError, TypeError, ValueError):
            continue
        text = str(segment.get("text", ""))
        if not text.strip():
            continue
        if not any(_overlap(start, end, a, b) > 1e-6 for a, b in intervals):
            continue
        key = (round(start, 3), round(end, 3), text)
        if key in seen:
            continue
        seen.add(key)
        selected.append({"start": start, "end": end, "text": text})
    if not selected:
        return "", "model_segments"
    selected.sort(key=lambda item: (item["start"], item["end"]))
    return " ".join(item["text"].strip() for item in selected), "model_segments"


def _model_hypothesis(
    case: dict[str, Any], model: str, usable: list[dict[str, Any]]
) -> tuple[str, str]:
    """Return (hypothesis text, source).

    Prefer the model's raw segments and select each segment once if it overlaps
    a usable gold window. This avoids counting the same long Whisper segment in
    two adjacent windows. Fall back to per-window candidates for older gold
    packages that have no ``model_segments``.
    """
    raw_segments = (case.get("model_segments") or {}).get(model)
    if isinstance(raw_segments, list) and raw_segments:
        text, source = _hypothesis_from_segments(raw_segments, usable)
        if text:
            return text, source

    parts: list[str] = []
    for segment in usable:
        candidate = (segment.get("candidates") or {}).get(model)
        if candidate is not None:
            parts.append(str(candidate))
    return " ".join(parts), "window_candidates"


def _case_term_terms(
    case: dict[str, Any],
    reference_text: str,
    lexicon: list[dict[str, Any]] | None,
    min_term_chars: int,
) -> list[tuple[str, list[str]]]:
    """Return (term key, variants) considered present in the reference text."""
    expected = [
        str(term)
        for term in (case.get("expected_terms") or [])
        if str(term).strip()
    ]
    if expected:
        return [(term, [term]) for term in expected]

    terms: list[tuple[str, list[str]]] = []
    for row in lexicon or []:
        variants = [variant for variant in row["variants"] if len(normalise(variant)) >= min_term_chars]
        if not variants:
            continue
        if any(contains_term(reference_text, variant, min_chars=min_term_chars) for variant in variants):
            terms.append((row["key"], variants))
    return terms


def evaluate_gold(
    gold_dir: Path,
    *,
    models: list[str] | None = None,
    allow_draft: bool = False,
    lexicon: list[dict[str, Any]] | None = None,
    min_term_chars: int = 1,
    predictions: dict[str, dict[str, list[dict[str, Any]]]] | None = None,
    common_cases: bool = False,
) -> dict[str, Any]:
    manifest, cases = load_cases(gold_dir)
    prediction_models = {
        name
        for case_models in (predictions or {}).values()
        for name in case_models
    }
    gold_models = {
        name
        for case in cases
        for name in (case.get("models") or {})
    }
    if models:
        selected = [model for model in models if model]
    else:
        selected = sorted(gold_models | prediction_models)
    if not selected:
        raise ValueError("no models found in gold cases")

    per_case: list[dict[str, Any]] = []
    aggregates: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "cases": 0,
            "ref_chars": 0,
            "edit_chars": 0,
            "ref_tokens": 0,
            "edit_tokens": 0,
            "expected_terms": 0,
            "hit_terms": 0,
        }
    )

    for case in cases:
        case_id = case["case_id"]
        usable = _usable_segments(case, allow_draft)
        if not usable:
            continue
        ref_text = " ".join(
            _segment_reference(segment, allow_draft) or "" for segment in usable
        )
        predicted_for_case = (predictions or {}).get(case_id, {})
        for model in selected:
            if model not in (case.get("models") or {}) and model not in predicted_for_case:
                continue
            if model in predicted_for_case:
                hyp_text, hypothesis_source = _hypothesis_from_segments(
                    predicted_for_case[model], usable
                )
            else:
                hyp_text, hypothesis_source = _model_hypothesis(case, model, usable)
            if not hyp_text.strip():
                continue

            ref_norm = normalise(ref_text)
            hyp_norm = normalise(hyp_text)
            ref_tokens = tokenize(ref_text)
            hyp_tokens = tokenize(hyp_text)
            char_edits = edit_distance(ref_norm, hyp_norm)
            token_edits = edit_distance(ref_tokens, hyp_tokens)
            case_cer = char_edits / len(ref_norm) if ref_norm else None
            case_mer = token_edits / len(ref_tokens) if ref_tokens else None

            term_rows = _case_term_terms(
                case, ref_text, lexicon, min_term_chars
            )
            expected_terms = len(term_rows)
            hit_terms = sum(
                1
                for _, variants in term_rows
                if any(contains_term(hyp_text, variant, min_chars=min_term_chars) for variant in variants)
            )
            term_hit = hit_terms / expected_terms if expected_terms else None

            row = {
                "case_id": case_id,
                "model": model,
                "segments": len(usable),
                "hypothesis_source": hypothesis_source,
                "ref_chars": len(ref_norm),
                "char_edits": char_edits,
                "cer": case_cer,
                "ref_tokens": len(ref_tokens),
                "token_edits": token_edits,
                "mer": case_mer,
                "expected_terms": expected_terms,
                "hit_terms": hit_terms,
                "term_hit": term_hit,
            }
            per_case.append(row)

            aggregate = aggregates[model]
            aggregate["cases"] += 1
            aggregate["ref_chars"] += len(ref_norm)
            aggregate["edit_chars"] += char_edits
            aggregate["ref_tokens"] += len(ref_tokens)
            aggregate["edit_tokens"] += token_edits
            aggregate["expected_terms"] += expected_terms
            aggregate["hit_terms"] += hit_terms

    summary: dict[str, Any] = {}
    common_ids: list[str] = []
    if common_cases and per_case:
        cases_by_model: dict[str, set[str]] = defaultdict(set)
        for row in per_case:
            cases_by_model[row["model"]].add(row["case_id"])
        if len(cases_by_model) > 1:
            common = set.intersection(*cases_by_model.values())
            common_ids = sorted(common)
            per_case = [
                row for row in per_case if row["case_id"] in common
            ]
            aggregates = defaultdict(
                lambda: {
                    "cases": 0,
                    "ref_chars": 0,
                    "edit_chars": 0,
                    "ref_tokens": 0,
                    "edit_tokens": 0,
                    "expected_terms": 0,
                    "hit_terms": 0,
                }
            )
            for row in per_case:
                aggregate = aggregates[row["model"]]
                aggregate["cases"] += 1
                aggregate["ref_chars"] += row["ref_chars"]
                aggregate["edit_chars"] += row["char_edits"]
                aggregate["ref_tokens"] += row["ref_tokens"]
                aggregate["edit_tokens"] += row["token_edits"]
                aggregate["expected_terms"] += row["expected_terms"]
                aggregate["hit_terms"] += row["hit_terms"]

    for model, aggregate in aggregates.items():
        ref_chars = aggregate["ref_chars"]
        ref_tokens = aggregate["ref_tokens"]
        summary[model] = {
            "cases": aggregate["cases"],
            "ref_chars": ref_chars,
            "char_edits": aggregate["edit_chars"],
            "cer": aggregate["edit_chars"] / ref_chars if ref_chars else None,
            "ref_tokens": ref_tokens,
            "token_edits": aggregate["edit_tokens"],
            "mer": aggregate["edit_tokens"] / ref_tokens if ref_tokens else None,
            "expected_terms": aggregate["expected_terms"],
            "hit_terms": aggregate["hit_terms"],
            "term_hit": (
                aggregate["hit_terms"] / aggregate["expected_terms"]
                if aggregate["expected_terms"]
                else None
            ),
        }

    if not per_case:
        raise ValueError(
            "no usable gold segments; finish review or pass --allow-draft"
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "gold_dir": str(gold_dir),
        "mode": "draft-agree" if allow_draft else "reviewed-only",
        "models": selected,
        "prediction_models": sorted(prediction_models),
        "common_cases": common_ids,
        "common_case_count": len(common_ids) if common_cases else None,
        "summary": summary,
        "per_case": per_case,
        "manifest_generated_at": manifest.get("generated_at"),
    }


def write_reports(result: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    rows = result["per_case"]
    with (out_dir / "metrics.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        fieldnames = [
            "case_id",
            "model",
            "segments",
            "hypothesis_source",
            "ref_chars",
            "char_edits",
            "cer",
            "ref_tokens",
            "token_edits",
            "mer",
            "expected_terms",
            "hit_terms",
            "term_hit",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    def fmt(value: Any, digits: int = 4) -> str:
        if value is None:
            return "—"
        if isinstance(value, float):
            return f"{value:.{digits}f}"
        return str(value)

    lines = [
        "# ASR 评测报告",
        "",
        f"- 生成时间：{result['generated_at']}",
        f"- 金标目录：`{result['gold_dir']}`",
        f"- 统计模式：`{result['mode']}`",
        "",
    ]
    if result.get("predictions_path"):
        lines += [f"- 预测来源：`{result['predictions_path']}`", ""]
    if result.get("common_case_count") is not None:
        lines += [
            f"- 共同 case：**{result['common_case_count']}** 条"
            f"（{', '.join(result.get('common_cases') or []) or '无'}）",
            "",
        ]
    if result["mode"] == "draft-agree":
        lines += [
            "> ⚠️ 当前使用 `agree` 段的 `draft_text` 作为临时参考，**不是人工裁决后的最终金标**。",
            "> 该模式仅用于在人工核对完成前验证评测脚本和观察趋势。",
            "> 注意：`draft_text` 由 large-v3 生成，因此 large-v3 在草稿模式下是自评（CER=0），不能用于模型间比较。",
            "",
        ]
    lines += [
        "## 汇总（微平均）",
        "",
        "| 模型 | 音频数 | 参考字符 | CER | 参考 token | MER | 术语期望/命中 | 术语命中率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for model in result["models"]:
        summary = result["summary"].get(model)
        if not summary:
            continue
        lines.append(
            f"| {model} | {summary['cases']} | {summary['ref_chars']} | "
            f"{fmt(summary['cer'])} | {summary['ref_tokens']} | {fmt(summary['mer'])} | "
            f"{summary['expected_terms']}/{summary['hit_terms']} | {fmt(summary['term_hit'])} |"
        )
    lines += [
        "",
        "## 逐条音频",
        "",
        "| 音频 | 模型 | 段数 | CER | MER | 术语命中率 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['case_id']} | {row['model']} | {row['segments']} | "
            f"{fmt(row['cer'])} | {fmt(row['mer'])} | {fmt(row['term_hit'])} |"
        )
    lines += [
        "",
        "## 指标说明",
        "",
        "- **CER**：归一化后字符级编辑距离 / 参考字符数。",
        "- **MER**：英文词、单个汉字、数字为 token 的混合错误率。",
        "- **术语命中率**：参考文本中出现的词表术语，在预测文本中命中的比例；"
        "未提供 `--lexicon` 时为—。",
        "",
    ]
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate ASR against A2 gold")
    parser.add_argument("--gold-dir", default="tests/data/gold_asr")
    parser.add_argument("--out-dir", default="outputs/asr_eval")
    parser.add_argument("--models", default="", help="comma-separated model filter")
    parser.add_argument(
        "--allow-draft",
        action="store_true",
        help="use agree-segment draft_text while human review is incomplete",
    )
    parser.add_argument("--lexicon", default=None, help="optional term CSV (A1)")
    parser.add_argument(
        "--lexicon-category",
        default=None,
        help="optional 分类 filter, e.g. 结直肠病理",
    )
    parser.add_argument("--min-term-chars", type=int, default=1)
    parser.add_argument(
        "--predictions",
        default=None,
        help="optional build_gold transcripts.json with extra models to compare",
    )
    parser.add_argument(
        "--common-cases",
        action="store_true",
        help="only score cases where every selected model has output",
    )
    args = parser.parse_args(argv)

    models = [item.strip() for item in args.models.split(",") if item.strip()]
    lexicon = (
        load_lexicon(Path(args.lexicon), category=args.lexicon_category)
        if args.lexicon
        else None
    )
    predictions = (
        load_predictions(Path(args.predictions)) if args.predictions else None
    )
    try:
        result = evaluate_gold(
            Path(args.gold_dir),
            models=models or None,
            allow_draft=args.allow_draft,
            lexicon=lexicon,
            min_term_chars=args.min_term_chars,
            predictions=predictions,
            common_cases=args.common_cases,
        )
    except (OSError, ValueError) as exc:
        print(f"[eval_asr] ERROR: {exc}", file=sys.stderr)
        return 1

    result["predictions_path"] = args.predictions
    write_reports(result, Path(args.out_dir))
    print(f"[eval_asr] {len(result['per_case'])} case-model rows -> {args.out_dir}")
    for model, summary in result["summary"].items():
        print(
            f"[eval_asr] {model}: CER={summary['cer']} MER={summary['mer']} "
            f"term_hit={summary['term_hit']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
