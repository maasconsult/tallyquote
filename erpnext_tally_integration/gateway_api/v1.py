from __future__ import annotations

import json
import inspect
from datetime import timezone
from functools import wraps
from typing import Any
from zoneinfo import ZoneInfo

import frappe
from frappe.utils import get_datetime, get_system_timezone, now_datetime

from erpnext_tally_integration.services.gateway.lifecycle import (
    claim_jobs,
    complete_job,
    job_status as get_job_status,
    permanent_failure as record_permanent_failure,
    reconciliation_status as get_reconciliation_status,
    renew_lease as renew_job_lease,
    retryable_failure as record_retryable_failure,
)
from erpnext_tally_integration.services.gateway.security import (
    GatewayAPIError,
    require_gateway,
    require_string,
    response_envelope,
    safe_client_ip,
)
from erpnext_tally_integration.services.gateway.serialization import utc_string


def _object(value: Any, fieldname: str) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise GatewayAPIError("INVALID_REQUEST", f"{fieldname} must be a JSON object.") from exc
    if not isinstance(value, dict):
        raise GatewayAPIError("INVALID_REQUEST", f"{fieldname} must be an object.")
    return value


def _array(value: Any, fieldname: str) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise GatewayAPIError("INVALID_REQUEST", f"{fieldname} must be a JSON array.") from exc
    if not isinstance(value, list):
        raise GatewayAPIError("INVALID_REQUEST", f"{fieldname} must be an array.")
    return value


def _aware_utc(value: Any):
    parsed = get_datetime(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(get_system_timezone()))
    return parsed.astimezone(timezone.utc)


def _system_naive(value: Any):
    parsed = get_datetime(value)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
    return parsed


def gateway_endpoint(fn):
    signature = inspect.signature(fn)

    @wraps(fn)
    def wrapped(*args, **kwargs):
        version = kwargs.get("contract_version") or "1.0"
        try:
            try:
                signature.bind(*args, **kwargs)
            except TypeError as exc:
                raise GatewayAPIError("INVALID_REQUEST", "Required request properties are missing or invalid.") from exc
            request = getattr(getattr(frappe, "local", None), "request", None)
            if request and (body := request.get_json(silent=True)) is not None:
                if not isinstance(body, dict):
                    raise GatewayAPIError("INVALID_REQUEST", "The JSON body must be an object.")
                unknown = set(body) - set(signature.parameters)
                if unknown:
                    raise GatewayAPIError(
                        "INVALID_REQUEST", "The request contains unsupported properties."
                    )
            data = fn(*args, **kwargs)
            return response_envelope(
                str(version), success=True, data=data, message="Request completed."
            )
        except GatewayAPIError as exc:
            if hasattr(frappe.local, "response"):
                frappe.local.response.http_status_code = exc.http_status
            return response_envelope(
                str(version),
                success=False,
                error_code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
                retry_after_seconds=exc.retry_after_seconds,
            )
        except Exception as exc:
            frappe.log_error(
                title="Tally gateway internal error",
                message=f"Endpoint {fn.__name__} failed with {type(exc).__name__}.",
            )
            if hasattr(frappe.local, "response"):
                frappe.local.response.http_status_code = 500
            return response_envelope(
                str(version),
                success=False,
                error_code="INTERNAL_ERROR",
                message="The gateway request could not be completed.",
                retryable=True,
                retry_after_seconds=30,
            )

    return frappe.whitelist(methods=["POST"])(wrapped)


@gateway_endpoint
def validate_gateway(contract_version: Any, gateway_id: Any, company: Any):
    context = require_gateway(gateway_id, contract_version, company=company)
    return {
        "gateway_id": context.gateway_id,
        "display_name": frappe.db.get_value("Tally Gateway", context.gateway_name, "display_name"),
        "company": context.company,
        "status": frappe.db.get_value("Tally Gateway", context.gateway_name, "status"),
        "directions": sorted(context.directions),
        "transaction_types": sorted(context.transaction_types),
    }


@gateway_endpoint
def heartbeat(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    connector_version: Any,
    tally_reachable: Any,
    tally_version: Any = None,
    selected_tally_company: Any = None,
    last_successful_poll: Any = None,
    health_summary: Any = None,
):
    context = require_gateway(gateway_id, contract_version, company=company)
    connector_version = require_string(connector_version, "connector_version", maximum=50)
    if not isinstance(tally_reachable, bool):
        raise GatewayAPIError("INVALID_REQUEST", "tally_reachable must be a boolean.")
    if tally_version is not None and (not isinstance(tally_version, str) or len(tally_version) > 50):
        raise GatewayAPIError("INVALID_REQUEST", "tally_version is invalid.")
    if selected_tally_company is not None and (
        not isinstance(selected_tally_company, str) or len(selected_tally_company) > 255
    ):
        raise GatewayAPIError("INVALID_REQUEST", "selected_tally_company is invalid.")
    if health_summary is not None and (
        not isinstance(health_summary, str) or len(health_summary) > 500
    ):
        raise GatewayAPIError("INVALID_REQUEST", "health_summary is invalid.")
    poll_time = None
    if last_successful_poll:
        try:
            poll_time = get_datetime(last_successful_poll)
        except Exception as exc:
            raise GatewayAPIError("INVALID_REQUEST", "last_successful_poll is invalid.") from exc
        if _aware_utc(poll_time) > _aware_utc(now_datetime()):
            raise GatewayAPIError("INVALID_REQUEST", "last_successful_poll cannot be in the future.")
        poll_time = _system_naive(poll_time)
    company_match = not selected_tally_company or selected_tally_company == context.settings.company
    frappe.db.set_value(
        "Tally Gateway",
        context.gateway_name,
        {
            "status": "Online",
            "software_version": connector_version,
            "last_heartbeat": now_datetime(),
            "last_ip": safe_client_ip(),
            "last_tally_status": "Reachable" if tally_reachable else "Unreachable",
            "tally_version": tally_version,
            "selected_tally_company": selected_tally_company,
            "last_successful_poll": poll_time,
            "last_health_summary": health_summary,
            "last_error_summary": None if tally_reachable and company_match else (
                "Configured Tally company is not selected."
                if not company_match
                else "Tally is not reachable from the connector."
            ),
        },
        update_modified=False,
    )
    return {
        "gateway_id": context.gateway_id,
        "status": "Online",
        "tally_reachable": tally_reachable,
        "selected_tally_company_matches": company_match,
        "next_heartbeat_seconds": context.settings.heartbeat_interval_seconds,
        "polling_interval_seconds": context.settings.polling_interval_seconds,
    }


@gateway_endpoint
def claim(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    batch_size: Any = 1,
    direction: Any = "ERPNext to Tally",
    transaction_type: Any = "Sales Order",
):
    context = require_gateway(
        gateway_id,
        contract_version,
        company=company,
        direction=direction,
        transaction_type=transaction_type,
    )
    jobs = claim_jobs(context, batch_size)
    return {"jobs": jobs, "count": len(jobs), "poll_after_seconds": context.settings.polling_interval_seconds}


@gateway_endpoint
def renew_lease(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    job_id: Any,
    lease_token: Any,
):
    context = require_gateway(
        gateway_id, contract_version, company=company, direction="ERPNext to Tally", transaction_type="Sales Order"
    )
    return renew_job_lease(context, job_id, lease_token)


@gateway_endpoint
def complete(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    job_id: Any,
    lease_token: Any,
    result: Any,
):
    context = require_gateway(
        gateway_id, contract_version, company=company, direction="ERPNext to Tally", transaction_type="Sales Order"
    )
    return complete_job(context, job_id, lease_token, _object(result, "result"))


@gateway_endpoint
def retryable_failure(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    job_id: Any,
    lease_token: Any,
    error_code: Any,
    message: Any,
    retry_after_seconds: Any = None,
):
    context = require_gateway(
        gateway_id, contract_version, company=company, direction="ERPNext to Tally", transaction_type="Sales Order"
    )
    return record_retryable_failure(
        context, job_id, lease_token, error_code, message, retry_after_seconds
    )


@gateway_endpoint
def permanent_failure(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    job_id: Any,
    lease_token: Any,
    error_category: Any,
    error_code: Any,
    message: Any,
    master_mismatch: Any = None,
):
    context = require_gateway(
        gateway_id, contract_version, company=company, direction="ERPNext to Tally", transaction_type="Sales Order"
    )
    mismatch = None if master_mismatch is None else _object(master_mismatch, "master_mismatch")
    return record_permanent_failure(
        context,
        job_id,
        lease_token,
        error_category,
        error_code,
        message,
        mismatch,
    )


@gateway_endpoint
def job_status(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    job_id: Any,
):
    context = require_gateway(gateway_id, contract_version, company=company)
    return get_job_status(context, job_id)


@gateway_endpoint
def reconciliation_status(
    contract_version: Any,
    gateway_id: Any,
    company: Any,
    job_ids: Any = None,
):
    context = require_gateway(gateway_id, contract_version, company=company)
    return get_reconciliation_status(context, _array(job_ids, "job_ids"))


@gateway_endpoint
def bootstrap(contract_version: Any, gateway_id: Any, company: Any):
    context = require_gateway(gateway_id, contract_version, company=company)
    return {
        "gateway_id": context.gateway_id,
        "company": context.company,
        "target_tally_company": context.settings.company,
        "contract_version": context.contract_version,
        "directions": sorted(context.directions),
        "transaction_types": sorted(context.transaction_types),
        "heartbeat_interval_seconds": context.settings.heartbeat_interval_seconds,
        "offline_threshold_seconds": context.settings.gateway_offline_threshold_seconds,
        "polling_interval_seconds": context.settings.polling_interval_seconds,
        "job_lease_seconds": context.settings.job_lease_seconds,
        "maximum_batch_size": context.settings.maximum_batch_size,
        "maximum_attempts": context.settings.max_retries,
        "retry_delay_seconds": context.settings.retry_delay_minutes * 60,
        "retry_backoff_multiplier": context.settings.retry_backoff_multiplier,
        "auto_create_missing_masters": context.settings.auto_create_masters,
        "master_defaults": {
            "debtor_group": context.settings.debtor_group,
            "stock_group": context.settings.stock_group,
            "tax_group": context.settings.tax_group,
            "godown": context.settings.godown,
        },
        "naming": {
            "preserve_source_name": context.settings.preserve_quotation_name,
            "sales_order_voucher_type": context.settings.voucher_type,
        },
        "server_time_utc": utc_string(now_datetime()),
    }
