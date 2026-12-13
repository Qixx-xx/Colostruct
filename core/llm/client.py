"""Small Ollama HTTP client using only the Python standard library.

No clinical data is sent to a cloud provider. The default endpoint is loopback.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class LLMError(RuntimeError):
    """Raised when the local model cannot return a usable response.

    ``kind`` is a safe, bounded diagnostic category; it never contains prompt or
    patient text.  ``http_status`` is present only for HTTP errors.
    """

    def __init__(
        self,
        message: str,
        *,
        kind: str = "unknown",
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.http_status = http_status


@dataclass(frozen=True)
class OllamaConfig:
    base_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3:8b"
    timeout_seconds: int = 180
    temperature: float = 0.0
    repeat_penalty: float = 1.05
    keep_alive: str = "10m"
    think: bool = False

    @classmethod
    def from_env(cls) -> "OllamaConfig":
        think = os.getenv("COLOSTRUCT_OLLAMA_THINK", "").strip().lower() in {
            "1", "true", "yes", "on"
        }
        return cls(
            base_url=os.getenv("COLOSTRUCT_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
            model=os.getenv("COLOSTRUCT_LLM_MODEL", "qwen3:8b"),
            timeout_seconds=int(os.getenv("COLOSTRUCT_LLM_TIMEOUT", "180")),
            temperature=float(os.getenv("COLOSTRUCT_LLM_TEMPERATURE", "0")),
            repeat_penalty=float(os.getenv("COLOSTRUCT_LLM_REPEAT_PENALTY", "1.05")),
            keep_alive=os.getenv("COLOSTRUCT_OLLAMA_KEEP_ALIVE", "10m"),
            think=think,
        )


class OllamaClient:
    """Calls Ollama's local /api/chat endpoint."""

    def __init__(self, config: OllamaConfig | None = None):
        self.config = config or OllamaConfig.from_env()
        # Populated by generate_json for internal performance/provenance trace.
        self.last_timing: dict[str, Any] = {}

    def generate_json(
        self,
        *,
        system: str,
        user: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            # Ollama accepts either the string "json" or a JSON Schema object.
            # Existing Pass A/B callers keep the exact previous behavior.
            "format": json_schema if json_schema is not None else "json",
            "think": self.config.think,
            "options": {
                "temperature": self.config.temperature,
                "repeat_penalty": self.config.repeat_penalty,
            },
            "keep_alive": self.config.keep_alive,
        }
        request = Request(
            f"{self.config.base_url}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        started = time.perf_counter()
        phase = "awaiting_headers"
        self.last_timing = {
            "stream": False,
            "phase": phase,
            "connect_ms": None,
            "ttfb_ms": None,
            "awaiting_headers_ms": None,
            "body_read_ms": None,
            "http_json_parse_ms": None,
            "model_json_parse_ms": None,
            "failure_stage": None,
            "ollama": None,
        }
        try:
            with urlopen(request, timeout=self.config.timeout_seconds) as response:
                headers_at = time.perf_counter()
                self.last_timing["awaiting_headers_ms"] = int(
                    round((headers_at - started) * 1000)
                )
                phase = "reading_body"
                raw_body = response.read()
                body_at = time.perf_counter()
                self.last_timing["body_read_ms"] = int(
                    round((body_at - headers_at) * 1000)
                )
                phase = "http_json_parse"
                response_data = json.loads(raw_body.decode("utf-8"))
                parsed_at = time.perf_counter()
                self.last_timing["http_json_parse_ms"] = int(
                    round((parsed_at - body_at) * 1000)
                )
        except HTTPError as exc:
            # Do not copy the server body: it may contain prompt/model output.
            _ = exc.read()  # consume the body; never expose it
            self.last_timing.update(
                total_ms=int(round((time.perf_counter() - started) * 1000)),
                failure_stage="http_error",
            )
            raise LLMError(
                "Ollama HTTP error: status %s" % exc.code,
                kind="http_error",
                http_status=int(exc.code),
            ) from None
        except (URLError, TimeoutError, OSError) as exc:
            # URLError wraps socket failures; classify without exposing its text.
            reason = getattr(exc, "reason", None)
            is_timeout = isinstance(exc, TimeoutError) or isinstance(
                reason, TimeoutError
            )
            self.last_timing.update(
                total_ms=int(round((time.perf_counter() - started) * 1000)),
                failure_stage=phase,
            )
            raise LLMError(
                f"Cannot reach Ollama at {self.config.base_url}. "
                "Check that Ollama is running and the model is installed.",
                kind="timeout" if is_timeout else "connection",
            ) from exc
        except json.JSONDecodeError as exc:
            self.last_timing.update(
                total_ms=int(round((time.perf_counter() - started) * 1000)),
                failure_stage="http_json_parse",
            )
            raise LLMError(
                "Ollama returned an invalid HTTP JSON response.",
                kind="invalid_http_json",
            ) from exc

        phase = "model_json_parse"
        # Ollama reports native durations in nanoseconds.  Keep null when a
        # field is absent; never fabricate a timing.
        native = {}
        for key in (
            "load_duration",
            "prompt_eval_count",
            "prompt_eval_duration",
            "eval_count",
            "eval_duration",
            "total_duration",
        ):
            native[key] = response_data.get(key)
        self.last_timing["ollama"] = {
            "load_duration_ms": (
                None
                if native["load_duration"] is None
                else int(round(int(native["load_duration"]) / 1_000_000))
            ),
            "prompt_eval_count": native["prompt_eval_count"],
            "prompt_eval_duration_ms": (
                None
                if native["prompt_eval_duration"] is None
                else int(round(int(native["prompt_eval_duration"]) / 1_000_000))
            ),
            "eval_count": native["eval_count"],
            "eval_duration_ms": (
                None
                if native["eval_duration"] is None
                else int(round(int(native["eval_duration"]) / 1_000_000))
            ),
            "total_duration_ms": (
                None
                if native["total_duration"] is None
                else int(round(int(native["total_duration"]) / 1_000_000))
            ),
        }
        message = response_data.get("message") or {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            self.last_timing.update(
                total_ms=int(round((time.perf_counter() - started) * 1000)),
                failure_stage="empty_message",
            )
            raise LLMError("Ollama returned an empty message.", kind="empty_message")
        model_parse_started = time.perf_counter()
        try:
            result = json.loads(content)
        except json.JSONDecodeError as exc:
            self.last_timing.update(
                total_ms=int(round((time.perf_counter() - started) * 1000)),
                failure_stage="model_json_parse",
            )
            raise LLMError(
                "Model response was not valid JSON despite JSON mode.",
                kind="invalid_model_json",
            ) from exc
        self.last_timing["model_json_parse_ms"] = int(
            round((time.perf_counter() - model_parse_started) * 1000)
        )
        if not isinstance(result, dict):
            self.last_timing.update(
                total_ms=int(round((time.perf_counter() - started) * 1000)),
                failure_stage="json_not_object",
            )
            raise LLMError(
                "Model JSON root must be an object.",
                kind="json_not_object",
            )
        self.last_timing.update(
            total_ms=int(round((time.perf_counter() - started) * 1000)),
            phase="complete",
        )
        return result
