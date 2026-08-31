from __future__ import annotations

import hashlib
import json
import traceback

import frappe
from frappe.utils import add_to_date, cint, now_datetime

from erpnext_tally_integration.services.client import TallyConnectionError, TallyImportError
from erpnext_tally_integration.services.eligibility import require_eligible_quotation
from erpnext_tally_integration.services.exceptions import SyncBlockedError, create_exception
from erpnext_tally_integration.services.gateway.payload import build_sales_order_envelope
from erpnext_tally_integration.services.masters import ensure_master
from erpnext_tally_integration.services.sales_order import create_sales_order
from erpnext_tally_integration.services.settings import get_settings, workflow_is_approved


def _key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def business_idempotency_key(
    *,
    company: str,
    job_type: str,
    direction: str,
    doctype: str,
    name: str,
    business_event: str,
    contract_version: str,
) -> str:
    site = getattr(getattr(frappe, "local", None), "site", None) or "unknown-site"
    return _key(
        site,
        company,
        job_type,
        direction,
        doctype,
        name,
        business_event,
        contract_version,
    )


def _insert_queue(
    job_type,
    direction,
    doctype=None,
    name=None,
    payload=None,
    *,
    company=None,
    business_event="approved",
    contract_version="1.0",
    source_modified=None,
    maximum_attempts=None,
):
    idempotency_key = business_idempotency_key(
        company=company or "",
        job_type=job_type,
        direction=direction,
        doctype=doctype or "",
        name=name or "",
        business_event=business_event,
        contract_version=contract_version,
    )
    existing = frappe.db.get_value(
        "Tally Sync Queue", {"idempotency_key": idempotency_key}, "name"
    )
    # Reuse pre-gateway V1 jobs so an upgrade cannot create a second Tally
    # operation for the same source document.
    if not existing:
        legacy_key = _key(job_type, direction, doctype or "", name or "")
        existing = frappe.db.get_value(
            "Tally Sync Queue", {"idempotency_key": legacy_key}, "name"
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
            "contract_version": contract_version,
            "payload_version": "1.0",
            "erpnext_company": company,
            "business_event": business_event,
            "reference_doctype": doctype,
            "reference_name": name,
            "source_modified": source_modified,
            "maximum_attempts": maximum_attempts,
            "reconciliation_state": "Pending",
            "payload_json": json.dumps(payload or {}, default=str),
        }
    ).insert(ignore_permissions=True)
    return doc.name


def enqueue_quotation(name: str, *, force: bool = False):
    settings = get_settings()
    quotation = frappe.get_doc("Quotation", name)
    require_eligible_quotation(quotation, settings)
    queue_name = _insert_queue(
        "Create Sales Order",
        "ERPNext to Tally",
        "Quotation",
        name,
        {"quotation": name},
        company=quotation.company,
        business_event="approved",
        contract_version=settings.contract_version,
        source_modified=quotation.modified,
        maximum_attempts=settings.max_retries,
    )
    queue_doc = frappe.get_doc("Tally Sync Queue", queue_name)
    if settings.gateway_mode_enabled and queue_doc.status not in {"Completed", "Cancelled"}:
        envelope = build_sales_order_envelope(
            quotation,
            job_id=queue_name,
            idempotency_key=queue_doc.idempotency_key,
            created_at=queue_doc.creation,
            settings=settings,
        )
        frappe.db.set_value(
            "Tally Sync Queue",
            queue_name,
            {
                "payload_json": json.dumps(envelope, ensure_ascii=False, separators=(",", ":")),
                "contract_version": settings.contract_version,
                "payload_version": "1.0",
                "erpnext_company": quotation.company,
                "source_modified": quotation.modified,
                "maximum_attempts": settings.max_retries,
            },
            update_modified=False,
        )
    if force:
        if queue_doc.status == "Completed":
            return queue_name
        frappe.db.set_value(
            "Tally Sync Queue",
            queue_name,
            {
                "status": "Pending",
                "attempts": 0,
                "next_retry_at": None,
                "started_at": None,
                "completed_at": None,
                "last_error": None,
            },
            update_modified=False,
        )
    frappe.db.set_value(
        "Quotation", name, "tally_sync_status", "Queued", update_modified=False
    )
    if settings.direct_connect_enabled:
        enqueue_existing(queue_name)
    return queue_name


def enqueue_master(doctype: str, name: str, *, force: bool = False):
    settings = get_settings()
    if not settings.direct_connect_enabled:
        return None
    queue_name = _insert_queue(
        "Create Master",
        "ERPNext to Tally",
        doctype,
        name,
        {"doctype": doctype, "name": name},
        company=settings.erpnext_company,
        business_event="master-change",
        contract_version="direct-v1",
        maximum_attempts=settings.max_retries,
    )
    status = frappe.db.get_value("Tally Sync Queue", queue_name, "status")
    restart = status in {"Completed", "Cancelled", "Exception", "Retry"}
    if restart:
        frappe.db.set_value(
            "Tally Sync Queue",
            queue_name,
            {
                "status": "Pending",
                "attempts": 0,
                "next_retry_at": None,
                "started_at": None,
                "completed_at": None,
                "last_error": None,
            },
            update_modified=False,
        )
    enqueue_existing(queue_name, force=restart)
    return queue_name


def enqueue_existing(queue_name: str, *, force: bool = False):
    job_id = f"tally-sync-{queue_name}"
    if force:
        job_id = f"{job_id}-{now_datetime().strftime('%Y%m%d%H%M%S%f')}"
    frappe.enqueue(
        "erpnext_tally_integration.services.queue.process_queue_entry",
        queue="short",
        enqueue_after_commit=True,
        job_id=job_id,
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


def _resolve_queue_exceptions(queue_doc):
    names = frappe.get_all(
        "Tally Integration Exception",
        filters={
            "queue_entry": queue_doc.name,
            "status": ("in", ["Open", "In Review"]),
        },
        pluck="name",
    )
    for name in names:
        frappe.db.set_value(
            "Tally Integration Exception",
            name,
            {
                "status": "Resolved",
                "resolution_action": "Corrected and Retry",
                "resolved_by": frappe.session.user,
                "resolved_at": now_datetime(),
            },
            update_modified=False,
        )


def process_queue_entry(queue_name: str):
    queue_doc = frappe.get_doc("Tally Sync Queue", queue_name)
    if queue_doc.status in {"Completed", "Cancelled"}:
        return
    settings = get_settings()
    if not (settings.enabled and settings.direct_connect_enabled):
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
        _resolve_queue_exceptions(queue_doc)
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
    if not (settings.enabled and settings.direct_connect_enabled):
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


def enqueue_manual_entries() -> int:
    """Immediately retry all unfinished outbound work requested by a manager."""
    settings = get_settings()
    orphaned = frappe.get_all(
        "Quotation",
        filters={
            "docstatus": 1,
            "company": settings.erpnext_company,
            "tally_is_approved": 1,
            "status": ("!=", "Lost"),
            "tally_sync_status": ("in", ["Queued", "Exception"]),
            "tally_voucher_id": ("is", "not set"),
        },
        pluck="name",
        limit=50,
    )
    for quotation_name in orphaned:
        if not frappe.db.exists(
            "Tally Sync Queue",
            {"reference_doctype": "Quotation", "reference_name": quotation_name},
        ):
            enqueue_quotation(quotation_name)

    rows = frappe.get_all(
        "Tally Sync Queue",
        filters={"status": ("in", ["Pending", "Retry", "Exception"])},
        fields=["name", "reference_doctype", "reference_name"],
        order_by="creation asc",
        limit=50,
    )
    queued_count = 0
    for row in rows:
        if row.reference_doctype == "Quotation" and row.reference_name:
            quotation = frappe.get_doc("Quotation", row.reference_name)
            if quotation.docstatus != 1 or not workflow_is_approved(quotation, settings):
                continue
        frappe.db.set_value(
            "Tally Sync Queue",
            row.name,
            {
                "status": "Pending",
                "attempts": 0,
                "next_retry_at": None,
                "started_at": None,
                "completed_at": None,
                "last_error": None,
            },
            update_modified=False,
        )
        if row.reference_doctype == "Quotation" and row.reference_name:
            frappe.db.set_value(
                "Quotation",
                row.reference_name,
                "tally_sync_status",
                "Queued",
                update_modified=False,
            )
        if settings.direct_connect_enabled:
            enqueue_existing(row.name, force=True)
        queued_count += 1
    return queued_count
