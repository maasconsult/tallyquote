from __future__ import annotations

from datetime import timedelta

import frappe
from frappe.utils import cint, get_datetime, now_datetime

from erpnext_tally_integration.services.eligibility import quotation_eligibility
from erpnext_tally_integration.services.exceptions import create_exception
from erpnext_tally_integration.services.gateway.lifecycle import release_expired_leases
from erpnext_tally_integration.services.settings import get_settings


def mark_stale_gateways_offline() -> int:
    settings = get_settings()
    threshold = now_datetime() - timedelta(
        seconds=settings.gateway_offline_threshold_seconds
    )
    names = frappe.get_all(
        "Tally Gateway",
        filters={"enabled": 1, "status": "Online", "last_heartbeat": ("<", threshold)},
        pluck="name",
    )
    for name in names:
        frappe.db.set_value(
            "Tally Gateway",
            name,
            {
                "status": "Offline",
                "last_error_summary": "Heartbeat threshold exceeded.",
            },
            update_modified=False,
        )
    disabled = frappe.get_all(
        "Tally Gateway", filters={"enabled": 0, "status": ("!=", "Disabled")}, pluck="name"
    )
    for name in disabled:
        frappe.db.set_value("Tally Gateway", name, "status", "Disabled", update_modified=False)
    return len(names)


def escalate_exhausted_jobs() -> int:
    rows = frappe.get_all(
        "Tally Sync Queue",
        filters={"status": ("in", ["Pending", "Retry Pending", "Retry"])},
        fields=["name", "attempts", "maximum_attempts", "reference_doctype", "reference_name"],
    )
    count = 0
    for row in rows:
        if cint(row.attempts) < cint(row.maximum_attempts or 1):
            continue
        frappe.db.set_value(
            "Tally Sync Queue",
            row.name,
            {
                "status": "Exception",
                "error_category": "Temporary",
                "error_code": "MAXIMUM_ATTEMPTS_EXCEEDED",
                "last_error": "Maximum gateway processing attempts were exhausted.",
                "next_retry_at": None,
            },
            update_modified=False,
        )
        create_exception(
            "Retry Exhausted",
            "Maximum gateway processing attempts were exhausted.",
            reference_doctype=row.reference_doctype,
            reference_name=row.reference_name,
            queue_entry=row.name,
            error_code="MAXIMUM_ATTEMPTS_EXCEEDED",
            recommended_action="Confirm no Tally order was created, correct connector availability, then retry manually.",
        )
        count += 1
    return count


def reconcile_gateway_jobs() -> dict[str, int]:
    settings = get_settings()
    stats = {"cancelled": 0, "review_required": 0, "retention_eligible": 0}
    jobs = frappe.get_all(
        "Tally Sync Queue",
        filters={"job_type": "Create Sales Order", "direction": "ERPNext to Tally"},
        fields=[
            "name", "status", "reference_doctype", "reference_name", "source_modified",
            "completed_at", "reconciliation_state",
        ],
        limit=1000,
    )
    retention_before = now_datetime() - timedelta(days=settings.job_retention_days)
    for job in jobs:
        if job.reference_doctype != "Quotation" or not job.reference_name:
            continue
        if not frappe.db.exists("Quotation", job.reference_name):
            if job.status == "Completed" and job.reconciliation_state != "Source Cancelled":
                frappe.db.set_value(
                    "Tally Sync Queue", job.name, "reconciliation_state", "Source Cancelled", update_modified=False
                )
                create_exception(
                    "Document Deleted",
                    "A synchronized source quotation no longer exists. Review the Tally Sales Order manually; no record was deleted automatically.",
                    reference_doctype="Quotation",
                    reference_name=job.reference_name,
                    queue_entry=job.name,
                    error_code="SOURCE_DOCUMENT_MISSING",
                    recommended_action="Review and, if required, delete or correct the affected Tally Sales Order manually.",
                )
                stats["cancelled"] += 1
            continue
        quotation = frappe.get_doc("Quotation", job.reference_name)
        eligibility = quotation_eligibility(quotation, settings)
        if job.status in {"Pending", "Retry Pending", "Retry", "Leased"} and not eligibility.eligible:
            frappe.db.set_value(
                "Tally Sync Queue",
                job.name,
                {
                    "status": "Cancelled" if eligibility.code == "QUOTATION_CANCELLED" else "Exception",
                    "error_category": "Validation",
                    "error_code": eligibility.code,
                    "last_error": eligibility.message,
                    "lease_token_hash": None,
                    "lease_owner": None,
                    "lease_started_at": None,
                    "lease_expires_at": None,
                },
                update_modified=False,
            )
        if job.status == "Completed" and quotation.docstatus == 2:
            if job.reconciliation_state != "Source Cancelled":
                frappe.db.set_value(
                    "Tally Sync Queue", job.name, "reconciliation_state", "Source Cancelled", update_modified=False
                )
                create_exception(
                    "Document Cancelled",
                    "A synchronized quotation was cancelled. The Tally Sales Order was not deleted automatically.",
                    reference_doctype="Quotation",
                    reference_name=quotation.name,
                    queue_entry=job.name,
                    error_code="SOURCE_DOCUMENT_CANCELLED",
                    recommended_action="Review and, if required, delete or correct the affected Tally Sales Order manually.",
                )
                stats["cancelled"] += 1
        elif (
            job.status == "Completed"
            and job.source_modified
            and get_datetime(quotation.modified) > get_datetime(job.source_modified)
            and job.reconciliation_state == "Matched"
        ):
            frappe.db.set_value(
                "Tally Sync Queue", job.name, "reconciliation_state", "Review Required", update_modified=False
            )
            stats["review_required"] += 1
        if (
            settings.job_retention_days > 0
            and job.status in {"Completed", "Cancelled"}
            and job.completed_at
            and get_datetime(job.completed_at) < retention_before
            and job.reconciliation_state not in {"Review Required", "Source Cancelled"}
        ):
            # V1 marks records only. It never automatically deletes accounting audit evidence.
            frappe.db.set_value(
                "Tally Sync Queue", job.name, "reconciliation_state", "Retention Eligible", update_modified=False
            )
            stats["retention_eligible"] += 1
    return stats


def mark_log_retention_eligible() -> int:
    settings = get_settings()
    if settings.log_retention_days <= 0:
        return 0
    threshold = now_datetime() - timedelta(days=settings.log_retention_days)
    names = frappe.get_all(
        "Tally Sync Log",
        filters={"retention_state": "Active", "started_at": ("<", threshold)},
        pluck="name",
        limit=1000,
    )
    for name in names:
        # V1 marks logs for an administrator-controlled archival policy; it
        # never deletes XML or accounting evidence automatically.
        frappe.db.set_value(
            "Tally Sync Log", name, "retention_state", "Retention Eligible", update_modified=False
        )
    return len(names)


def run_gateway_maintenance():
    if not frappe.db.exists("DocType", "Tally Gateway"):
        return None
    settings = get_settings()
    offline = mark_stale_gateways_offline()
    if not (settings.enabled and settings.gateway_mode_enabled):
        return {"offline": offline}
    leases = release_expired_leases()
    exhausted = escalate_exhausted_jobs()
    reconciliation = reconcile_gateway_jobs()
    retained_logs = mark_log_retention_eligible()
    return {
        "offline": offline,
        "leases": leases,
        "exhausted": exhausted,
        "reconciliation": reconciliation,
        "retention_eligible_logs": retained_logs,
    }
