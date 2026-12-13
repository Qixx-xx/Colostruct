"""Vendor-neutral FHIR R4 adapter for ColoStruct (preview/export-only)."""
from __future__ import annotations

from .adapter import EHRAdapter, EHRNotConfigured, EHRWriteDisabled
from .config import EHRConfig
from .mapping import build_bundle, build_report_text

__all__ = [
    "EHRAdapter",
    "EHRConfig",
    "EHRNotConfigured",
    "EHRWriteDisabled",
    "build_bundle",
    "build_report_text",
]
