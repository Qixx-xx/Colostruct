"""Safe, lightweight pipeline tracing for ColoStruct.

Trace records contain metadata only: no patient text, prompt text, or raw model
responses.  They are written to the runtime storage directory, not to the repo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any
import uuid


TRACE_SCHEMA_VERSION = "pipeline_trace/v1"


def new_request_id() -> str:
    return "req-" + uuid.uuid4().hex


def new_pipeline_run_id() -> str:
    return "pipe-" + uuid.uuid4().hex


def new_stage_run_id() -> str:
    return "stage-" + uuid.uuid4().hex


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_payload(value: Any) -> str:
    """Stable SHA-256 of a JSON-serializable value (metadata/hashes only)."""
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_file(path: str | Path) -> str | None:
    """Hash a file without loading it all in memory; missing files return None."""
    try:
        digest = hashlib.sha256()
        with Path(path).open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def detect_code_version() -> str:
    """Best-effort HEAD without assuming a normal checkout layout."""
    env = os.getenv("COLOSTRUCT_CODE_VERSION", "").strip()
    if env:
        return env
    try:
        root = Path(__file__).resolve().parents[1]  # core/tracing.py -> repo
        git_path = root / ".git"
        if git_path.is_file():
            content = git_path.read_text(encoding="utf-8").strip()
            if not content.startswith("gitdir:"):
                return "unknown"
            raw_git_dir = Path(content.split(":", 1)[1].strip())
            git_path = raw_git_dir if raw_git_dir.is_absolute() else root / raw_git_dir

        head = (git_path / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head[:40]

        ref = head.split(":", 1)[1].strip()
        # A linked worktree has HEAD in .git/worktrees/<name>, while refs live
        # in the common git dir two levels above.  A normal checkout uses the
        # same dir for both.
        common_git = git_path
        if git_path.parent.name == "worktrees":
            common_git = git_path.parent.parent

        for base in (git_path, common_git):
            ref_path = base / ref
            if ref_path.is_file():
                return ref_path.read_text(encoding="utf-8").strip()[:40]
            packed = base / "packed-refs"
            if packed.is_file():
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if line and not line.startswith("#") and line.endswith(ref):
                        return line.split()[0][:40]
        return "unknown"
    except Exception:
        return "unknown"


@dataclass
class StageTrace:
    stage_name: str
    stage_run_id: str
    pipeline_run_id: str
    parent_stage_run_id: str | None
    status: str
    started_at: str
    elapsed_ms: int
    model: str | None = None
    prompt_sha256: str | None = None
    input_sha256: str | None = None
    output_sha256: str | None = None
    code_version: str = "unknown"
    error_kind: str | None = None
    fallback_used: bool = False
    attempts: int = 1
    notes: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage_name": self.stage_name,
            "stage_run_id": self.stage_run_id,
            "pipeline_run_id": self.pipeline_run_id,
            "parent_stage_run_id": self.parent_stage_run_id,
            "status": self.status,
            "started_at": self.started_at,
            "elapsed_ms": self.elapsed_ms,
            "model": self.model,
            "prompt_sha256": self.prompt_sha256,
            "input_sha256": self.input_sha256,
            "output_sha256": self.output_sha256,
            "code_version": self.code_version,
            "error_kind": self.error_kind,
            "fallback_used": self.fallback_used,
            "attempts": self.attempts,
            "notes": list(self.notes),
            "details": dict(self.details),
        }


class PipelineTrace:
    """One request's stage trace.  Safe to serialize; never contains source text."""

    def __init__(
        self,
        *,
        request_id: str | None = None,
        pipeline_run_id: str | None = None,
        code_version: str | None = None,
        case_metadata: dict[str, Any] | None = None,
    ) -> None:
        self.request_id = request_id or new_request_id()
        self.pipeline_run_id = pipeline_run_id or new_pipeline_run_id()
        self.code_version = code_version or detect_code_version()
        self.created_at = utc_now()
        self.case_metadata = dict(case_metadata or {})
        self.stages: list[StageTrace] = []

    def add_stage(
        self,
        *,
        stage_name: str,
        status: str,
        started_at: str | None = None,
        elapsed_ms: int = 0,
        parent_stage_run_id: str | None = None,
        model: str | None = None,
        prompt_sha256: str | None = None,
        input_sha256: str | None = None,
        output_sha256: str | None = None,
        error_kind: str | None = None,
        fallback_used: bool = False,
        attempts: int = 1,
        notes: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> str:
        stage = StageTrace(
            stage_name=stage_name,
            stage_run_id=new_stage_run_id(),
            pipeline_run_id=self.pipeline_run_id,
            parent_stage_run_id=parent_stage_run_id,
            status=status,
            started_at=started_at or utc_now(),
            elapsed_ms=max(0, int(elapsed_ms)),
            model=model,
            prompt_sha256=prompt_sha256,
            input_sha256=input_sha256,
            output_sha256=output_sha256,
            code_version=self.code_version,
            error_kind=error_kind,
            fallback_used=fallback_used,
            attempts=attempts,
            notes=notes or [],
            details=details or {},
        )
        self.stages.append(stage)
        return stage.stage_run_id

    def stage_id(self, stage_name: str) -> str | None:
        for stage in reversed(self.stages):
            if stage.stage_name == stage_name:
                return stage.stage_run_id
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": TRACE_SCHEMA_VERSION,
            "request_id": self.request_id,
            "pipeline_run_id": self.pipeline_run_id,
            "code_version": self.code_version,
            "created_at": self.created_at,
            "case_metadata": dict(self.case_metadata),
            "stages": [stage.to_dict() for stage in self.stages],
        }

    def write(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(target)
        return target


__all__ = [
    "PipelineTrace",
    "StageTrace",
    "TRACE_SCHEMA_VERSION",
    "detect_code_version",
    "hash_file",
    "hash_payload",
    "hash_text",
    "new_pipeline_run_id",
    "new_request_id",
    "new_stage_run_id",
]
