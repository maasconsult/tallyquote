from __future__ import annotations

import json
import secrets
from datetime import timedelta
from typing import Any

import frappe
from frappe.utils import cint, get_datetime, now_datetime

from erpnext_tally_integration.services.eligibility import quotation_eligibility
from erpnext_tally_integration.services.exceptions import create_exception
from erpnext_tally_integration.services.gateway.payload import build_sales_order_envelope
from erpnext_tally_integration.services.gateway.security import (
    GatewayAPIError,
    GatewayContext,
    lease_digest,
    lease_matches,
    redact_text,
    sanitized,
)
from erpnext_tally_integration.services.gateway.serialization import utc_string
from erpnext_tally_integration.services.logging import create_sync_log


ACTIVE_LEASE_STATES = {"Leased", "Processing"}
CLAIMABLE_STATES = {"Pending", "Retry Pending", "Retry"}
FINAL_STATES = {"Completed", "Exception", "Cancelled"}
TRANSITIONS = {
    "Pending": {"Leased", "Exception", "Cancelled"},
    "Leased": {"Leased", "Completed", "Retry Pending", "Exception", "Cancelled"},
    "Processing": {"Completed", "Retry Pending", "Exception", "Cancelled"},
    "Retry Pending": {"Leased", "Exception", "Cancelled"},
    "Retry": {"Leased", "Exception", "Cancelled"},
    "Exception": {"Pending", "Retry Pending", "Cancelled"},
    "Completed": set(),
    "Cancelled": set(),
}


def _transition(job, target: str, values: dict[str, Any] | None = None):
    if target != job.status and target not in TRANSITIONS.get(job.status, set()):
        raise GatewayAPIError(
            "INVALID_JOB_TRANSITION",
            f"Job cannot transition from {job.status} to {target}.",
            http_status=409,
        )
    updates = {"status": target, **(values or {})}
    frappe.db.set_value("Tally Sync Queue", job.name, updates, update_modified=False)
    for fieldname, value in updates.items():
        setattr(job, fieldname, value)


def _job(job_id: Any, context: GatewayContext, *, lock: bool = False):
    if not isinstance(job_id, str) or not job_id or len(job_id) > 140:
        raise GatewayAPIError("INVALID_REQUEST", "job_id is invalid.")
    suffix = " FOR UPDATE" if lock else ""
    rows = frappe.db.sql(
        f"""
        SELECT name
        FROM `tabTally Sync Queue`
        WHERE name = %s AND erpnext_company = %s
        {suffix}
        """,
        (job_id, context.company),
        as_dict=True,
    )
    if not rows:
        raise GatewayAPIError("JOB_NOT_FOUND", "Job was not found.", http_status=404)
    return frappe.get_doc("Tally Sync Queue", rows[0].name)


def _assert_lease(job, context: GatewayContext, lease_token: Any, *, allow_completed=False):
    if allow_completed and job.status == "Completed":
        if job.gateway != context.gateway_name:
            raise GatewayAPIError("JOB_OWNERSHIP_MISMATCH", "Job is owned by another gateway.", http_status=409)
        if not isinstance(lease_token, str) or not lease_matches(
            lease_token, job.lease_token_hash
        ):
            raise GatewayAPIError("INVALID_LEASE_TOKEN", "Lease token is invalid.", http_status=409)
        return
    if job.status not in ACTIVE_LEASE_STATES:
        raise GatewayAPIError("LEASE_NOT_ACTIVE", "Job does not have an active lease.", http_status=409)
    if job.gateway != context.gateway_name or job.lease_owner != context.user:
        raise GatewayAPIError("JOB_OWNERSHIP_MISMATCH", "Job is owned by another gateway.", http_status=409)
    if not isinstance(lease_token, str) or not lease_matches(lease_token, job.lease_token_hash):
        raise GatewayAPIError("INVALID_LEASE_TOKEN", "Lease token is invalid.", http_status=409)
    if not job.lease_expires_at or get_datetime(job.lease_expires_at) <= now_datetime():
        raise GatewayAPIError("LEASE_EXPIRED", "The job lease has expired.", http_status=409)


def _mark_source(job, status: str, *, log: str | None = None, voucher_id: str | None = None):
    if job.reference_doctype != "Quotation" or not job.reference_name:
        return
    values = {"tally_sync_status": status}
    if log:
        values["tally_sync_log"] = log
    if voucher_id:
        values["tally_voucher_id"] = voucher_id
        values["tally_last_synced_at"] = now_datetime()
    frappe.db.set_value("Quotation", job.reference_name, values, update_modified=False)


def _retry_delay(context: GatewayContext, attempts: int) -> int:
    base = max(context.settings.retry_delay_minutes, 1) * 60
    multiplier = max(context.settings.retry_backoff_multiplier, 1)
    return base * (multiplier ** max(attempts - 1, 0))


def _exception_for_job(
    job,
    *,
    exception_type: str,
    error_code: str,
    message: str,
    recommended_action: str,
    mismatch: dict[str, Any] | None = None,
):
    mismatch = sanitized(mismatch or {})
    return create_exception(
        exception_type,
        redact_text(message),
        reference_doctype=job.reference_doctype,
        reference_name=job.reference_name,
        queue_entry=job.name,
        master_type=mismatch.get("master_type"),
        erpnext_field=mismatch.get("erpnext_field"),
        erpnext_name=mismatch.get("source_document"),
        erpnext_value=mismatch.get("erpnext_value"),
        tally_name=mismatch.get("tally_name"),
        expected_tally_name=mismatch.get("expected_tally_name"),
        tally_result=mismatch.get("tally_result"),
        source_row=mismatch.get("source_row"),
        differences=mismatch,
        error_code=error_code,
        recommended_action=recommended_action,
    )


def release_expired_leases(*, company: str | None = None) -> dict[str, int]:
    filters = ["status IN ('Leased', 'Processing')", "lease_expires_at IS NOT NULL", "lease_expires_at <= %s"]
    values: list[Any] = [now_datetime()]
    if company:
        filters.append("erpnext_company = %s")
        values.append(company)
    names = frappe.db.sql(
        f"SELECT name FROM `tabTally Sync Queue` WHERE {' AND '.join(filters)} FOR UPDATE",
        tuple(values),
        as_dict=True,
    )
    stats = {"released": 0, "exhausted": 0}
    for row in names:
        job = frappe.get_doc("Tally Sync Queue", row.name)
        maximum = cint(job.maximum_attempts or 1)
        common = {
            "lease_token_hash": None,
            "lease_owner": None,
            "lease_started_at": None,
            "lease_expires_at": None,
            "error_category": "Temporary",
            "error_code": "LEASE_EXPIRED",
            "last_error": "The gateway lease expired before a result was reported.",
        }
        if cint(job.attempts) >= maximum:
            _transition(job, "Exception", common)
            _exception_for_job(
                job,
                exception_type="Retry Exhausted",
                error_code="MAXIMUM_ATTEMPTS_EXCEEDED",
                message="Gateway processing did not finish before the maximum attempts were exhausted.",
                recommended_action="Check connector and Tally availability, confirm no order was created, then correct and retry manually.",
            )
            _mark_source(job, "Exception")
            stats["exhausted"] += 1
        else:
            _transition(
                job,
                "Retry Pending",
                {**common, "next_retry_at": now_datetime()},
            )
            _mark_source(job, "Queued")
            stats["released"] += 1
    return stats


def claim_jobs(context: GatewayContext, batch_size: Any = 1) -> list[dict[str, Any]]:
    if isinstance(batch_size, bool):
        raise GatewayAPIError("INVALID_BATCH_SIZE", "batch_size must be an integer.")
    try:
        batch_size = int(batch_size)
    except (TypeError, ValueError) as exc:
        raise GatewayAPIError("INVALID_BATCH_SIZE", "batch_size must be an integer.") from exc
    if batch_size < 1 or batch_size > context.settings.maximum_batch_size:
        raise GatewayAPIError(
            "INVALID_BATCH_SIZE",
            f"batch_size must be between 1 and {context.settings.maximum_batch_size}.",
        )
    release_expired_leases(company=context.company)
    now = now_datetime()
    query = f"""
        SELECT name
        FROM `tabTally Sync Queue`
        WHERE erpnext_company = %s
          AND contract_version = %s
          AND direction = 'ERPNext to Tally'
          AND job_type = 'Create Sales Order'
          AND status IN ('Pending', 'Retry Pending', 'Retry')
          AND (next_retry_at IS NULL OR next_retry_at <= %s)
          AND attempts < CASE WHEN maximum_attempts > 0 THEN maximum_attempts ELSE %s END
        ORDER BY creation ASC
        LIMIT {batch_size}
        FOR UPDATE SKIP LOCKED
    """
    params = (context.company, context.contract_version, now, context.settings.max_retries)
    try:
        rows = frappe.db.sql(query, params, as_dict=True)
    except Exception:
        # MariaDB versions without SKIP LOCKED still serialize claims safely.
        rows = frappe.db.sql(query.replace(" SKIP LOCKED", ""), params, as_dict=True)

    claimed = []
    for row in rows:
        job = frappe.get_doc("Tally Sync Queue", row.name)
        if job.reference_doctype != "Quotation" or not frappe.db.exists("Quotation", job.reference_name):
            _transition(
                job,
                "Exception",
                {
                    "error_category": "Validation",
                    "error_code": "SOURCE_DOCUMENT_MISSING",
                    "last_error": "The source document no longer exists.",
                },
            )
            _exception_for_job(
                job,
                exception_type="Validation",
                error_code="SOURCE_DOCUMENT_MISSING",
                message="The source quotation no longer exists.",
                recommended_action="Review the deleted source document and any Tally record manually.",
            )
            continue
        source = frappe.get_doc("Quotation", job.reference_name)
        eligibility = quotation_eligibility(source, context.settings)
        if not eligibility.eligible:
            target = "Cancelled" if eligibility.code == "QUOTATION_CANCELLED" else "Exception"
            _transition(
                job,
                target,
                {
                    "error_category": "Validation",
                    "error_code": eligibility.code,
                    "last_error": eligibility.message,
                },
            )
            if target == "Exception":
                _exception_for_job(
                    job,
                    exception_type="Validation",
                    error_code=eligibility.code,
                    message=eligibility.message,
                    recommended_action="Correct the source quotation and retry manually.",
                )
            _mark_source(job, "Exception" if target == "Exception" else "Not Queued")
            continue
        payload = build_sales_order_envelope(
            source,
            job_id=job.name,
            idempotency_key=job.idempotency_key,
            created_at=job.creation,
            settings=context.settings,
        )
        token = secrets.token_urlsafe(32)
        expiry = now + timedelta(seconds=context.settings.job_lease_seconds)
        _transition(
            job,
            "Leased",
            {
                "gateway": context.gateway_name,
                "lease_owner": context.user,
                "lease_token_hash": lease_digest(token),
                "lease_started_at": now,
                "lease_expires_at": expiry,
                "started_at": job.started_at or now,
                "attempts": cint(job.attempts) + 1,
                "payload_json": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                "source_modified": source.modified,
                "next_retry_at": None,
                "error_category": None,
                "error_code": None,
                "last_error": None,
            },
        )
        _mark_source(job, "In Progress")
        claimed.append(
            {
                "job_id": job.name,
                "lease_token": token,
                "lease_expires_at_utc": utc_string(expiry),
                "attempt": cint(job.attempts),
                "maximum_attempts": cint(job.maximum_attempts or context.settings.max_retries),
                "payload": payload,
            }
        )
    if claimed:
        frappe.db.set_value(
            "Tally Gateway",
            context.gateway_name,
            "last_successful_poll",
            now,
            update_modified=False,
        )
    return claimed


def renew_lease(context: GatewayContext, job_id: Any, lease_token: Any) -> dict[str, Any]:
    job = _job(job_id, context, lock=True)
    _assert_lease(job, context, lease_token)
    expiry = now_datetime() + timedelta(seconds=context.settings.job_lease_seconds)
    _transition(job, "Leased", {"lease_expires_at": expiry})
    return {"job_id": job.name, "status": job.status, "lease_expires_at_utc": utc_string(expiry)}


def complete_job(
    context: GatewayContext,
    job_id: Any,
    lease_token: Any,
    result: Any,
) -> dict[str, Any]:
    job = _job(job_id, context, lock=True)
    if job.status == "Completed":
        _assert_lease(job, context, lease_token, allow_completed=True)
        return {
            "job_id": job.name,
            "status": "Completed",
            "duplicate": True,
            "result": json.loads(job.result_json or "{}"),
        }
    _assert_lease(job, context, lease_token)
    if not isinstance(result, dict):
        raise GatewayAPIError("INVALID_RESULT", "result must be an object.")
    result = sanitized(result)
    voucher_id = result.get("tally_voucher_id")
    voucher_number = result.get("tally_voucher_number")
    if not isinstance(voucher_id or voucher_number, str) or not (voucher_id or voucher_number).strip():
        raise GatewayAPIError(
            "INVALID_RESULT", "A Tally voucher identifier or voucher number is required."
        )
    log = create_sync_log(
        operation="Gateway Create Sales Order",
        direction="ERPNext to Tally",
        status="Success",
        reference_doctype=job.reference_doctype,
        reference_name=job.reference_name,
        queue_entry=job.name,
        idempotency_key=job.idempotency_key,
        result=None,
    )
    completed_at = now_datetime()
    _transition(
        job,
        "Completed",
        {
            "completed_at": completed_at,
            "sync_log": log,
            "result_json": json.dumps(result, ensure_ascii=False, sort_keys=True),
            "tally_voucher_id": voucher_id or voucher_number,
            "tally_master_id": result.get("tally_master_id"),
            "tally_guid": result.get("tally_guid"),
            "error_category": None,
            "error_code": None,
            "last_error": None,
            "next_retry_at": None,
            "reconciliation_state": "Matched",
        },
    )
    _mark_source(job, "Synced", log=log, voucher_id=voucher_id or voucher_number)
    return {
        "job_id": job.name,
        "status": "Completed",
        "duplicate": False,
        "completed_at_utc": utc_string(completed_at),
        "result": result,
    }


def retryable_failure(
    context: GatewayContext,
    job_id: Any,
    lease_token: Any,
    error_code: Any,
    message: Any,
    retry_after_seconds: Any = None,
) -> dict[str, Any]:
    job = _job(job_id, context, lock=True)
    _assert_lease(job, context, lease_token)
    if not isinstance(error_code, str) or not error_code or len(error_code) > 100:
        raise GatewayAPIError("INVALID_FAILURE", "error_code is invalid.")
    message = redact_text(message)
    maximum = cint(job.maximum_attempts or context.settings.max_retries)
    common = {
        "error_category": "Temporary",
        "error_code": error_code,
        "last_error": message,
        "lease_token_hash": None,
        "lease_owner": None,
        "lease_started_at": None,
        "lease_expires_at": None,
    }
    if cint(job.attempts) >= maximum:
        _transition(job, "Exception", common)
        exception_name = _exception_for_job(
            job,
            exception_type="Retry Exhausted",
            error_code="MAXIMUM_ATTEMPTS_EXCEEDED",
            message=message or "Maximum gateway retry attempts were exhausted.",
            recommended_action="Confirm Tally did not create the order, correct connectivity or availability, then retry manually.",
        )
        _mark_source(job, "Exception")
        return {"job_id": job.name, "status": "Exception", "exception": exception_name}
    if retry_after_seconds is None:
        retry_after_seconds = _retry_delay(context, cint(job.attempts))
    try:
        retry_after_seconds = int(retry_after_seconds)
    except (TypeError, ValueError) as exc:
        raise GatewayAPIError("INVALID_FAILURE", "retry_after_seconds must be an integer.") from exc
    retry_after_seconds = min(max(retry_after_seconds, 1), 86400)
    next_retry = now_datetime() + timedelta(seconds=retry_after_seconds)
    _transition(
        job,
        "Retry Pending",
        {**common, "next_retry_at": next_retry},
    )
    _mark_source(job, "Queued")
    return {
        "job_id": job.name,
        "status": "Retry Pending",
        "next_retry_at_utc": utc_string(next_retry),
        "retry_after_seconds": retry_after_seconds,
    }


def permanent_failure(
    context: GatewayContext,
    job_id: Any,
    lease_token: Any,
    error_category: Any,
    error_code: Any,
    message: Any,
    master_mismatch: Any = None,
) -> dict[str, Any]:
    job = _job(job_id, context, lock=True)
    _assert_lease(job, context, lease_token)
    if error_category not in {"Validation", "Master Data"}:
        raise GatewayAPIError(
            "INVALID_FAILURE", "error_category must be Validation or Master Data."
        )
    if not isinstance(error_code, str) or not error_code or len(error_code) > 100:
        raise GatewayAPIError("INVALID_FAILURE", "error_code is invalid.")
    message = redact_text(message)
    mismatch = None
    if master_mismatch is not None:
        if not isinstance(master_mismatch, dict):
            raise GatewayAPIError("INVALID_MASTER_MISMATCH", "master_mismatch must be an object.")
        required = {"master_type", "erpnext_field", "erpnext_value", "tally_result", "source_document", "required_user_action"}
        if not required.issubset(master_mismatch):
            raise GatewayAPIError(
                "INVALID_MASTER_MISMATCH", "master_mismatch is missing required properties."
            )
        mismatch = sanitized(master_mismatch)
    _transition(
        job,
        "Exception",
        {
            "error_category": error_category,
            "error_code": error_code,
            "last_error": message,
            "result_json": json.dumps({"master_mismatch": mismatch} if mismatch else {}, sort_keys=True),
            "lease_token_hash": None,
            "lease_owner": None,
            "lease_started_at": None,
            "lease_expires_at": None,
            "next_retry_at": None,
        },
    )
    recommended_action = (
        mismatch.get("required_user_action")
        if mismatch
        else "Correct the source validation issue, confirm Tally state, and retry manually."
    )
    exception_name = _exception_for_job(
        job,
        exception_type="Master Mismatch" if mismatch else "Validation",
        error_code=error_code,
        message=message,
        recommended_action=recommended_action,
        mismatch=mismatch,
    )
    _mark_source(job, "Exception")
    return {"job_id": job.name, "status": "Exception", "exception": exception_name}


def job_status(context: GatewayContext, job_id: Any) -> dict[str, Any]:
    job = _job(job_id, context)
    if job.gateway and job.gateway != context.gateway_name:
        raise GatewayAPIError("JOB_OWNERSHIP_MISMATCH", "Job is owned by another gateway.", http_status=409)
    return _status_row(job)


def _status_row(job) -> dict[str, Any]:
    return {
        "job_id": job.name,
        "idempotency_key": job.idempotency_key,
        "status": job.status,
        "attempts": cint(job.attempts),
        "maximum_attempts": cint(job.maximum_attempts),
        "next_retry_at_utc": utc_string(job.next_retry_at),
        "lease_expires_at_utc": utc_string(job.lease_expires_at),
        "error_category": job.error_category,
        "error_code": job.error_code,
        "message": job.last_error,
        "tally_voucher_id": job.tally_voucher_id,
        "completed_at_utc": utc_string(job.completed_at),
        "reconciliation_state": job.reconciliation_state,
    }


def reconciliation_status(context: GatewayContext, job_ids: Any = None) -> dict[str, Any]:
    if job_ids is None:
        job_ids = []
    if not isinstance(job_ids, list) or len(job_ids) > 100 or not all(
        isinstance(value, str) and 0 < len(value) <= 140 for value in job_ids
    ):
        raise GatewayAPIError("INVALID_REQUEST", "job_ids must be an array of at most 100 identifiers.")
    filters: dict[str, Any] = {"erpnext_company": context.company}
    if job_ids:
        filters["name"] = ("in", job_ids)
    names = frappe.get_all(
        "Tally Sync Queue",
        filters=filters,
        pluck="name",
        order_by="creation desc",
        limit=100,
    )
    rows = []
    for name in names:
        job = frappe.get_doc("Tally Sync Queue", name)
        if job.gateway and job.gateway != context.gateway_name:
            continue
        rows.append(_status_row(job))
    return {"jobs": rows, "count": len(rows)}
