"""Reproducible smoke runner for summary-report generation.

This script is intentionally separate from Streamlit.  It audits an existing
extraction against its source segments, calls the local Ollama model, and
persists the raw and validated outputs under an explicit output directory.

Example (case from the existing B experiments):
  python scripts/report_generation_demo.py \
    --segments "C:\...\pass_b_optimization_v1\inputs\36800.json" \
    --extraction "C:\...\pass_b_optimization_v1\extractions\36800.json" \
    --output-dir "C:\...\report_generation_smoke\36800" \
    --timeout 600
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.llm.client import OllamaClient, OllamaConfig  # noqa: E402
from core.llm.report_generation_v2 import generate_clinical_report_v2_trace as generate_clinical_report_trace  # noqa: E402
from core.pathology_schema import ColoStructExtraction  # noqa: E402
from core.validate import audit_extraction  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--segments", required=True)
    parser.add_argument("--extraction", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    segments = json.loads(Path(args.segments).read_text(encoding="utf-8"))
    extraction = ColoStructExtraction.model_validate(
        json.loads(Path(args.extraction).read_text(encoding="utf-8"))
    )
    audited = audit_extraction(extraction, segments)

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "source_segments.json").write_text(
        json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "audited_extraction.json").write_text(
        audited.model_dump_json(indent=2), encoding="utf-8"
    )

    config_kwargs = {"timeout_seconds": args.timeout}
    if args.model:
        config_kwargs["model"] = args.model
    client = OllamaClient(OllamaConfig(**config_kwargs))
    trace = generate_clinical_report_trace(segments, audited, client=client)

    (output / "raw_response.json").write_text(
        json.dumps(trace.raw_response, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "report.json").write_text(
        trace.report.model_dump_json(indent=2), encoding="utf-8"
    )
    (output / "metadata.json").write_text(
        json.dumps(
            {
                "model": trace.model,
                "elapsed_seconds": trace.elapsed_seconds,
                "source_segment_count": len(segments),
                "audited_has_block": audited.has_block,
                "report_schema_version": trace.report.schema_version,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"output_dir": str(output), "elapsed_seconds": trace.elapsed_seconds}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

