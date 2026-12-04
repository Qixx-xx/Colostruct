"""Internal Summary-only entry point for frozen downstream payloads.

It never runs ASR, Pass A, Pass B, or Audit.  Default mode is validation-only;
``--execute`` is for a separately approved real Summary request and is not used
by automated tests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from core.llm.client import LLMError, OllamaClient, OllamaConfig
from core.llm.report_generation_v2 import generate_clinical_report_v2_trace as generate_clinical_report_trace
from core.pathology_schema import ColoStructExtraction
from core.tracing import PipelineTrace, detect_code_version


def _safe_error_message(exc: BaseException, limit: int = 300) -> str:
    """Keep exception text short; callers only raise safe validation messages."""
    text = " ".join(str(exc).strip().split())
    return text[:limit] or type(exc).__name__


def _failure_stage(exc: BaseException, calls: tuple[Any, ...]) -> str:
    if isinstance(exc, LLMError):
        if exc.kind == "timeout":
            return "http_response"
        if exc.kind in {"connection", "http_error"}:
            return "http_request"
        if exc.kind in {"invalid_http_json", "invalid_model_json", "empty_message", "json_not_object"}:
            return "model_output_parsing"
        return "model_request"
    message = _safe_error_message(exc).casefold()
    if "does not match report schema" in message:
        return "schema_validation"
    if "missing required sections" in message:
        return "final_validation"
    if "cites unknown source" in message or "cites unknown field" in message:
        return "safety_validation"
    if "flagged field" in message or "absent field" in message or "margin" in message:
        return "safety_validation"
    if (
        "insufficient audited fields" in message
        or "no safe section mapping" in message
        or "no section available" in message
    ):
        return "deterministic_repair"
    if "populated fields" in message or "canonical section" in message:
        return "final_validation"
    if calls:
        return "final_validation"
    return "request"


def _write_failure_artifacts(
    *,
    trace: PipelineTrace,
    target: Path,
    exc: BaseException,
    started: float,
    model: str,
    timeout_seconds: int,
    input_sha256: str,
    calls: tuple[Any, ...],
    client: OllamaClient,
) -> None:
    """Best-effort safe failure artifacts; never mask the original exception."""
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    failure_stage = _failure_stage(exc, calls)
    call_dicts = [call.to_dict() for call in calls]
    details = {
        "failure_stage": failure_stage,
        "error_type": type(exc).__name__,
        "safe_error": _safe_error_message(exc),
        "model_calls": len(calls) if calls else None,
        "fallback_used": len(calls) > 1,
        "calls": call_dicts,
        "section_provenance": None,
        "field_coverage": None,
        "detected_conflicts": None,
        "last_client_timing": dict(getattr(client, "last_timing", {}) or {}) or None,
    }
    trace.add_stage(
        stage_name="summary",
        status="failed",
        elapsed_ms=elapsed_ms,
        model=model,
        input_sha256=input_sha256,
        error_kind=getattr(exc, "kind", None) or failure_stage,
        fallback_used=bool(details["fallback_used"]),
        attempts=max(1, int(details["model_calls"] or 1)),
        notes=[f"failure_stage={failure_stage}"],
        details=details,
    )
    try:
        target.mkdir(parents=True, exist_ok=True)
        trace_path = trace.write(target / f"{trace.pipeline_run_id}.json")
        (target / "summary_failure.json").write_text(
            json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (target / "summary_failure_metadata.json").write_text(
            json.dumps(
                {
                    "request_id": trace.request_id,
                    "pipeline_run_id": trace.pipeline_run_id,
                    "input_sha256": input_sha256,
                    "code_version": trace.code_version,
                    "model": model,
                    "timeout_seconds": timeout_seconds,
                    "elapsed_ms": elapsed_ms,
                    "failure_stage": failure_stage,
                    "error_type": type(exc).__name__,
                    "error": _safe_error_message(exc),
                    "trace_path": str(trace_path),
                    "retry": False,
                    "raw_output_saved": False,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception:
        # Failure-trace persistence must never mask the original error.
        pass


DEFAULT_INPUT = Path(
    r"C:\Users\ASUS\OneDrive\Desktop\DSH工作区\colostruct_phase2b_36800\api_response_final.json"
)
DEFAULT_MANIFEST = Path(
    r"C:\Users\ASUS\OneDrive\Desktop\DSH工作区\colostruct_phase2b_36800\summary_only_input_manifest.json"
)


def build_summary_payload(api: dict[str, Any]) -> dict[str, Any]:
    """Build the canonical Summary-only input from a saved API response."""
    diagnosis = (api.get("diagnosis") or {}).get("data") or {}
    macro = (api.get("macro") or {}).get("data") or {}
    micro = (api.get("micro") or {}).get("data") or {}
    return {
        "diagnosis": {
            "clean_segments": diagnosis.get("clean_segments") or [],
            "fields": diagnosis.get("fields") or {},
            "override_logs": diagnosis.get("override_logs") or [],
            "has_block": bool(diagnosis.get("has_block", False)),
        },
        "macro": {"clean_segments": macro.get("clean_segments") or []},
        "micro": {"clean_segments": micro.get("clean_segments") or []},
    }


def canonical_sha(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_summary_payload(
    payload: dict[str, Any],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    expected = manifest.get("expected") or {}
    diagnosis = payload["diagnosis"]
    macro = payload["macro"]
    micro = payload["micro"]

    counts = {
        "diagnosis_segments": len(diagnosis["clean_segments"]),
        "macro_segments": len(macro["clean_segments"]),
        "micro_segments": len(micro["clean_segments"]),
    }
    for key, value in counts.items():
        if value != expected.get(key):
            raise ValueError(f"count mismatch: {key}={value}, expected {expected.get(key)}")

    for label, segments in (
        ("diagnosis", diagnosis["clean_segments"]),
        ("macro", macro["clean_segments"]),
        ("micro", micro["clean_segments"]),
    ):
        ids = [str(segment.get("segment_id", "")).strip() for segment in segments]
        if any(not segment_id for segment_id in ids):
            raise ValueError(f"{label}: empty segment_id")
        if len(set(ids)) != len(ids):
            raise ValueError(f"{label}: duplicate segment_id")
        if any(not isinstance(segment.get("text"), str) for segment in segments):
            raise ValueError(f"{label}: text must be a string")

    actual_sha = canonical_sha(payload)
    if actual_sha != expected.get("payload_sha256"):
        raise ValueError(
            f"payload SHA-256 mismatch: actual={actual_sha}, "
            f"expected={expected.get('payload_sha256')}"
        )
    return {
        "counts": counts,
        "payload_sha256": actual_sha,
        "segment_ids_unique": True,
    }


def run_summary(
    *,
    input_path: Path,
    manifest_path: Path,
    execute: bool = False,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate frozen input; optionally execute exactly one Summary model call."""
    api = json.loads(input_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload = build_summary_payload(api)
    validation = validate_summary_payload(payload, manifest)

    plan = {
        "mode": "summary_only",
        "execute": execute,
        "input_path": str(input_path),
        "manifest_path": str(manifest_path),
        "counts": validation["counts"],
        "payload_sha256": validation["payload_sha256"],
        "planned_model_calls": 1 if execute else 0,
        "modules_not_run": ["asr", "pass_a", "pass_b", "audit"],
    }
    if not execute:
        return plan

    diagnosis = payload["diagnosis"]
    extraction = ColoStructExtraction.model_validate(
        {
            "fields": diagnosis["fields"],
            "override_logs": diagnosis["override_logs"],
            "has_block": diagnosis["has_block"],
        }
    )
    config = OllamaConfig.from_env()
    timeout_seconds = max(config.timeout_seconds, 600)
    client = OllamaClient(
        OllamaConfig(
            base_url=config.base_url,
            model=config.model,
            timeout_seconds=timeout_seconds,
            temperature=config.temperature,
            keep_alive=config.keep_alive,
            think=config.think,
        )
    )
    trace = PipelineTrace(
        code_version=detect_code_version(),
        case_metadata={
            "report_id": "36800",
            "mapping_confidence": manifest.get("mapping_confidence"),
            "clinical_gold": bool(manifest.get("clinical_gold", False)),
            "input_sha256": validation["payload_sha256"],
            "summary_only": True,
        },
    )
    target = (out_dir or (input_path.parent / "summary_only_runs")).resolve()
    started = time.perf_counter()
    try:
        report_trace = generate_clinical_report_trace(
            diagnosis["clean_segments"],
            extraction,
            macro_segments=payload["macro"]["clean_segments"],
            micro_segments=payload["micro"]["clean_segments"],
            client=client,
        )
    except Exception as exc:
        calls = getattr(exc, "report_model_call_traces", ())
        _write_failure_artifacts(
            trace=trace,
            target=target,
            exc=exc,
            started=started,
            model=config.model,
            timeout_seconds=timeout_seconds,
            input_sha256=validation["payload_sha256"],
            calls=tuple(calls),
            client=client,
        )
        raise
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    report_data = report_trace.report.model_dump(mode="json")
    # Downstream adapter: expose provenance alongside the summary response so
    # Task 15A can distinguish model output from source-text fallback without
    # changing the v2 generation schema.
    report_data["section_provenance"] = {
        item.heading: item.source for item in report_trace.section_provenance
    }
    details = {
        "model_calls": report_trace.model_calls,
        "fallback_used": report_trace.fallback_used,
        "fallback_reason": report_trace.fallback_reason,
        "final_assembly_mode": report_trace.final_assembly_mode,
        "calls": [call.to_dict() for call in report_trace.model_call_traces],
        "section_provenance": [
            item.to_dict() for item in report_trace.section_provenance
        ],
        "field_coverage": report_trace.field_coverage,
        "detected_conflicts": list(report_trace.detected_conflicts),
    }
    trace.add_stage(
        stage_name="summary",
        status="success",
        elapsed_ms=elapsed_ms,
        model=config.model,
        prompt_sha256=(
            report_trace.model_call_traces[0].prompt_sha256
            if report_trace.model_call_traces
            else None
        ),
        input_sha256=validation["payload_sha256"],
        output_sha256=canonical_sha(report_data),
        fallback_used=report_trace.fallback_used,
        attempts=max(1, report_trace.model_calls),
        details=details,
    )
    target.mkdir(parents=True, exist_ok=True)
    trace_path = trace.write(target / f"{trace.pipeline_run_id}.json")
    (target / "summary_only_response.json").write_text(
        json.dumps(report_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (target / "summary_only_metadata.json").write_text(
        json.dumps(
            {
                "request_id": trace.request_id,
                "pipeline_run_id": trace.pipeline_run_id,
                "input_path": str(input_path),
                "input_sha256": validation["payload_sha256"],
                "code_version": trace.code_version,
                "model": config.model,
                "timeout_seconds": timeout_seconds,
                "elapsed_ms": elapsed_ms,
                "trace_path": str(trace_path),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        **plan,
        "request_id": trace.request_id,
        "pipeline_run_id": trace.pipeline_run_id,
        "trace_path": str(trace_path),
        "summary": report_data,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="send exactly one real Summary request (requires explicit approval)",
    )
    args = parser.parse_args()
    try:
        result = run_summary(
            input_path=args.input,
            manifest_path=args.manifest,
            execute=args.execute,
            out_dir=args.out,
        )
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"status": "ok", "result": result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

