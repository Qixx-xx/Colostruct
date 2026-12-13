"""Unit tests for the A2 gold package and A3 ASR evaluation tools."""
from __future__ import annotations

import csv
import json
import sys
import wave
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.apply_gold_review import apply_review
from scripts.eval_asr import (
    _model_hypothesis,
    cer,
    contains_term,
    evaluate_gold,
    load_lexicon,
    mer,
    normalise,
)
from scripts.export_gold import export_gold
from scripts.validate_gold import validate_gold


def write_wav(path: Path, seconds: float = 1.0) -> None:
    frames = int(16000 * seconds)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * frames)


def write_transcripts(path: Path) -> None:
    data = {
        "case1 diagnosis": {
            "duration": 1.0,
            "models": {
                "whisper-small-yue": {
                    "error": None,
                    "timed": True,
                    "segments": [
                        {"start": 0.0, "end": 0.5, "text": "hello world"},
                        {"start": 0.5, "end": 1.0, "text": "bad text"},
                    ],
                },
                "whisper-large-v3": {
                    "error": None,
                    "timed": True,
                    "segments": [
                        {"start": 0.0, "end": 0.5, "text": "hello world"},
                        {"start": 0.5, "end": 1.0, "text": "good text"},
                    ],
                },
            },
            "windows": [
                {
                    "start": 0.0,
                    "end": 0.5,
                    "status": "agree",
                    "consensus": "hello world",
                    "agreement": "2/2",
                    "versions": {
                        "whisper-small-yue": "hello world",
                        "whisper-large-v3": "hello world",
                    },
                    "sims": {"whisper-large-v3": 1.0},
                },
                {
                    "start": 0.5,
                    "end": 1.0,
                    "status": "disagree",
                    "consensus": "",
                    "agreement": "1/2",
                    "versions": {
                        "whisper-small-yue": "bad text",
                        "whisper-large-v3": "good text",
                    },
                    "sims": {"whisper-large-v3": 0.2},
                },
            ],
        }
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fill_review(path: Path, decisions: list[tuple[str, str]]) -> None:
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(decisions)
    for row, (decision, final_text) in zip(rows, decisions):
        row["decision"] = decision
        row["final_text"] = final_text
        row["reviewer"] = "tester"
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_export_validate_and_pending(tmp_path: Path) -> None:
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    write_wav(audio_dir / "case1 diagnosis.wav")
    transcripts = tmp_path / "transcripts.json"
    write_transcripts(transcripts)

    out = tmp_path / "gold"
    manifest = export_gold(transcripts, audio_dir, out, language="en")
    assert len(manifest["cases"]) == 1
    assert (out / "cases" / "case1.json").is_file()
    assert (out / "review_template.csv").is_file()

    case = json.loads((out / "cases" / "case1.json").read_text(encoding="utf-8"))
    assert case["audio"]["duration_seconds"] == 1.0
    assert len(case["segments"]) == 2
    assert all(segment["review"]["decision"] == "pending" for segment in case["segments"])

    assert validate_gold(out, allow_pending=True) == []
    errors = validate_gold(out, allow_pending=False)
    assert any("pending" in error for error in errors)


def test_apply_review_and_preserve(tmp_path: Path) -> None:
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    write_wav(audio_dir / "case1 diagnosis.wav")
    transcripts = tmp_path / "transcripts.json"
    write_transcripts(transcripts)
    out = tmp_path / "gold"
    export_gold(transcripts, audio_dir, out)

    fill_review(
        out / "review_template.csv",
        [("accepted", ""), ("edited", "good text")],
    )
    counts = apply_review(out, out / "review_template.csv", reviewer="tester")
    assert counts["accepted"] == 1
    assert counts["edited"] == 1
    assert counts["pending_total"] == 0

    case = json.loads((out / "cases" / "case1.json").read_text(encoding="utf-8"))
    assert case["segments"][0]["review"]["final_text"] == "hello world"
    assert case["segments"][0]["usable_for_metrics"] is True
    assert case["segments"][1]["review"]["final_text"] == "good text"
    assert validate_gold(out) == []

    # Re-export must not overwrite human decisions.
    export_gold(transcripts, audio_dir, out)
    case = json.loads((out / "cases" / "case1.json").read_text(encoding="utf-8"))
    assert case["segments"][0]["review"]["decision"] == "accepted"
    assert case["segments"][1]["review"]["decision"] == "edited"


def test_metrics_and_term_hit(tmp_path: Path) -> None:
    assert normalise("Hello,  WORLD!") == "hello world"
    assert cer("abc", "abc") == 0.0
    assert cer("abc", "abd") == pytest.approx(1 / 3)
    assert mer("hello world", "hello word") == pytest.approx(1 / 2)
    assert contains_term("The tumour is 4.0 cm", "tumour")
    assert not contains_term("tumours", "tumour")
    assert contains_term("肿瘤位于直肠", "直肠")

    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    write_wav(audio_dir / "case1 diagnosis.wav")
    transcripts = tmp_path / "transcripts.json"
    write_transcripts(transcripts)
    out = tmp_path / "gold"
    export_gold(transcripts, audio_dir, out)
    fill_review(out / "review_template.csv", [("accepted", ""), ("edited", "good text")])
    apply_review(out, out / "review_template.csv", reviewer="tester")

    lexicon = tmp_path / "terms.csv"
    lexicon.write_text(
        "中文标准名,英文,粤语口语表达,同义词/变体\n"
        "测试,hello,哈佬,hello\n",
        encoding="utf-8",
    )
    result = evaluate_gold(
        out, lexicon=load_lexicon(lexicon), min_term_chars=1
    )
    assert result["mode"] == "reviewed-only"
    assert result["summary"]["whisper-large-v3"]["cer"] == 0.0
    assert result["summary"]["whisper-small-yue"]["cer"] > 0.0
    assert result["summary"]["whisper-small-yue"]["term_hit"] == 1.0


def test_allow_draft_and_reviewed_only(tmp_path: Path) -> None:
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    write_wav(audio_dir / "case1 diagnosis.wav")
    transcripts = tmp_path / "transcripts.json"
    write_transcripts(transcripts)
    out = tmp_path / "gold"
    export_gold(transcripts, audio_dir, out)

    with pytest.raises(ValueError, match="no usable gold"):
        evaluate_gold(out)
    result = evaluate_gold(out, allow_draft=True)
    assert result["mode"] == "draft-agree"
    assert result["summary"]["whisper-large-v3"]["cer"] == 0.0


def test_model_segments_are_counted_once() -> None:
    case = {
        "model_segments": {
            "large": [{"start": 0.0, "end": 1.0, "text": "hello world good text"}]
        },
        "segments": [
            {"start": 0.0, "end": 0.5, "candidates": {"large": "hello world"}},
            {"start": 0.5, "end": 1.0, "candidates": {"large": "good text"}},
        ],
    }
    usable = case["segments"]
    text, source = _model_hypothesis(case, "large", usable)
    assert source == "model_segments"
    assert text == "hello world good text"
    assert text.count("good text") == 1


def test_extra_model_from_predictions(tmp_path: Path) -> None:
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    write_wav(audio_dir / "case1 diagnosis.wav")
    transcripts = tmp_path / "transcripts.json"
    write_transcripts(transcripts)
    out = tmp_path / "gold"
    export_gold(transcripts, audio_dir, out)
    fill_review(out / "review_template.csv", [("accepted", ""), ("edited", "good text")])
    apply_review(out, out / "review_template.csv", reviewer="tester")

    predictions = {
        "case1": {
            "large-turbo": [
                {"start": 0.0, "end": 0.5, "text": "hello world"},
                {"start": 0.5, "end": 1.0, "text": "good text"},
            ]
        }
    }
    result = evaluate_gold(
        out, models=["large-turbo"], predictions=predictions
    )
    assert result["prediction_models"] == ["large-turbo"]
    assert result["summary"]["large-turbo"]["cer"] == 0.0
    assert result["per_case"][0]["hypothesis_source"] == "model_segments"
