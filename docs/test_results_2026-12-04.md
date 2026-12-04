# Test results summary (2026-12-04)

Public metric summary only; clinical transcripts and audio are not committed.

## A2/A3/A4 ASR baseline

- Formal gold: 13 cases, 77 windows, 65 usable, 12 excluded.
- whisper-large-v3: CER **0.1077**, MER **0.2207**, term **0.8214** (11 cases).
- whisper-small-yue: CER 0.2801, MER 0.5775, term 0.3934 (12 cases).

## A5 / faster-whisper alternatives

12 usable cases, A3 common set:

| Model | CER | MER | term |
|---|---:|---:|---:|
| HF large-v3 baseline | 0.1077 | 0.2207 | 0.8214 |
| fw-base | 0.0968 | 0.2060 | 0.8443 |
| **native word_timestamps base** | **0.0885** | **0.1937** | **0.8607** |
| native + N-best rerank | 0.0885 | 0.1937 | 0.8607 |

- N-best/case-level/segment-level reranking did not add gains over native base.
- Details: `docs/asr_faster_whisper_ab.md`.

## A6/A7

- A6: 3007 synthetic texts, **118/118** A1 terms, 0 duplicates/forbidden/empty; 1 deterministic fallback.
- A7 English TTS: CER **0.0212** (pass); Cantonese edge TTS: CER 0.3097 raw / 0.2836 normalized (fail); canto-tts 0.381/0.316 (not adopted).

## A9 fine-tuning

- MCE 1k pilot: CER unchanged; not adopted.
- Domain TTS 800-sample pilot: CER 0.1004→0.0974, MER 0.2094→0.2009, term 0.8252→0.8350.
- Domain TTS 2,400-sample full: CER 0.1027→0.1107, MER 0.2165→0.2235; not adopted.

## UI / B

- Vite build: passed.
- `scripts/selfcheck.mjs`: 29 checks passed.
- EHR adapter tests: **6 passed** (`tests/test_ehr_adapter.py`).
- EHR API preview: 16 FHIR resources (1 DiagnosticReport + 15 Observation); export defaults to dry-run.
