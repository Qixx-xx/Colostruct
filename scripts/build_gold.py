# -*- coding: utf-8 -*-
"""
build_gold.py — ColoStruct 金标评测集构建工具（调研报告 T0 修订版）

流程：多模型串行转写 → 按时间窗对齐 → 投票 → 分歧标红 → 输出人工核对清单。

用法（在 colostruct-cuda 环境中）::

    # 自检（无需 GPU、无需模型、无需音频，验证投票/对齐/清洗逻辑）
    python scripts/build_gold.py --self-test

    # 正式运行：把 12 条真实音频放到一个目录后执行
    python scripts/build_gold.py \
        --audio-dir "D:/path/to/real_audio" \
        --out-dir  "outputs/gold_build"

    # 中文/粤语病理口述（默认 en）
    python scripts/build_gold.py --audio-dir ... --language zh

    # 用 small 的窗口对齐，但 agree 段采信 large-v3 的文本
    python scripts/build_gold.py --audio-dir ... --consensus-model whisper-large-v3

    # 可选：追加本地 Whisper-MCE 权重（从 Shelton1013/Whisper_MCE 下载后）
    python scripts/build_gold.py --audio-dir ... --extra-whisper "D:/models/whisper-mce"

    # 离线模式（模型已全部缓存时）
    python scripts/build_gold.py --audio-dir ... --offline

依赖：torch、transformers、imageio-ffmpeg（colostruct-cuda 已具备），并且需要
ColoStruct 项目目录中的 ``core/asr_hf_whisper.py``（默认自动查找 repo-cuda，
也可用 ``--repo`` 指定）。可选：funasr + modelscope（启用 SenseVoice-Small；
缺省时自动跳过并警告）。soundfile 不是必需依赖，缺失时使用标准库 wave。

转写后端：Whisper 模型复用项目已验证的 ``HFWhisperBackend``（10 秒窗口、
token 级时间戳解析、递归拆分校验），不使用 transformers.pipeline 的长音频
chunks，因为后者在微调 checkpoint 上会出现乱序/重叠/空时间戳。

输出（--out-dir 下）：
    transcripts.json     全部模型的逐段时间戳转写
    review.md            人工核对清单：一致段直接采信，其余段列出各模型版本
    consensus_draft.md   金标草稿（仅 agree 段自动采信，其余为占位符）
    summary.md           每段音频的模型两两 CER 总览（快速判断分歧密度）

投票语义：
    agree       所有带时间戳模型都达到阈值，自动采信
    majority    严格多数达到阈值，仍需人工确认
    disagree    未达到多数
    unverified  带时间戳的成功模型少于 2 个，不能自动采信
    uncovered   参照模型漏检、其他模型有内容的区域

`--consensus-model` 可让 agree 段采用另一个模型（例如 large-v3）的文本，
窗口仍由参照模型（默认第一个）定义；用于“small 对齐 + large 采信”的组合。

注意：模型逐个加载、用完卸载，显存峰值只取决于最大模型（large-v3 fp16 ≈ 5GB）。
"""

from __future__ import annotations

import argparse
import difflib
import gc
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class ModelResult:
    model_name: str
    segments: list[Segment] = field(default_factory=list)
    error: str | None = None
    #: False for models that only produce whole-file text (for example
    #: SenseVoice); such models are excluded from per-window voting.
    timed: bool = True

    @property
    def full_text(self) -> str:
        return "".join(s.text for s in self.segments).strip()


# ---------------------------------------------------------------------------
# 文本归一化与相似度
# ---------------------------------------------------------------------------

_PUNCT_RE = re.compile(r"[\s，。！？、；：,.!?;:'\"\"''（）()\[\]【】<>《》\-—…·~`]+")


def normalize(text: str) -> str:
    """比较用归一化：小写、去标点空白、全半角统一。"""
    text = unicodedata.normalize("NFKC", text).lower()
    return _PUNCT_RE.sub("", text)


def similarity(a: str, b: str) -> float:
    """归一化后的字符级相似度 [0,1]；双空视为一致。"""
    na, nb = normalize(a), normalize(b)
    if not na and not nb:
        return 1.0
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def char_error_rate(ref: str, hyp: str) -> float:
    """纯 Python 字级 CER（金标构建期文本很短，无需 C 扩展）。"""
    r, h = normalize(ref), normalize(hyp)
    if not r:
        return 0.0 if not h else 1.0
    prev = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        cur = [i]
        for j, hc in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / len(r)


# ---------------------------------------------------------------------------
# 投票与对齐
# ---------------------------------------------------------------------------

_AGREE_THRESHOLD_DEFAULT = 0.80


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _valid_reference(segments: list[Segment]) -> bool:
    """A reference timeline must be finite, ordered, non-empty and non-zero."""
    if not segments:
        return False
    previous_end = 0.0
    for segment in segments:
        if not (math.isfinite(segment.start) and math.isfinite(segment.end)):
            return False
        if segment.end <= segment.start:
            return False
        if segment.start < previous_end - 1e-6:
            return False
        previous_end = segment.end
    return True


def _sanitize_segments(segments: list[Segment], duration: float) -> list[Segment]:
    """Drop empty/invalid spans, clamp to duration, sort and trim overlaps."""
    cleaned: list[Segment] = []
    for segment in segments:
        text = (segment.text or "").strip()
        if not text:
            continue
        if not (math.isfinite(segment.start) and math.isfinite(segment.end)):
            continue
        start = max(0.0, float(segment.start))
        end = min(float(segment.end), duration)
        if end <= start:
            continue
        cleaned.append(Segment(start, end, text))

    cleaned.sort(key=lambda s: (s.start, s.end))
    result: list[Segment] = []
    for segment in cleaned:
        if result and segment.start < result[-1].end - 1e-6:
            new_start = result[-1].end
            if segment.end - new_start <= 0.05:
                continue
            segment = Segment(new_start, segment.end, segment.text)
        result.append(segment)
    return result


def _window_text(start: float, end: float, segments: list[Segment]) -> str:
    """Text of another model's segments belonging to one reference window.

    A segment belongs to the window when its midpoint falls inside the window,
    or when it overlaps at least half of the shorter span. This avoids pulling
    a whole neighbouring sentence in because of a 0.2 s boundary overlap.
    """
    window_length = max(end - start, 0.01)
    selected: list[Segment] = []
    for segment in segments:
        segment_length = max(segment.end - segment.start, 0.01)
        midpoint = (segment.start + segment.end) / 2.0
        overlap = _overlap(start, end, segment.start, segment.end)
        if (start - 1e-6 <= midpoint <= end + 1e-6) or (
            overlap >= 0.5 * min(segment_length, window_length)
        ):
            selected.append(segment)
    return " ".join(
        s.text.strip() for s in sorted(selected, key=lambda s: s.start) if s.text.strip()
    )


def vote_segments(
    results: dict[str, ModelResult],
    duration: float,
    threshold: float = _AGREE_THRESHOLD_DEFAULT,
    consensus_model: str | None = None,
) -> list[dict]:
    """Align timed models to the first valid reference and vote per window.

    Only models with timestamps participate. With a single timed model every
    window is ``unverified`` instead of being silently treated as agreed.

    ``consensus_model`` chooses which model's text is used for an ``agree``
    window (default: the reference model). This lets a coarse reference define
    readable windows while the best model supplies the accepted text.

    Window statuses:
        agree       all timed models reach ``threshold``
        majority    a strict majority reaches ``threshold`` (needs review)
        disagree    no majority
        unverified  fewer than two timed models
        uncovered   reference missed a region another model transcribed
    """
    timed = {
        name: result
        for name, result in results.items()
        if result.error is None and result.timed
    }
    ref_name = next(
        (name for name, result in timed.items() if _valid_reference(result.segments)),
        None,
    )
    if ref_name is None:
        return []

    others = [name for name in timed if name != ref_name]
    single_model = len(timed) < 2
    windows: list[dict] = []

    for segment in timed[ref_name].segments:
        versions = {ref_name: segment.text}
        sims: dict[str, float] = {}

        if single_model:
            status = "unverified"
            consensus = ""
            agreement = "1/1"
        else:
            for name in others:
                text = _window_text(segment.start, segment.end, timed[name].segments)
                versions[name] = text
                sims[name] = similarity(segment.text, text)

            agreeing = 1 + sum(1 for value in sims.values() if value >= threshold)
            total = 1 + len(sims)
            if all(value >= threshold for value in sims.values()):
                status = "agree"
            elif agreeing >= total // 2 + 1:
                status = "majority"
            else:
                status = "disagree"
            if status == "agree":
                if consensus_model and versions.get(consensus_model, "").strip():
                    consensus = versions[consensus_model].strip()
                else:
                    consensus = segment.text.strip()
            else:
                consensus = ""
            agreement = f"{agreeing}/{total}"

        windows.append(
            {
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "status": status,
                "consensus": consensus,
                "agreement": agreement,
                "versions": versions,
                "sims": {key: round(value, 3) for key, value in sims.items()},
            }
        )

    # Reference did not cover a region another timed model transcribed.
    if not single_model:
        covered = [(window["start"], window["end"]) for window in windows]
        for name in others:
            for segment in timed[name].segments:
                overlap = sum(
                    _overlap(start, end, segment.start, segment.end)
                    for start, end in covered
                )
                if segment.text.strip() and overlap < 0.3 * max(
                    segment.end - segment.start, 0.01
                ):
                    windows.append(
                        {
                            "start": round(segment.start, 2),
                            "end": round(segment.end, 2),
                            "status": "uncovered",
                            "consensus": "",
                            "agreement": "",
                            "versions": {name: segment.text},
                            "sims": {},
                        }
                    )

    windows.sort(key=lambda window: window["start"])
    return windows


# ---------------------------------------------------------------------------
# 模型后端（逐个加载，用完卸载）
# ---------------------------------------------------------------------------


def _free_gpu() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _wav_duration(path: Path) -> float:
    """优先 soundfile，退回标准库 wave（仅 PCM wav）。"""
    try:
        import soundfile as sf

        return sf.info(str(path)).duration
    except ImportError:
        import wave

        with wave.open(str(path), "rb") as w:
            return w.getnframes() / w.getframerate()


def _is_16k_mono_pcm(path: Path) -> bool:
    try:
        import wave

        with wave.open(str(path), "rb") as w:
            return (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
    except Exception:
        return False


def _load_wav(path: Path, ffmpeg_bin: str | None) -> tuple[Path, float, Path | None]:
    """返回 (16kHz 单声道 PCM wav 路径, 时长秒, 临时目录)。不满足则用 imageio-ffmpeg 转码。"""
    if _is_16k_mono_pcm(path):
        return path, _wav_duration(path), None
    if ffmpeg_bin is None:
        raise RuntimeError(
            f"无法直接读取 {path.name}，且未找到 imageio-ffmpeg；"
            "请先转成 16kHz wav（conda 自带 ffmpeg 可能损坏，用 imageio-ffmpeg）"
        )
    tmp = Path(tempfile.mkdtemp(prefix="gold_"))
    out = tmp / (path.stem + ".wav")
    try:
        subprocess.run(
            [
                ffmpeg_bin, "-y", "-i", str(path),
                "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(out),
            ],
            check=True,
            capture_output=True,
        )
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return out, _wav_duration(out), tmp


def transcribe_hf_whisper(
    model_path: str,
    name: str,
    files: list[tuple[Path, float]],
    device: str,
    language: str = "en",
) -> dict[str, ModelResult]:
    """Whisper 转写：复用项目已验证的 HFWhisperBackend。

    ``transformers.pipeline`` 对这类微调 checkpoint 的长音频时间戳不可靠
    （会出现乱序、重叠、end=0）；HFWhisperBackend 用固定 10s 窗口 +
    token 级时间戳解析 + 递归拆分校验，输出可直接用于投票。
    """
    from core.asr import ASRConfig
    from core.asr_hf_whisper import HFWhisperBackend

    print(f"[build_gold] 加载 {name} <- {model_path}")
    backend = HFWhisperBackend(
        model_path=model_path,
        revision=None,
        device=device,
        language=language,
    )
    config = ASRConfig(language=language, device=device)
    backend.load(config)

    out: dict[str, ModelResult] = {}
    for wav, dur in files:
        try:
            raw = backend.transcribe(str(wav), config)
            segments = _sanitize_segments(
                [
                    Segment(float(s["start"]), float(s["end"]), str(s["text"]))
                    for s in raw.segments
                ],
                dur,
            )
            if not segments:
                raise RuntimeError("没有有效转写段")
            out[wav.stem] = ModelResult(name, segments)
            print(f"[build_gold]   {wav.stem}: {len(segments)} 段")
        except Exception as e:
            # 单文件失败只影响该文件的该模型，不拖垮 12 条里的其他音频。
            print(f"[build_gold]   ⚠️ {wav.stem} 转写失败：{e}", file=sys.stderr)
            out[wav.stem] = ModelResult(name, error=str(e)[:200])

    del backend
    _free_gpu()
    return out


def transcribe_sensevoice(
    model_id: str,
    name: str,
    files: list[tuple[Path, float]],
    device: str,
    language: str = "yue",
) -> dict[str, ModelResult]:
    """FunASR SenseVoice-Small 后端（可选依赖；无时间戳，不参与逐窗投票）。"""
    from funasr import AutoModel  # 延迟导入，缺库时在调用处捕获

    print(f"[build_gold] 加载 {name} <- {model_id}")
    model = AutoModel(
        model=model_id, vad_model="fsmn-vad", device=f"{device}:0" if device == "cuda" else device,
        disable_update=True,
    )
    tag_re = re.compile(r"<\|[^|]*\|>")
    out: dict[str, ModelResult] = {}
    for wav, dur in files:
        try:
            res = model.generate(input=str(wav), cache={}, language=language, use_itn=True)
            text = tag_re.sub("", res[0]["text"]).strip() if res else ""
            segments = _sanitize_segments([Segment(0.0, dur, text)], dur)
            out[wav.stem] = ModelResult(name, segments, timed=False)
            print(f"[build_gold]   {wav.stem}: 1 段（无时间戳）")
        except Exception as e:
            print(f"[build_gold]   ⚠️ {wav.stem} SenseVoice 失败：{e}", file=sys.stderr)
            out[wav.stem] = ModelResult(name, error=str(e)[:200], timed=False)
    del model
    _free_gpu()
    return out


# ---------------------------------------------------------------------------
# 报告输出
# ---------------------------------------------------------------------------


def write_reports(
    out_dir: Path,
    all_results: dict[str, dict[str, ModelResult]],
    durations: dict[str, float],
    threshold: float,
    consensus_model: str | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    review_lines = [
        "# 金标人工核对清单",
        "",
        f"> 相似度阈值 {threshold}；只需处理 **unverified / majority / disagree / uncovered** 段。",
        "",
    ]
    consensus_lines = ["# 金标草稿（仅自动采信多模型一致的段落）", ""]
    summary_lines = ["# 模型两两 CER 总览", "",
                     "| 音频 | 模型对 | CER |", "|---|---|---|"]

    serializable: dict[str, dict] = {}
    for stem, results in all_results.items():
        ok = {n: r for n, r in results.items() if r.error is None}
        bad = {n: r.error for n, r in results.items() if r.error}
        timed_names = [n for n, r in ok.items() if r.timed]
        untimed_names = [n for n, r in ok.items() if not r.timed]
        windows = vote_segments(
            ok, durations[stem], threshold, consensus_model=consensus_model
        )
        n_flag = sum(1 for w in windows if w["status"] != "agree")

        # 两两 CER（含无时间戳模型的全文）
        names = list(ok)
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                cer = char_error_rate(ok[names[i]].full_text, ok[names[j]].full_text)
                summary_lines.append(f"| {stem} | {names[i]} vs {names[j]} | {cer:.3f} |")
        if len(names) < 2:
            summary_lines.append(f"| {stem} | — | 仅 {len(names)} 个模型，无法计算 |")

        review_lines += [
            f"## {stem}（{durations[stem]:.1f}s，时间戳模型 {len(timed_names)}，"
            f"待核对 {n_flag}/{len(windows)} 段）",
            "",
        ]
        consensus_lines += [f"## {stem}", ""]
        if len(timed_names) < 2:
            review_lines += [
                "> ⚠️ 带时间戳的成功模型少于 2 个：所有段标记 unverified，"
                "本文件不能自动采信，必须逐段人工确认。",
                "",
            ]
        if untimed_names:
            review_lines += [
                f"> ℹ️ 无时间戳模型（只参与全文 CER，不参与逐窗投票）："
                f"{', '.join(untimed_names)}",
                "",
            ]
        if bad:
            review_lines += [
                "- ⚠️ 模型失败：" + "；".join(f"{n}: {e}" for n, e in bad.items()),
                "",
            ]

        for w in windows:
            head = f"[{w['start']:7.2f} → {w['end']:7.2f}] {w['status']}"
            if w["status"] == "agree":
                consensus_lines.append(w["consensus"])
                review_lines.append(f"- ✅ `{head}` {w['consensus']}")
            elif w["status"] == "majority":
                consensus_lines.append("⟪待人工裁决⟫")
                review_lines.append(
                    f"- 🟠 `{head}` **多数一致（{w.get('agreement', '')}），需人工确认**："
                )
                for n, v in w["versions"].items():
                    sim = w["sims"].get(n)
                    tag = f"（与参照相似度 {sim}）" if sim is not None else "（参照）"
                    review_lines.append(f"  - **{n}**{tag}：{v or '⟪空⟫'}")
                review_lines.append("  - 人工填写：")
            elif w["status"] == "unverified":
                consensus_lines.append("⟪待人工裁决⟫")
                review_lines.append(
                    f"- ⚪ `{head}` **未验证（只有 1 个时间戳模型）**："
                    f"{w['versions'].get(next(iter(w['versions'])), '')}"
                )
                review_lines.append("  - 人工填写：")
            elif w["status"] == "disagree":
                consensus_lines.append("⟪待人工裁决⟫")
                review_lines.append(f"- 🔴 `{head}` **待裁决**：")
                for n, v in w["versions"].items():
                    sim = w["sims"].get(n)
                    tag = f"（与参照相似度 {sim}）" if sim is not None else "（参照）"
                    review_lines.append(f"  - **{n}**{tag}：{v or '⟪空⟫'}")
                review_lines.append("  - 人工填写：")
            else:
                consensus_lines.append("⟪待人工裁决⟫")
                review_lines.append(f"- 🟡 `{head}` 参照模型漏检，其他模型内容：")
                for n, v in w["versions"].items():
                    review_lines.append(f"  - **{n}**：{v}")
                review_lines.append("  - 人工填写：")
        review_lines.append("")
        consensus_lines.append("")

        serializable[stem] = {
            "duration": durations[stem],
            "models": {
                n: {
                    "error": r.error,
                    "timed": r.timed,
                    "segments": [vars(s) for s in r.segments],
                }
                for n, r in results.items()
            },
            "windows": windows,
        }

    (out_dir / "transcripts.json").write_text(
        json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "review.md").write_text("\n".join(review_lines), encoding="utf-8")
    (out_dir / "consensus_draft.md").write_text(
        "\n".join(consensus_lines), encoding="utf-8")
    (out_dir / "summary.md").write_text("\n".join(summary_lines), encoding="utf-8")
    print(f"[build_gold] 已写入 {out_dir}（transcripts.json / review.md / "
          f"consensus_draft.md / summary.md）")


# ---------------------------------------------------------------------------
# 自检
# ---------------------------------------------------------------------------


def self_test() -> int:
    a = ModelResult("ref", [Segment(0, 5, "肿瘤位于直肠上段， circumferential margin 阴性"),
                            Segment(5, 10, "ls 淋巴结未见转移")])
    b = ModelResult("m2", [Segment(0, 5.2, "肿瘤位于直肠上段，circumferential margin 阴性"),
                           Segment(5.2, 10, "淋巴结未见转移")])
    c = ModelResult("m3", [Segment(0, 6, "肿瘤位于直肠上段， distal margin 阴性"),
                           Segment(6, 10, "淋巴结未见转移"),
                           Segment(10, 12, "追加：标本长二十厘米")])
    ws = vote_segments({"ref": a, "m2": b, "m3": c}, 12.0)
    assert len(ws) == 3, f"期望 3 个窗口，实际 {len(ws)}"
    # 2/3 模型一致 -> majority（仍需人工确认），不是直接 agree
    assert ws[0]["status"] == "majority" and ws[0]["sims"]["m2"] == 1.0
    # 边界段不应把前一句 0.2s 的尾巴拼进来
    assert ws[1]["status"] == "agree", ws[1]
    assert ws[2]["status"] == "uncovered"

    # 单模型不能伪装成“全部一致”
    single = vote_segments({"a": a}, 12.0)
    assert single and all(w["status"] == "unverified" for w in single)

    # 两个模型明显不一致 -> disagree
    d = ModelResult("d", [Segment(0, 5, "完全不同的内容")])
    e = ModelResult("e", [Segment(0, 5, "另一段不同文字")])
    assert vote_segments({"d": d, "e": e}, 5.0)[0]["status"] == "disagree"

    # 无时间戳模型不参与逐窗投票
    untimed = ModelResult("u", [Segment(0, 12, "整段文本")], timed=False)
    ws_untimed = vote_segments({"ref": a, "m2": b, "u": untimed}, 12.0)
    assert all("u" not in w["versions"] for w in ws_untimed)

    # 空段/非法时间戳/超长段清洗
    dirty = [
        Segment(0, 1, "a"),
        Segment(2, 0, "bad-end"),
        Segment(3, 4, ""),
        Segment(5, 6, "b"),
    ]
    clean = _sanitize_segments(dirty, 6.0)
    assert [(round(s.start, 2), round(s.end, 2), s.text) for s in clean] == [
        (0.0, 1.0, "a"), (5.0, 6.0, "b")
    ], clean

    assert abs(char_error_rate("直肠肿瘤", "直肠肿物") - 0.25) < 1e-6
    print("[self-test] 投票/对齐/CER/清洗逻辑全部通过")
    return 0


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def _ensure_repo_import(repo_arg: str | None) -> Path:
    """把包含 core/asr_hf_whisper.py 的项目目录加入 sys.path。"""
    candidates: list[Path] = []
    if repo_arg:
        candidates.append(Path(repo_arg))
    candidates += [
        WORKSPACE / "repo-cuda",
        WORKSPACE / "repository" / "Colostruct",
    ]
    for candidate in candidates:
        if (candidate / "core" / "asr_hf_whisper.py").is_file():
            sys.path.insert(0, str(candidate))
            return candidate
    raise RuntimeError(
        "找不到 core/asr_hf_whisper.py；请用 --repo 指定 ColoStruct 项目目录"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="ColoStruct 金标构建：多模型投票转写")
    ap.add_argument("--audio-dir", help="真实音频目录（12 条）")
    ap.add_argument("--out-dir", default="outputs/gold_build")
    ap.add_argument("--whisper-small-path", default=r"D:\Colostruct-Models\whisper",
                    help="现有粤语基座本地路径或 HF id")
    ap.add_argument("--large-v3-id", default="openai/whisper-large-v3")
    ap.add_argument("--extra-whisper", action="append", default=[],
                    help="追加的 HF Whisper 兼容模型（id 或本地路径，如 Whisper-MCE）")
    ap.add_argument("--models", default="",
                    help="只运行指定模型，逗号分隔（如 whisper-small-yue）；默认全部")
    ap.add_argument("--no-sensevoice", action="store_true")
    ap.add_argument("--threshold", type=float, default=_AGREE_THRESHOLD_DEFAULT)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--language", choices=["en", "zh"], default="en",
                    help="Whisper 语言提示；粤语/中文病理口述可用 zh")
    ap.add_argument("--sensevoice-language", default="yue",
                    help="SenseVoice 语言（yue/zh/en/auto）")
    ap.add_argument("--repo", default=None,
                    help="包含 core/asr_hf_whisper.py 的项目目录；默认自动查找 repo-cuda")
    ap.add_argument("--consensus-model", default=None,
                    help="agree 段采用哪个模型的文本；默认使用参照模型（如 whisper-large-v3）")
    ap.add_argument("--hf-home", default=None, help="Hugging Face 缓存目录")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 条（冒烟用）")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if not args.audio_dir:
        ap.error("需要 --audio-dir（或用 --self-test 自检）")

    repo = _ensure_repo_import(args.repo)
    print(f"[build_gold] 项目后端: {repo}")

    if args.hf_home:
        os.environ["HF_HOME"] = args.hf_home
    else:
        os.environ.setdefault("HF_HOME", r"D:\Colostruct-Models\huggingface")
    if args.offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

    device = args.device
    if device == "cuda":
        try:
            import torch

            if not torch.cuda.is_available():
                print("[build_gold] ⚠️ CUDA 不可用，回退到 cpu（会很慢）", file=sys.stderr)
                device = "cpu"
        except Exception:
            print("[build_gold] ⚠️ 无法导入 torch，回退到 cpu", file=sys.stderr)
            device = "cpu"

    audio_dir = Path(args.audio_dir)
    exts = {".wav", ".mp3", ".wma", ".m4a", ".flac"}
    files = sorted(p for p in audio_dir.iterdir() if p.suffix.lower() in exts)
    if args.limit:
        files = files[: args.limit]
    if not files:
        print(f"[build_gold] {audio_dir} 下没有音频文件（{exts}）", file=sys.stderr)
        return 1

    try:
        import imageio_ffmpeg

        ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg_bin = None

    loaded: list[tuple[Path, float]] = []
    durations: dict[str, float] = {}
    temp_dirs: list[Path] = []
    try:
        for p in files:
            wav, dur, tmp = _load_wav(p, ffmpeg_bin)
            loaded.append((wav, dur))
            durations[p.stem] = dur
            if tmp is not None:
                temp_dirs.append(tmp)

        stems = [p.stem for p in files]
        all_results: dict[str, dict[str, ModelResult]] = {
            s: {} for s in stems}

        whisper_jobs = [("whisper-small-yue", args.whisper_small_path),
                        ("whisper-large-v3", args.large_v3_id)]
        whisper_jobs += [(f"extra-{Path(m).name}", m) for m in args.extra_whisper]
        only = {s.strip() for s in args.models.split(",") if s.strip()}
        if only:
            whisper_jobs = [j for j in whisper_jobs if j[0] in only]
        for name, mp in whisper_jobs:
            try:
                res = transcribe_hf_whisper(
                    mp, name, loaded, device, language=args.language
                )
            except Exception as e:  # 单模型失败不阻断整体
                print(f"[build_gold] ⚠️ {name} 失败：{e}", file=sys.stderr)
                res = {s: ModelResult(name, error=str(e)[:200]) for s in stems}
            # 转写结果按原始 stem 归位
            for (wav, _), stem in zip(loaded, stems):
                all_results[stem][name] = res.get(
                    wav.stem, ModelResult(name, error="无输出"))

        if not args.no_sensevoice and (not only or "sensevoice-small" in only):
            try:
                res = transcribe_sensevoice(
                    "FunAudioLLM/SenseVoiceSmall",
                    "sensevoice-small",
                    loaded,
                    device,
                    language=args.sensevoice_language,
                )
                for (wav, _), stem in zip(loaded, stems):
                    all_results[stem]["sensevoice-small"] = res.get(
                        wav.stem, ModelResult("sensevoice-small", error="无输出"))
            except ImportError:
                print("[build_gold] ⚠️ 未安装 funasr，跳过 SenseVoice"
                      "（pip install -U funasr modelscope 后可启用）", file=sys.stderr)
            except Exception as e:
                print(f"[build_gold] ⚠️ sensevoice 失败：{e}", file=sys.stderr)

        write_reports(
            Path(args.out_dir),
            all_results,
            durations,
            args.threshold,
            consensus_model=args.consensus_model,
        )
        return 0
    finally:
        for temp_dir in temp_dirs:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
