"""Small FHIR R4 HTTP client using only the standard library."""
from __future__ import annotations

import json
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .config import EHRConfig


class EHRClientError(RuntimeError):
    pass


class FHIRClient:
    def __init__(self, config: EHRConfig):
        self.config = config
        self._token = config.token
        self._token_expiry = 0.0

    def _auth_header(self) -> dict[str, str]:
        if self.config.auth_mode == "bearer" and self._token:
            return {"Authorization": f"Bearer {self._token}"}
        if self.config.auth_mode == "client_credentials":
            if not self.config.token_url or not self.config.client_id:
                raise EHRClientError("client_credentials requires token_url and client_id")
            if not self._token or time.time() >= self._token_expiry:
                self._fetch_token()
            return {"Authorization": f"Bearer {self._token}"}
        return {}

    def _fetch_token(self) -> None:
        body = urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                **({"scope": self.config.scope} if self.config.scope else {}),
            }
        ).encode("utf-8")
        request = Request(
            self.config.token_url,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.config.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise EHRClientError(f"EHR token request failed: {type(exc).__name__}") from exc
        token = data.get("access_token")
        if not token:
            raise EHRClientError("EHR token response missing access_token")
        self._token = str(token)
        try:
            self._token_expiry = time.time() + max(30, int(data.get("expires_in", 300)) - 30)
        except (TypeError, ValueError):
            self._token_expiry = time.time() + 270

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.config.base_url:
            raise EHRClientError("EHR base URL is not configured")
        url = f"{self.config.base_url}/{path.lstrip('/')}" if path else self.config.base_url
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/fhir+json", **self._auth_header()}
        if data is not None:
            headers["Content-Type"] = "application/fhir+json"
        if self.config.tenant:
            headers["X-Tenant-Id"] = self.config.tenant
        request = Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urlopen(request, timeout=self.config.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except HTTPError as exc:
            _ = exc.read()
            raise EHRClientError(f"EHR HTTP {exc.code} for {method} {path}") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise EHRClientError(f"EHR request failed: {type(exc).__name__}") from exc
        if not body.strip():
            return {}
        try:
            result = json.loads(body)
        except json.JSONDecodeError as exc:
            raise EHRClientError("EHR returned non-JSON response") from exc
        if not isinstance(result, dict):
            raise EHRClientError("EHR JSON root must be an object")
        return result

    def get(self, path: str) -> dict[str, Any]:
        return self.request("GET", path)

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", path, payload)
