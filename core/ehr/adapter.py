"""High-level EHR adapter used by the FastAPI gateway."""
from __future__ import annotations

from typing import Any

from .client import EHRClientError, FHIRClient
from .config import EHRConfig
from .mapping import build_bundle


class EHRNotConfigured(RuntimeError):
    pass


class EHRWriteDisabled(RuntimeError):
    pass


class EHRAdapter:
    def __init__(self, config: EHRConfig | None = None):
        self.config = config or EHRConfig.from_env()
        self.client = FHIRClient(self.config)

    def health(self) -> dict[str, Any]:
        return {
            "configured": self.config.configured,
            "write_enabled": self.config.write_enabled,
            "dry_run": self.config.dry_run,
            "auth_mode": self.config.auth_mode,
            "base_url_set": bool(self.config.base_url),
        }

    def fetch_orders(self, *, patient_id: str | None = None, status: str = "active") -> dict[str, Any]:
        if not self.config.configured:
            raise EHRNotConfigured("EHR base URL is not configured")
        query = {"status": status}
        if patient_id:
            query["subject"] = f"Patient/{patient_id}"
        from urllib.parse import urlencode

        return self.client.get(f"ServiceRequest?{urlencode(query)}")

    def preview(
        self,
        *,
        case_id: str,
        payload: dict[str, Any],
        patient_id: str | None = None,
        accession: str | None = None,
        specimen_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            "mode": "preview",
            "write": False,
            "bundle": build_bundle(
                case_id,
                payload,
                patient_id=patient_id,
                accession=accession,
                specimen_id=specimen_id,
                transaction=False,
            ),
        }

    def export_draft(
        self,
        *,
        case_id: str,
        payload: dict[str, Any],
        patient_id: str | None = None,
        accession: str | None = None,
        specimen_id: str | None = None,
    ) -> dict[str, Any]:
        if self.config.dry_run or not self.config.write_enabled:
            return {
                "mode": "dry_run",
                "write": False,
                "bundle": build_bundle(
                    case_id,
                    payload,
                    patient_id=patient_id,
                    accession=accession,
                    specimen_id=specimen_id,
                    transaction=False,
                ),
            }
        if not self.config.configured:
            raise EHRNotConfigured("EHR base URL is not configured")
        if not patient_id:
            raise ValueError("patient_id is required for a real EHR draft export")
        bundle = build_bundle(
            case_id,
            payload,
            patient_id=patient_id,
            accession=accession,
            specimen_id=specimen_id,
            transaction=True,
        )
        try:
            response = self.client.post("", bundle)
        except EHRClientError as exc:
            raise EHRClientError(str(exc)) from exc
        return {
            "mode": "exported",
            "write": True,
            "response": response,
        }
