from __future__ import annotations

import time

import frappe
import requests
from frappe import _

from erpnext_tally_integration.services.response import ImportResult, parse_import_response
from erpnext_tally_integration.services.settings import IntegrationSettings, get_settings


class TallyConnectionError(RuntimeError):
    pass


class TallyImportError(RuntimeError):
    def __init__(self, message: str, result: ImportResult | None = None):
        super().__init__(message)
        self.result = result


class TallyClient:
    def __init__(self, settings: IntegrationSettings | None = None):
        self.settings = settings or get_settings()

    def post(self, xml: str) -> tuple[str, int]:
        started = time.monotonic()
        try:
            response = requests.post(
                self.settings.endpoint,
                data=xml.encode("utf-8"),
                headers={"Content-Type": "text/xml; charset=utf-8"},
                timeout=self.settings.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            frappe.log_error(title="TallyPrime connection failed", message=str(exc))
            raise TallyConnectionError(
                _("Could not connect to TallyPrime at {0}: {1}").format(
                    self.settings.endpoint, exc
                )
            ) from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        return response.text, duration_ms

    def import_xml(self, xml: str) -> tuple[ImportResult, int]:
        raw, duration_ms = self.post(xml)
        result = parse_import_response(raw)
        if not result.success:
            raise TallyImportError(result.message or _("Tally rejected the import."), result)
        return result, duration_ms

