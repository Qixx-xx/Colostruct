"""Environment-backed EHR/FHIR configuration.

Secrets are read from environment variables and never logged.  Writing to an
EHR requires both ``write_enabled`` and a non-dry-run configuration; the
default is preview-only.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class EHRConfig:
    base_url: str = ""
    auth_mode: str = "none"  # none | bearer | client_credentials
    token: str = ""
    client_id: str = ""
    client_secret: str = ""
    token_url: str = ""
    scope: str = ""
    tenant: str = ""
    write_enabled: bool = False
    dry_run: bool = True
    timeout_seconds: float = 15.0

    @classmethod
    def from_env(cls) -> "EHRConfig":
        try:
            timeout = float(os.environ.get("COLOSTRUCT_EHR_TIMEOUT", "15"))
        except ValueError:
            timeout = 15.0
        return cls(
            base_url=(os.environ.get("COLOSTRUCT_EHR_BASE_URL") or "").strip().rstrip("/"),
            auth_mode=(os.environ.get("COLOSTRUCT_EHR_AUTH_MODE") or "none").strip().lower(),
            token=(os.environ.get("COLOSTRUCT_EHR_TOKEN") or "").strip(),
            client_id=(os.environ.get("COLOSTRUCT_EHR_CLIENT_ID") or "").strip(),
            client_secret=(os.environ.get("COLOSTRUCT_EHR_CLIENT_SECRET") or "").strip(),
            token_url=(os.environ.get("COLOSTRUCT_EHR_TOKEN_URL") or "").strip(),
            scope=(os.environ.get("COLOSTRUCT_EHR_SCOPE") or "").strip(),
            tenant=(os.environ.get("COLOSTRUCT_EHR_TENANT") or "").strip(),
            write_enabled=_flag("COLOSTRUCT_EHR_WRITE_ENABLED", False),
            dry_run=_flag("COLOSTRUCT_EHR_DRY_RUN", True),
            timeout_seconds=max(1.0, timeout),
        )

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    @property
    def can_write(self) -> bool:
        return self.configured and self.write_enabled and not self.dry_run
