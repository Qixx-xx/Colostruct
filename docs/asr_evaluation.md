# A2 / A3 / A4 — ASR gold, evaluation and model selection

This directory contains the public, reproducible **tooling and aggregate
results** for the ASR work. Real gold transcripts, audio and report scans are
**not committed** because they contain clinical dictation; they stay local and
are de-identified before sharing.

## A2 — gold package tooling

The gold package is built in four steps:

1. `scripts/build_gold.py` runs the configured ASR models over the diagnosis
   audio and writes a multi-model transcript JSON.
2. `scripts/export_gold.py` turns the transcript JSON into one case JSON per
   audio plus `review_template.csv`.
3. A human reviewer fills `decision` / `final_text` / `notes` in the template;
   `scripts/apply_gold_review.py` writes those decisions back into the cases.
4. `scripts/validate_gold.py` checks schema, SHA-256, segment coverage and
   pending/excluded decisions.

The JSON schema is in `tests/data/gold_asr/schema.json`. Only the schema and
tooling are public; the actual `cases/*.json`, `manifest.json` and filled
review template are local.

Key rules:

- only `accepted` / `edited` segments with non-empty `final_text` are used by
  A3;
- `excluded` segments do not enter the metrics;
- keep Cantonese/English verbatim; the reviewer only fixes dictation errors,
  never rewrites clinical meaning.

## A3 — evaluation

`scripts/eval_asr.py` computes:

- **CER**: normalized character edit distance / reference characters;
- **MER**: English words + single Chinese characters + numbers as the mixed
  token unit;
- **term hit**: A1 `HOTWORDS.csv` PATH terms that occur in the reference and
  are also present in the hypothesis;
- optional `--predictions`, `--common-cases` and `--lexicon` for fair model
  comparisons.

It uses each model's `model_segments` once, filtered to usable gold intervals,
so adjacent 10-second windows are not double-counted.

## A4 — model decision

Formal gold aggregate (reviewed-only, `model_segments`):

| Model | Cases | CER | MER | Term hit |
|---|---:|---:|---:|---:|
| **whisper-large-v3** | 11 | **0.1077** | **0.2207** | **0.8214** |
| whisper-small-yue (baseline) | 12 | 0.2801 | 0.5775 | 0.3934 |

7 common cases (all timed models successful):

| Model | CER | MER | Term hit |
|---|---:|---:|---:|
| **whisper-large-v3** | **0.1030** | **0.2162** | **0.8082** |
| domain-turbo | 0.1585 | 0.3964 | 0.5068 |
| whisper-large-v3-turbo | 0.1717 | 0.3694 | 0.5753 |
| distil-large-v3 | 0.1835 | 0.4474 | 0.4384 |
| whisper-small-yue | 0.2845 | 0.5766 | 0.3425 |

Decision: **whisper-large-v3 is the primary ASR base**; turbo remains a speed
profile; domain-turbo is kept as a Cantonese candidate. Full discussion is in
`docs/asr_base_model_decision.md`; candidate inventory is in
`docs/asr_model_candidates.md`.

## Privacy

- Do not commit audio (`*.wma`, `*.mp3`, `*.wav`), report scans, filled review
  templates or case transcripts containing clinical content.
- The local gold directory is intentionally excluded from this PR. Use the
  tooling locally and share only aggregate metrics.
