from __future__ import annotations

import json
from typing import Any

import frappe

from erpnext_tally_integration.services.settings import get_settings


class SyncBlockedError(RuntimeError):
    def __init__(self, message: str, exception_name: str | None = None):
        super().__init__(message)
        self.exception_name = exception_name


def create_exception(
    exception_type: str,
    details: str,
    *,
    reference_doctype: str | None = None,
    reference_name: str | None = None,
    queue_entry: str | None = None,
    master_type: str | None = None,
    erpnext_name: str | None = None,
    tally_name: str | None = None,
    mapping: str | None = None,
    differences: dict[str, Any] | None = None,
    recommended_action: str | None = None,
    severity: str = "Blocking",
    error_code: str | None = None,
    erpnext_field: str | None = None,
    erpnext_value: str | None = None,
    expected_tally_name: str | None = None,
    tally_result: str | None = None,
    source_row: str | None = None,
) -> str:
    filters: dict[str, Any] = {
        "exception_type": exception_type,
        "status": ("in", ["Open", "In Review"]),
    }
    for key, value in {
        "reference_doctype": reference_doctype,
        "reference_name": reference_name,
        "master_type": master_type,
        "erpnext_name": erpnext_name,
    }.items():
        if value:
            filters[key] = value
    existing = frappe.db.get_value("Tally Integration Exception", filters, "name")
    if existing:
        frappe.db.set_value(
            "Tally Integration Exception",
            existing,
            {
                "details": str(details)[:2000],
                "error_code": error_code,
                "field_differences": json.dumps(differences or {}, indent=2, default=str)[:10000],
                "recommended_action": recommended_action,
                "tally_result": tally_result,
            },
            update_modified=False,
        )
        return existing

    settings = get_settings()
    doc = frappe.get_doc(
        {
            "doctype": "Tally Integration Exception",
            "exception_type": exception_type,
            "status": "Open",
            "severity": severity,
            "assigned_to": settings.exception_user,
            "error_code": error_code,
            "master_type": master_type,
            "erpnext_field": erpnext_field,
            "erpnext_name": erpnext_name,
            "erpnext_value": erpnext_value,
            "tally_name": tally_name,
            "expected_tally_name": expected_tally_name,
            "tally_result": tally_result,
            "source_row": source_row,
            "reference_doctype": reference_doctype,
            "reference_name": reference_name,
            "queue_entry": queue_entry,
            "mapping": mapping,
            "details": str(details)[:2000],
            "field_differences": json.dumps(differences or {}, indent=2, default=str),
            "recommended_action": recommended_action,
        }
    ).insert(ignore_permissions=True)
    return doc.name


def block_with_exception(*args, **kwargs):
    name = create_exception(*args, **kwargs)
    raise SyncBlockedError(str(args[1] if len(args) > 1 else kwargs.get("details")), name)
