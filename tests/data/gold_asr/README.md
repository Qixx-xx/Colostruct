# A2 gold package — public template

This directory intentionally contains only the **schema** and a placeholder.
The real `cases/*.json`, `manifest.json` and filled review template contain
clinical dictation and are kept local.

## Build locally

```powershell
python scripts/build_gold.py --audio-dir "...\Sample2\Diagnosis" --out-dir outputs/gold_build
python scripts/export_gold.py `
  --transcripts outputs/gold_build/transcripts.json `
  --audio-dir "...\Sample2\Diagnosis" `
  --out-dir tests/data/gold_asr `
  --language en
```

Then fill `review_template.csv` and apply:

```powershell
python scripts/apply_gold_review.py --gold-dir tests/data/gold_asr
python scripts/validate_gold.py --gold-dir tests/data/gold_asr
```

Only `accepted` / `edited` segments with a non-empty `final_text` enter A3.
Keep Cantonese/English verbatim; the reviewer fixes dictation errors only.

## Safety

- No audio, patient identifiers, hospital paths or report scans in git.
- Case IDs in this public directory are placeholders only; use your local
  de-identified IDs when generating a real package.
