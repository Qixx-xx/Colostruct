"""FastAPI gateway for the ColoStruct backend.

This module is the only file added for the front-end/back-end split. ``core/``
and ``ui/`` are treated as read-only dependencies.

Contract implemented for the Streamlit front end (``ui/upload_panel.py``):

    POST http://127.0.0.1:8000/api/process
    multipart/form-data, any subset of:
        diag_audio  -> diagnosis pipeline (real ASR -> Pass A -> Pass B -> audit)
        macro_audio -> speech-to-text only
        micro_audio -> speech-to-text only

    JSON response (always well formed, even on failure):
        {
          "status": "success" | "partial" | "failed",
          "error": str | null,
          "diagnosis": {"status": "success"|"failed"|"not_uploaded", "data": {...}|null, "error": str|null},
          "macro":     {...same shape...},
          "micro":     {...same shape...},
          "summary_report": {"status": "success"|"failed"|"not_requested", "data": {...}|null, "error": str|null}
        }

Safety rules followed here:
* every request is wrapped in try/except, per-stage and global;
* uploaded bytes go to a per-request temporary directory removed in ``finally``;
* CORS is open because the page is served from a different port (8501);
* pipeline/model work is serialised with a lock (Whisper is not thread-safe);
* every step logs, so the front end's "stuck" point is visible in the console.

Run from the repository root::

    python api.py
    # or
    python -m uvicorn api:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from core.ehr import EHRAdapter, EHRConfig, EHRNotConfigured
from core.ehr.client import EHRClientError
from core.tracing import (
    PipelineTrace,
    hash_file,
    hash_payload,
    hash_text,
    utc_now,
)
from core.llm.report_prompts import REPORT_SYSTEM

PROJECT_ROOT = Path(__file__).resolve().parent

# Load local configuration before anything from core/ reads the environment.
load_dotenv(PROJECT_ROOT / ".env")


def _configure_windows_cuda_dlls() -> None:
    """Make pip-installed NVIDIA DLLs visible to a bare ``python api.py``.

    conda shells often have these directories on PATH; a Windows shortcut or
    service does not. Adding the site-packages/nvidia directories avoids the
    ``cublas64_12.dll is not found`` error for faster-whisper/CT2.
    """
    if os.name != "nt":
        return
    nvidia = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas/bin", "cudnn/bin", "cuda_runtime/bin", "cufft/bin"):
        directory = nvidia / sub
        if not directory.is_dir():
            continue
        try:
            os.add_dll_directory(str(directory))
        except (AttributeError, OSError):
            pass
        current = os.environ.get("PATH", "")
        if str(directory) not in current:
            os.environ["PATH"] = str(directory) + os.pathsep + current


_configure_windows_cuda_dlls()

# core.pipeline resolves a relative STORAGE_DIR against the process CWD. Anchor
# it to the repository so ``uvicorn api:app`` behaves the same from any folder.
_storage_setting = os.environ.get("STORAGE_DIR", "").strip()
if _storage_setting and not Path(_storage_setting).expanduser().is_absolute():
    os.environ["STORAGE_DIR"] = str((PROJECT_ROOT / _storage_setting).resolve())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("colostruct.api")

#: Serialise pipeline work: one Whisper model + one Ollama server.
_PIPELINE_LOCK = threading.Lock()

#: Lazily-created ASR engine, reused across requests (model load is ~6 s).
_ASR_ENGINE: Any = None

#: Accepted upload suffixes; anything else is stored with a neutral suffix.
_ALLOWED_SUFFIXES = {".wav", ".mp3", ".wma", ".m4a", ".flac", ".aac", ".ogg", ".webm"}

app = FastAPI(
    title="ColoStruct Backend API",
    version="1.0.0",
    description="ASR -> Pass A -> Pass B -> validation gateway for the ColoStruct front end.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _error_text(exc: BaseException, limit: int = 500) -> str:
    """Return a short, log-safe description of an exception."""
    message = str(exc).strip() or exc.__class__.__name__
    text = f"{exc.__class__.__name__}: {message}"
    return text[:limit]


def _module(status: str, data: Any = None, error: str | None = None) -> dict:
    return {"status": status, "data": data, "error": error}


def _pipeline_audio_dir() -> Path:
    """Return the directory core.pipeline writes stitched audio into."""
    from core.pipeline import STORAGE_AUDIO_DIR

    return Path(STORAGE_AUDIO_DIR).resolve()


def _trace_dir() -> Path:
    """Runtime-only trace directory; never inside tracked source directories."""
    configured = os.getenv("COLOSTRUCT_TRACE_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return (PROJECT_ROOT / "storage" / "traces").resolve()


def _public_audio_url(request: Request, file_path: str) -> str:
    """Turn a local stitched-audio path into a URL the browser can play."""
    if not file_path:
        return ""
    try:
        relative = Path(file_path).resolve().relative_to(_pipeline_audio_dir())
    except (ValueError, OSError):
        return file_path
    base = str(request.base_url).rstrip("/")
    return f"{base}/storage/audio/{relative.as_posix()}"


def _persist_transcription_audio(source: Path, case: str, input_hash: str) -> Path:
    """Normalise macro/micro audio into a persisted, browser-playable WAV.

    Diagnosis already persists its stitched timeline.  Macro/micro used to
    return ``audio_url=""`` because the upload lived in the per-request temp
    directory.  Persisting a normalised copy fixes playback without changing
    the ASR text contract.
    """
    from core.audio_merge import merge_audio_segments
    from core.pipeline import STORAGE_AUDIO_DIR

    case_id = f"{case}-{input_hash[:12]}"
    target_dir = Path(STORAGE_AUDIO_DIR) / case_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "stitched.wav"
    merge_audio_segments([str(source)], str(target))
    return target


def _audio_url_for_path(path: Path, request: Request | None) -> str:
    """Return an absolute URL when a request exists, otherwise a relative one."""
    if request is not None:
        return _public_audio_url(request, str(path))
    try:
        relative = path.resolve().relative_to(_pipeline_audio_dir())
    except (ValueError, OSError):
        return ""
    return f"/storage/audio/{relative.as_posix()}"


def _save_upload(upload: UploadFile, directory: Path, stem: str) -> Path:
    """Write one UploadFile to disk and return its absolute path."""
    raw_name = upload.filename or ""
    suffix = Path(raw_name).suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        suffix = ".wav"
    target = directory / f"{stem}{suffix}"

    size = 0
    with target.open("wb") as handle:
        while True:
            chunk = upload.file.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            handle.write(chunk)

    if size == 0:
        raise ValueError(f"uploaded file for '{stem}' is empty")

    logger.info(
        "saved upload | field=%s original=%r bytes=%d -> %s",
        stem,
        raw_name,
        size,
        target.name,
    )
    return target


def _get_engine() -> Any:
    """Return the cached real ASR engine (created once, reused per request)."""
    global _ASR_ENGINE
    if _ASR_ENGINE is None:
        from core.pipeline import _build_real_asr_engine

        logger.info(
            "building ASR engine | backend=%s model=%s device=%s",
            os.environ.get("COLOSTRUCT_ASR_BACKEND", "faster-whisper"),
            (
                os.environ.get("ASR_MODEL")
                if (os.environ.get("COLOSTRUCT_ASR_BACKEND") or "").lower()
                not in {"hf", "huggingface", "transformers"}
                else os.environ.get("WHISPER_MODEL_PATH")
                or os.environ.get("WHISPER_MODEL_ID", "<default>")
            ),
            os.environ.get("WHISPER_DEVICE") or os.environ.get("ASR_DEVICE", "cpu"),
        )
        _ASR_ENGINE = _build_real_asr_engine()
        logger.info("ASR engine ready and cached")
    else:
        logger.info("reusing cached ASR engine")
    return _ASR_ENGINE


def _run_diagnosis(
    engine: Any,
    path: Path,
    request: Request,
    trace: PipelineTrace | None = None,
) -> dict:
    """Run the full real pipeline for the diagnosis audio."""
    from core.pipeline import process_case_real

    started = time.perf_counter()
    logger.info("pipeline start | case=diagnosis | input=%s", path.name)
    payload = process_case_real([str(path)], asr_engine=engine, trace=trace)
    payload["audio_url"] = _public_audio_url(request, str(payload.get("audio_url", "")))
    logger.info(
        "pipeline done | case=diagnosis | segments=%d fields=%d has_block=%s elapsed=%.1fs",
        len(payload.get("clean_segments") or []),
        len(payload.get("fields") or {}),
        payload.get("has_block"),
        time.perf_counter() - started,
    )
    return _module("success", payload)


def _run_transcription(
    engine: Any,
    path: Path,
    case: str,
    *,
    request: Request | None = None,
    trace: PipelineTrace | None = None,
) -> dict:
    """Speech-to-text only (macro / micro sections)."""
    from core import cleanup
    from core.asr_adapter import adapt_asr_result

    started = time.perf_counter()
    started_at = utc_now()
    input_hash = hash_file(path)
    logger.info("pipeline start | case=%s | input=%s", case, path.name)
    try:
        result = engine.transcribe(str(path))
    except Exception as exc:
        if trace is not None:
            trace.add_stage(
                stage_name=f"asr_{case}",
                status="failed",
                started_at=started_at,
                elapsed_ms=int(round((time.perf_counter() - started) * 1000)),
                input_sha256=input_hash,
                error_kind=type(exc).__name__,
            )
        raise
    if result.status == "failed":
        if trace is not None:
            trace.add_stage(
                stage_name=f"asr_{case}",
                status="failed",
                started_at=started_at,
                elapsed_ms=int(round((time.perf_counter() - started) * 1000)),
                model=getattr(result, "model", None),
                input_sha256=input_hash,
                output_sha256=hash_payload(result.model_dump(mode="json")),
                error_kind=result.error_code or "asr_failed",
            )
        raise RuntimeError(f"ASR failed ({result.error_code or 'unknown error'})")

    adapted = adapt_asr_result(result)
    segments = cleanup.clean_transcript(adapted.segments)
    if not segments:
        raise RuntimeError("ASR produced no usable speech")

    text = " ".join(str(segment.get("text", "")).strip() for segment in segments).strip()
    try:
        persisted_audio = _persist_transcription_audio(path, case, input_hash)
        audio_url = _audio_url_for_path(persisted_audio, request)
    except Exception as exc:  # playback is useful, not a reason to sink ASR
        logger.warning(
            "could not persist %s audio for playback: %s: %s",
            case,
            type(exc).__name__,
            exc,
        )
        audio_url = ""

    data = {
        # Persisted 16 kHz mono WAV; served by GET /storage/audio/...
        "audio_url": audio_url,
        "clean_segments": segments,
        "text": text,
    }
    if trace is not None:
        trace.add_stage(
            stage_name=f"asr_{case}",
            status=result.status,
            started_at=started_at,
            elapsed_ms=int(round((time.perf_counter() - started) * 1000)),
            model=getattr(result, "model", None),
            input_sha256=input_hash,
            output_sha256=hash_payload(result.model_dump(mode="json")),
            error_kind=getattr(result, "error_code", None),
        )
    logger.info(
        "pipeline done | case=%s | segments=%d chars=%d elapsed=%.1fs",
        case,
        len(segments),
        len(text),
        time.perf_counter() - started,
    )
    return _module("success", data)


def _run_summary(
    diagnosis_data: dict,
    macro_data: dict | None = None,
    micro_data: dict | None = None,
    *,
    trace: PipelineTrace | None = None,
    parent_stage_run_id: str | None = None,
) -> dict:
    """Generate the optional summary report from audited diagnosis data.

    Macro/Micro are optional independent sources.  They are passed separately
    to the report module so their segment IDs can be namespaced; they are not
    merged into the diagnosis field evidence.
    A summary failure must never replace or discard the diagnosis payload.
    """
    from core.llm.client import OllamaClient, OllamaConfig
    from core.llm.report_generation_v2 import generate_clinical_report_v2_trace as generate_clinical_report_trace
    from core.pathology_schema import ColoStructExtraction

    started = time.perf_counter()
    started_at = utc_now()
    input_hash = hash_payload(
        {
            "diagnosis": diagnosis_data,
            "macro": macro_data,
            "micro": micro_data,
        }
    )
    prompt_hash = hash_text(REPORT_SYSTEM)

    segments = diagnosis_data.get("clean_segments") or []
    fields = diagnosis_data.get("fields") or {}
    if not segments or not fields:
        if trace is not None:
            trace.add_stage(
                stage_name="summary",
                status="failed",
                started_at=started_at,
                elapsed_ms=int(round((time.perf_counter() - started) * 1000)),
                parent_stage_run_id=parent_stage_run_id,
                prompt_sha256=prompt_hash,
                input_sha256=input_hash,
                error_kind="missing_input",
            )
        raise ValueError("diagnosis has no clean segments or fields for report generation")

    extraction = ColoStructExtraction.model_validate(
        {
            "fields": fields,
            "override_logs": diagnosis_data.get("override_logs") or [],
            "has_block": bool(diagnosis_data.get("has_block", False)),
        }
    )
    macro_segments = (macro_data or {}).get("clean_segments") or []
    micro_segments = (micro_data or {}).get("clean_segments") or []

    # The summary prompt is larger than a single Pass B prompt.  Do not use
    # the generic 180s request default: a CPU-hosted qwen can legitimately take
    # several minutes, and a timeout here must not look like a diagnosis failure.
    config = OllamaConfig.from_env()
    timeout_seconds = max(config.timeout_seconds, 600)
    report_client = OllamaClient(
        OllamaConfig(
            base_url=config.base_url,
            model=config.model,
            timeout_seconds=timeout_seconds,
            temperature=config.temperature,
            keep_alive=config.keep_alive,
            think=config.think,
        )
    )
    try:
        report_trace = generate_clinical_report_trace(
            segments,
            extraction,
            macro_segments=macro_segments,
            micro_segments=micro_segments,
            client=report_client,
        )
    except Exception as exc:
        if trace is not None:
            call_traces = getattr(exc, "report_model_call_traces", ())
            failure_details = (
                {
                    "model_calls": len(call_traces),
                    "fallback_used": len(call_traces) > 1,
                    "calls": [call.to_dict() for call in call_traces],
                }
                if call_traces
                else {}
            )
            trace.add_stage(
                stage_name="summary",
                status="failed",
                started_at=started_at,
                elapsed_ms=int(round((time.perf_counter() - started) * 1000)),
                parent_stage_run_id=parent_stage_run_id,
                model=config.model,
                prompt_sha256=prompt_hash,
                input_sha256=input_hash,
                error_kind=getattr(exc, "kind", None)
                or (
                    "report_schema"
                    if type(exc).__name__ == "ReportGenerationError"
                    else "unknown"
                ),
                fallback_used=bool(failure_details.get("fallback_used", False)),
                attempts=max(1, int(failure_details.get("model_calls", 1))),
                notes=["safe report-stage error classification"],
                details=failure_details,
            )
        raise
    data = report_trace.report.model_dump(mode="json")
    # Downstream adapter: preserve per-section provenance in the public data
    # shape so the UI can distinguish model output from source-text fallback.
    # This does not change report generation or safety validation.
    data["section_provenance"] = {
        item.heading: item.source for item in report_trace.section_provenance
    }
    if trace is not None:
        summary_details = {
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
            started_at=started_at,
            elapsed_ms=int(round((time.perf_counter() - started) * 1000)),
            parent_stage_run_id=parent_stage_run_id,
            model=config.model,
            prompt_sha256=prompt_hash,
            input_sha256=input_hash,
            output_sha256=hash_payload(data),
            fallback_used=report_trace.fallback_used,
            attempts=max(1, report_trace.model_calls),
            notes=[f"final_assembly_mode={report_trace.final_assembly_mode}"],
            details=summary_details,
        )
    return data


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
@app.get("/api/health")
def health() -> dict:
    """Lightweight liveness probe; never loads a model."""
    backend = (os.environ.get("COLOSTRUCT_ASR_BACKEND") or "faster-whisper").strip().lower()
    if backend in {"hf", "huggingface", "transformers"}:
        asr_model = os.environ.get("WHISPER_MODEL_PATH") or os.environ.get("WHISPER_MODEL_ID")
    else:
        asr_model = os.environ.get("ASR_MODEL")
    return {
        "status": "ok",
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "storage_audio_dir": str(_pipeline_audio_dir()),
        "asr_backend": backend,
        "asr_model": asr_model,
        "asr_word_timestamps": (os.environ.get("ASR_WORD_TIMESTAMPS") or "0").strip().lower()
        in {"1", "true", "yes", "on"},
        "asr_vad_filter": (os.environ.get("ASR_VAD_FILTER") or "1").strip().lower()
        in {"1", "true", "yes", "on"},
    }


class EHREnvelope(BaseModel):
    case_id: str = Field(min_length=1)
    payload: dict[str, Any]
    patient_id: str | None = None
    accession: str | None = None
    specimen_id: str | None = None


@app.get("/api/ehr/health")
def ehr_health() -> dict[str, Any]:
    return EHRAdapter(EHRConfig.from_env()).health()


@app.get("/api/ehr/orders")
def ehr_orders(patient_id: str | None = None, status: str = "active") -> dict[str, Any]:
    try:
        return EHRAdapter(EHRConfig.from_env()).fetch_orders(
            patient_id=patient_id, status=status
        )
    except EHRNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except EHRClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/ehr/preview")
def ehr_preview(body: EHREnvelope) -> dict[str, Any]:
    """Build a FHIR R4 preview; never writes to the EHR."""
    return EHRAdapter(EHRConfig.from_env()).preview(
        case_id=body.case_id,
        payload=body.payload,
        patient_id=body.patient_id,
        accession=body.accession,
        specimen_id=body.specimen_id,
    )


@app.post("/api/ehr/export")
def ehr_export(body: EHREnvelope) -> dict[str, Any]:
    """Export a preliminary draft if explicitly enabled; otherwise dry-run."""
    try:
        return EHRAdapter(EHRConfig.from_env()).export_draft(
            case_id=body.case_id,
            payload=body.payload,
            patient_id=body.patient_id,
            accession=body.accession,
            specimen_id=body.specimen_id,
        )
    except EHRNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except EHRClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/storage/audio/{case_dir}/{filename}")
def get_stitched_audio(case_dir: str, filename: str) -> FileResponse:
    """Serve stitched audio so the front end timeline can play it."""
    base = _pipeline_audio_dir()
    target = (base / case_dir / filename).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=404, detail="audio not found") from None
    if not target.is_file():
        raise HTTPException(status_code=404, detail="audio not found")
    return FileResponse(target)


@app.post("/api/process")
def process_audio(
    request: Request,
    diag_audio: UploadFile | None = File(default=None),
    macro_audio: UploadFile | None = File(default=None),
    micro_audio: UploadFile | None = File(default=None),
    generate_summary: bool = Form(default=False),
) -> JSONResponse:
    """Accept up to three audio files and return the front-end payload.

    ``generate_summary=true`` adds an independent ``summary_report`` module.
    It never changes the existing diagnosis/macro/micro contract.
    """
    started = time.perf_counter()
    trace = PipelineTrace()
    logger.info(
        "request received | POST /api/process | request_id=%s pipeline_run_id=%s "
        "diag=%s macro=%s micro=%s summary=%s",
        trace.request_id,
        trace.pipeline_run_id,
        getattr(diag_audio, "filename", None),
        getattr(macro_audio, "filename", None),
        getattr(micro_audio, "filename", None),
        generate_summary,
    )

    response: dict[str, Any] = {
        "status": "success",
        "error": None,
        "diagnosis": _module("not_uploaded"),
        "macro": _module("not_uploaded"),
        "micro": _module("not_uploaded"),
        "summary_report": _module("not_requested"),
    }

    requested: dict[str, UploadFile] = {}
    if diag_audio is not None:
        requested["diagnosis"] = diag_audio
    if macro_audio is not None:
        requested["macro"] = macro_audio
    if micro_audio is not None:
        requested["micro"] = micro_audio

    workdir = Path(tempfile.mkdtemp(prefix="colostruct-api-"))
    logger.info("temp workspace | %s", workdir)
    saved: dict[str, Path] = {}

    try:
        if not requested:
            raise ValueError(
                "no audio file provided; send diag_audio, macro_audio or micro_audio"
            )

        for case, upload in requested.items():
            saved[case] = _save_upload(upload, workdir, case)

        # Model work is serialised; one request at a time is plenty for a
        # single clinician workstation and avoids concurrent model loads.
        with _PIPELINE_LOCK:
            engine = _get_engine()

            for case, path in saved.items():
                try:
                    if case == "diagnosis":
                        response[case] = _run_diagnosis(
                            engine, path, request, trace=trace
                        )
                    else:
                        response[case] = _run_transcription(
                            engine, path, case, request=request, trace=trace
                        )
                except Exception as exc:  # one bad module must not sink the rest
                    logger.exception("stage failed | case=%s", case)
                    response[case] = _module("failed", None, _error_text(exc))

            if generate_summary:
                if response["diagnosis"]["status"] != "success":
                    trace.add_stage(
                        stage_name="summary",
                        status="failed",
                        error_kind="missing_diagnosis",
                        notes=["summary requires successful diagnosis"],
                    )
                    response["summary_report"] = _module(
                        "failed",
                        None,
                        "summary report requires a successful diagnosis module",
                    )
                else:
                    try:
                        logger.info("summary report start")
                        macro_data = (
                            response["macro"]["data"]
                            if response["macro"]["status"] == "success"
                            else None
                        )
                        micro_data = (
                            response["micro"]["data"]
                            if response["micro"]["status"] == "success"
                            else None
                        )
                        summary_data = _run_summary(
                            response["diagnosis"]["data"],
                            macro_data,
                            micro_data,
                            trace=trace,
                            parent_stage_run_id=(
                                trace.stage_id("audit")
                                or trace.stage_id("pass_b")
                                or trace.stage_id("pass_a")
                            ),
                        )
                        response["summary_report"] = _module("success", summary_data)
                        logger.info(
                            "summary report done | sections=%d",
                            len((summary_data or {}).get("sections") or []),
                        )
                    except Exception as exc:
                        logger.exception("summary report failed")
                        response["summary_report"] = _module(
                            "failed", None, _error_text(exc)
                        )
            else:
                trace.add_stage(
                    stage_name="summary",
                    status="skipped",
                    notes=["not_requested"],
                )
    except Exception as exc:  # unhandled setup/validation error
        logger.exception("request failed before/around pipeline")
        response["error"] = _error_text(exc)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        logger.info("temp workspace removed | %s", workdir.name)

    requested_states = [response[case]["status"] for case in saved]
    failed = [state for state in requested_states if state == "failed"]
    succeeded = [state for state in requested_states if state == "success"]
    if failed and succeeded:
        response["status"] = "partial"
    elif failed:
        response["status"] = "failed"
    elif succeeded:
        response["status"] = "success"
    else:
        response["status"] = "failed"

    if response["error"] is None and failed:
        response["error"] = next(
            response[case]["error"] for case in saved if response[case]["status"] == "failed"
        )

    if generate_summary and response["summary_report"]["status"] == "failed":
        if response["status"] == "success":
            response["status"] = "partial"
        if response["error"] is None:
            response["error"] = response["summary_report"]["error"]

    trace_path: Path | None = None
    try:
        trace_path = trace.write(_trace_dir() / f"{trace.pipeline_run_id}.json")
        logger.info(
            "trace artifact written | request_id=%s pipeline_run_id=%s path=%s stages=%d",
            trace.request_id,
            trace.pipeline_run_id,
            trace_path,
            len(trace.stages),
        )
    except Exception:
        # Tracing must never break the clinical pipeline or the response.
        logger.exception(
            "trace artifact write failed | pipeline_run_id=%s",
            trace.pipeline_run_id,
        )

    elapsed = time.perf_counter() - started
    logger.info(
        "response ready | status=%s diagnosis=%s macro=%s micro=%s summary=%s elapsed=%.2fs",
        response["status"],
        response["diagnosis"]["status"],
        response["macro"]["status"],
        response["micro"]["status"],
        response["summary_report"]["status"],
        elapsed,
    )
    return JSONResponse(status_code=200, content=response)


@app.exception_handler(Exception)
def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    """Last-resort handler: never let uvicorn return a non-JSON crash."""
    logger.exception("unhandled exception | path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "status": "failed",
            "error": _error_text(exc),
            "diagnosis": None,
            "macro": None,
            "micro": None,
        },
    )


if __name__ == "__main__":
    import uvicorn

    # Bind address is configuration, not code: 127.0.0.1 for a single-machine
    # demo, 0.0.0.0 only when another machine must reach this API over a
    # trusted network (that exposes clinical audio, so it stays opt-in).
    api_host = os.environ.get("API_HOST", "127.0.0.1").strip() or "127.0.0.1"
    try:
        api_port = int(os.environ.get("API_PORT", "8000"))
    except ValueError:
        api_port = 8000

    logger.info(
        "starting ColoStruct API | cwd=%s | host=%s port=%d | ollama=%s | model=%s",
        Path.cwd(),
        api_host,
        api_port,
        os.environ.get("COLOSTRUCT_OLLAMA_URL", "http://127.0.0.1:11434"),
        os.environ.get("COLOSTRUCT_LLM_MODEL", "qwen3:8b"),
    )
    uvicorn.run(app, host=api_host, port=api_port)
