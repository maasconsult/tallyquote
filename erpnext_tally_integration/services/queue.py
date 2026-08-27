from __future__ import annotations

import hashlib
import json
import traceback

import frappe
from frappe.utils import add_to_date, cint, now_datetime

from erpnext_tally_integration.services.client import TallyConnectionError, TallyImportError
from erpnext_tally_integration.services.exceptions import SyncBlockedError, create_exception
from erpnext_tally_integration.services.masters import ensure_master
from erpnext_tally_integration.services.sales_order import create_sales_order
from erpnext_tally_integration.services.settings import get_settings


def _key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _insert_queue(job_type, direction, doctype=None, name=None, payload=None):
    idempotency_key = _key(job_type, direction, doctype or "", name or "")
    existing = frappe.db.get_value(
        "Tally Sync Queue", {"idempotency_key": idempotency_key}, "name"
    )
    if existing:
        return existing
    doc = frappe.get_doc(
        {
            "doctype": "Tally Sync Queue",
            "job_type": job_type,
            "direction": direction,
            "status": "Pending",
            "idempotency_key": idempotency_key,
            "reference_doctype": doctype,
            "reference_name": name,
            "payload_json": json.dumps(payload or {}, default=str),
        }
    ).insert(ignore_permissions=True)
    return doc.name


def enqueue_quotation(name: str):
    queue_name = _insert_queue(
        "Create Sales Order", "ERPNext to Tally", "Quotation", name, {"quotation": name}
    )
    frappe.db.set_value(
        "Quotation", name, "tally_sync_status", "Queued", update_modified=False
    )
    enqueue_existing(queue_name)
    return queue_name


def enqueue_master(doctype: str, name: str):
    queue_name = _insert_queue(
        "Create Master",
        "ERPNext to Tally",
        doctype,
        name,
        {"doctype": doctype, "name": name},
    )
    enqueue_existing(queue_name)
    return queue_name


def enqueue_existing(queue_name: str):
    frappe.enqueue(
        "erpnext_tally_integration.services.queue.process_queue_entry",
        queue="short",
        enqueue_after_commit=True,
        job_id=f"tally-sync-{queue_name}",
        queue_name=queue_name,
    )


def _mark_reference(queue_doc, status: str, log: str | None = None):
    if queue_doc.reference_doctype == "Quotation" and queue_doc.reference_name:
        values = {"tally_sync_status": status}
        if log:
            values["tally_sync_log"] = log
        frappe.db.set_value(
            "Quotation", queue_doc.reference_name, values, update_modified=False
        )


def process_queue_entry(queue_name: str):
    queue_doc = frappe.get_doc("Tally Sync Queue", queue_name)
    if queue_doc.status in {"Completed", "Cancelled"}:
        return
    settings = get_settings()
    if not settings.enabled:
        return

    queue_doc.db_set(
        {"status": "In Progress", "started_at": now_datetime(), "attempts": cint(queue_doc.attempts) + 1},
        update_modified=False,
    )
    _mark_reference(queue_doc, "In Progress")
    try:
        payload = json.loads(queue_doc.payload_json or "{}")
        if queue_doc.job_type == "Create Sales Order":
            result = create_sales_order(payload["quotation"], queue_doc.name)
            log = result["log"]
        elif queue_doc.job_type == "Create Master":
            doc = frappe.get_doc(payload["doctype"], payload["name"])
            ensure_master(doc, queue_entry=queue_doc.name)
            log = frappe.db.get_value(
                "Tally Sync Log",
                {"queue_entry": queue_doc.name},
                "name",
                order_by="creation desc",
            )
        else:
            raise ValueError(f"Unsupported queue job: {queue_doc.job_type}")

        queue_doc.db_set(
            {
                "status": "Completed",
                "completed_at": now_datetime(),
                "sync_log": log,
                "last_error": None,
                "next_retry_at": None,
            },
            update_modified=False,
        )
        _mark_reference(queue_doc, "Synced", log)
        frappe.db.commit()
    except SyncBlockedError as exc:
        queue_doc.db_set(
            {"status": "Exception", "last_error": str(exc)}, update_modified=False
        )
        _mark_reference(queue_doc, "Exception")
        frappe.db.commit()
    except Exception as exc:
        frappe.log_error(
            title=f"Tally queue failed: {queue_doc.name}",
            message=traceback.format_exc(),
        )
        attempts = cint(queue_doc.attempts)
        if attempts <= settings.max_retries:
            next_retry = add_to_date(
                now_datetime(), minutes=settings.retry_delay_minutes * max(attempts, 1)
            )
            queue_doc.db_set(
                {"status": "Retry", "last_error": str(exc), "next_retry_at": next_retry},
                update_modified=False,
            )
            _mark_reference(queue_doc, "Queued")
        else:
            exception_type = (
                "Tally Connection" if isinstance(exc, TallyConnectionError) else "Tally Import"
            )
            exception_name = create_exception(
                exception_type,
                str(exc),
                reference_doctype=queue_doc.reference_doctype,
                reference_name=queue_doc.reference_name,
                queue_entry=queue_doc.name,
                recommended_action="Correct the connection or import data and use Resolve and Retry.",
            )
            queue_doc.db_set(
                {
                    "status": "Exception",
                    "last_error": f"{exc} (Exception {exception_name})",
                },
                update_modified=False,
            )
            _mark_reference(queue_doc, "Exception")
        frappe.db.commit()


def process_pending_entries():
    settings = get_settings()
    if not settings.enabled:
        return
    rows = frappe.get_all(
        "Tally Sync Queue",
        filters={"status": ("in", ["Pending", "Retry"])},
        fields=["name", "status", "next_retry_at"],
        order_by="creation asc",
        limit=50,
    )
    now = now_datetime()
    for row in rows:
        if row.status == "Retry" and row.next_retry_at and row.next_retry_at > now:
            continue
        enqueue_existing(row.name)
