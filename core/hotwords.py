"""Build a compact Whisper initial prompt from the A1 pathology lexicon.

The full ``HOTWORDS.csv`` has hundreds of general-medical terms; feeding all of
them to Whisper would exceed its prompt budget and dilute the signal. This
module selects the colorectal-pathology terms that map to the 15 report fields,
plus the common macro/micro vocabulary, and emits a short prompt.

The prompt is a *domain hint* only. It does not add facts to the transcript and
does not change the schema or the ASR backend contract.
"""
from __future__ import annotations

import csv
from pathlib import Path

DEFAULT_CATEGORY = "结直肠病理"
DEFAULT_MAX_CHARS = 650
PROMPT_PREFIX_EN = "Colorectal pathology report. The specimen may show "
PROMPT_PREFIX_ZH = "结直肠病理报告，标本可能显示："

# Colorectal pathology terms covering the 15 fields + common macro/micro words.
# IDs refer to data/HOTWORDS.csv (PATH-001..PATH-118).
PRIORITY_IDS: tuple[str, ...] = (
    # site / key anatomy
    "PATH-001", "PATH-002", "PATH-006", "PATH-007",
    # margins
    "PATH-022", "PATH-023", "PATH-024",
    # procedure / plane / relation / dimension
    "PATH-034", "PATH-036", "PATH-037", "PATH-040", "PATH-041",
    "PATH-070", "PATH-069",
    # tumour type / grade
    "PATH-043", "PATH-046", "PATH-050", "PATH-051", "PATH-052",
    # invasion
    "PATH-015", "PATH-016", "PATH-018",
    # nodes / LVI / PNI / deposits / perforation
    "PATH-062", "PATH-063", "PATH-065", "PATH-066", "PATH-067",
)


def load_pathology_rows(
    lexicon_path: str | Path,
    *,
    category: str = DEFAULT_CATEGORY,
) -> list[dict[str, str]]:
    """Return PATH rows from HOTWORDS.csv, preserving file order."""
    path = Path(lexicon_path)
    if not path.is_file():
        raise FileNotFoundError(f"hotword lexicon not found: {path}")
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        return [
            row
            for row in reader
            if (row.get("分类") or "").strip() == category
            and (row.get("术语ID") or "").strip().startswith("PATH-")
        ]


def build_hotword_prompt(
    lexicon_path: str | Path,
    *,
    language: str = "en",
    category: str = DEFAULT_CATEGORY,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> str:
    """Build a deterministic, length-bounded Whisper prompt.

    ``language='en'`` uses the English column; any other value uses the Chinese
    standard name (Whisper maps ``yue`` to ``zh``).
    """
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    rows = load_pathology_rows(lexicon_path, category=category)
    by_id = {
        (row.get("术语ID") or "").strip(): row
        for row in rows
    }
    use_english = (language or "en").strip().lower().startswith("en")
    column = "英文" if use_english else "中文标准名"
    prefix = PROMPT_PREFIX_EN if use_english else PROMPT_PREFIX_ZH

    terms: list[str] = []
    seen: set[str] = set()
    for term_id in PRIORITY_IDS:
        row = by_id.get(term_id)
        if not row:
            continue
        term = (row.get(column) or "").strip()
        if not term or term in {"—", "-"}:
            continue
        key = term.casefold()
        if key in seen:
            continue
        seen.add(key)
        terms.append(term)

    if not terms:
        return ""

    prompt = prefix + ", ".join(terms) + "."
    if len(prompt) <= max_chars:
        return prompt

    # Drop terms from the tail until the prompt fits. Keep the prefix so the
    # model still sees the domain context.
    while terms and len(prefix + ", ".join(terms) + ".") > max_chars:
        terms.pop()
    return prefix + ", ".join(terms) + "." if terms else ""
