# ASR base model decision — public summary

> Full local report is kept in the team workspace; this is the sanitized,
> aggregate-only version for the repository.

## Decision

| Role | Model |
|---|---|
| Primary ASR base | `openai/whisper-large-v3` |
| Speed profile | `openai/whisper-large-v3-turbo` |
| Alignment reference | `whisper-small-yue` |
| Cantonese candidate | `JackyHoCL/whisper-large-v3-turbo-cantonese-yue-english` |

## Formal gold aggregate

| Model | Cases | CER | MER | Term hit |
|---|---:|---:|---:|---:|
| **whisper-large-v3** | 11 | **0.1077** | **0.2207** | **0.8214** |
| whisper-small-yue | 12 | 0.2801 | 0.5775 | 0.3934 |

## 7 common cases

| Model | CER | MER | Term hit |
|---|---:|---:|---:|
| **whisper-large-v3** | **0.1030** | **0.2162** | **0.8082** |
| domain-turbo | 0.1585 | 0.3964 | 0.5068 |
| whisper-large-v3-turbo | 0.1717 | 0.3694 | 0.5753 |
| distil-large-v3 | 0.1835 | 0.4474 | 0.4384 |
| whisper-small-yue | 0.2845 | 0.5766 | 0.3425 |

## Why

large-v3 is best on all three A3 metrics, especially the clinically important
term-hit rate. turbo is retained for latency-sensitive use; the domain model is
kept for Cantonese data experiments.

## Scope / privacy

- Metrics are aggregate only; no case transcripts or audio are in the repo.
- Real gold data stays local and de-identified.
- A3 uses each model's `model_segments` once, filtered to usable gold intervals.
