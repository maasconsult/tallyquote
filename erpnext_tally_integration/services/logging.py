from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import now_datetime


def create_sync_log(
    *,
    operation: str,
    direction: str,
    status: str,
    reference_doctype: str | None = None,
    reference_name: str | None = None,
    queue_entry: str | None = None,
    idempotency_key: str | None = None,
    request_xml: str | None = None,
    response_xml: str | None = None,
    duration_ms: int | None = None,
    result: Any = None,
    error_message: str | None = None,
) -> str:
    doc = frappe.get_doc(
        {
            "doctype": "Tally Sync Log",
            "operation": operation,
            "direction": direction,
            "status": status,
            "started_at": now_datetime(),
            "duration_ms": duration_ms,
            "reference_doctype": reference_doctype,
            "reference_name": reference_name,
            "queue_entry": queue_entry,
            "idempotency_key": idempotency_key,
            "request_xml": request_xml,
            "response_xml": response_xml or getattr(result, "raw", None),
            "created_count": getattr(result, "created", 0),
            "altered_count": getattr(result, "altered", 0),
            "ignored_count": getattr(result, "ignored", 0),
            "error_count": getattr(result, "errors", 0),
            "tally_master_id": getattr(result, "last_master_id", None),
            "tally_voucher_id": getattr(result, "last_voucher_id", None),
            "error_message": error_message,
        }
    ).insert(ignore_permissions=True)
    return doc.name

