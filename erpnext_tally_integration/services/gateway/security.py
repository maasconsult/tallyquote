from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
from dataclasses import dataclass
from typing import Any

import frappe
from frappe.utils import now_datetime

from erpnext_tally_integration.services.gateway.serialization import utc_string
from erpnext_tally_integration.services.settings import IntegrationSettings, get_settings


MAX_REQUEST_BYTES = 128 * 1024
MAX_SHORT_STRING = 255
MAX_MESSAGE = 1000
SECRET_KEY = re.compile(
    r"(authorization|password|secret|token|api[_-]?key|private[_-]?key|cookie)", re.I
)
TOKEN_VALUE = re.compile(
    r"(token\s+)[A-Za-z0-9._:-]+|(bearer\s+)[A-Za-z0-9._~-]+", re.I
)


class GatewayAPIError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 400,
        retryable: bool = False,
        retry_after_seconds: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class GatewayContext:
    gateway_name: str
    gateway_id: str
    user: str
    company: str
    contract_version: str
    directions: frozenset[str]
    transaction_types: frozenset[str]
    settings: IntegrationSettings


def redact_text(value: Any, limit: int = MAX_MESSAGE) -> str:
    text = TOKEN_VALUE.sub(lambda match: f"{match.group(1) or match.group(2)}[REDACTED]", str(value or ""))
    return text[:limit]


def sanitized(value: Any, *, depth: int = 0) -> Any:
    if depth > 5:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        return {
            str(key)[:80]: "[REDACTED]"
            if SECRET_KEY.search(str(key))
            else sanitized(item, depth=depth + 1)
            for key, item in list(value.items())[:100]
        }
    if isinstance(value, (list, tuple)):
        return [sanitized(item, depth=depth + 1) for item in list(value)[:100]]
    if isinstance(value, str):
        return redact_text(value)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return redact_text(value)


def lease_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def lease_matches(token: str, expected_digest: str | None) -> bool:
    return bool(token and expected_digest) and hmac.compare_digest(
        lease_digest(token), expected_digest
    )


def response_envelope(
    contract_version: str,
    *,
    success: bool,
    data: Any = None,
    error_code: str | None = None,
    message: str | None = None,
    retryable: bool = False,
    retry_after_seconds: int | None = None,
) -> dict[str, Any]:
    return {
        "contract_version": contract_version or "1.0",
        "success": success,
        "server_time_utc": utc_string(now_datetime()),
        # Endpoint response models are already bounded and explicitly constructed.
        # Sanitizing the complete protocol payload here corrupts nested typed fields
        # and redacts the one-time lease token that a connector must receive.
        "data": data if data is not None else None,
        "error_code": error_code,
        "message": redact_text(message),
        "retryable": bool(retryable),
        "retry_after_seconds": retry_after_seconds,
    }


def validate_request_transport():
    request = getattr(getattr(frappe, "local", None), "request", None)
    if not request:
        return
    if request.method != "POST":
        raise GatewayAPIError("METHOD_NOT_ALLOWED", "Use HTTP POST.", http_status=405)
    if request.content_length and request.content_length > MAX_REQUEST_BYTES:
        raise GatewayAPIError("REQUEST_TOO_LARGE", "Request body is too large.", http_status=413)
    content_type = (request.content_type or "").split(";", 1)[0].lower()
    if content_type != "application/json":
        raise GatewayAPIError(
            "UNSUPPORTED_CONTENT_TYPE", "Content-Type must be application/json.", http_status=415
        )


def require_string(value: Any, fieldname: str, *, maximum: int = MAX_SHORT_STRING) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GatewayAPIError("INVALID_REQUEST", f"{fieldname} must be a non-empty string.")
    value = value.strip()
    if len(value) > maximum:
        raise GatewayAPIError("INVALID_REQUEST", f"{fieldname} exceeds its maximum length.")
    return value


def _record_security_failure(code: str, gateway_id: str | None = None):
    user = getattr(getattr(frappe, "session", None), "user", None) or "Unknown"
    evidence = {"code": code, "user": user[:140], "gateway_id": (gateway_id or "")[:64]}
    frappe.log_error(
        title=f"Tally gateway security: {code}"[:140],
        message=json.dumps(evidence, sort_keys=True),
    )


def _scope_values(value: str | None) -> frozenset[str]:
    return frozenset(item.strip() for item in (value or "").splitlines() if item.strip())


def require_gateway(
    gateway_id: Any,
    contract_version: Any,
    *,
    company: Any = None,
    direction: Any = None,
    transaction_type: Any = None,
) -> GatewayContext:
    validate_request_transport()
    gateway_id = require_string(gateway_id, "gateway_id", maximum=64)
    contract_version = require_string(contract_version, "contract_version", maximum=20)
    user = getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if user == "Guest":
        _record_security_failure("AUTHENTICATION_REQUIRED", gateway_id)
        raise GatewayAPIError(
            "AUTHENTICATION_REQUIRED", "Authentication is required.", http_status=401
        )
    if not frappe.db.get_value("User", user, "enabled"):
        _record_security_failure("USER_DISABLED", gateway_id)
        raise GatewayAPIError("USER_DISABLED", "The integration user is disabled.", http_status=403)
    if "Tally Gateway" not in frappe.get_roles(user):
        _record_security_failure("GATEWAY_ROLE_REQUIRED", gateway_id)
        raise GatewayAPIError(
            "GATEWAY_ROLE_REQUIRED", "The Tally Gateway role is required.", http_status=403
        )

    gateway_name = frappe.db.get_value(
        "Tally Gateway",
        {"gateway_id": gateway_id, "integration_user": user},
        "name",
    )
    if not gateway_name:
        _record_security_failure("GATEWAY_NOT_ASSIGNED", gateway_id)
        raise GatewayAPIError(
            "GATEWAY_NOT_ASSIGNED", "No gateway is assigned to this user.", http_status=403
        )
    gateway = frappe.get_doc("Tally Gateway", gateway_name)
    settings = get_settings()
    if not gateway.enabled or gateway.status == "Disabled":
        raise GatewayAPIError("GATEWAY_DISABLED", "The gateway is disabled.", http_status=403)
    if not settings.enabled or not settings.gateway_mode_enabled:
        raise GatewayAPIError("GATEWAY_MODE_DISABLED", "Gateway mode is disabled.", http_status=503)
    if gateway.erpnext_company != settings.erpnext_company:
        _record_security_failure("GATEWAY_COMPANY_CONFIGURATION_MISMATCH", gateway_id)
        raise GatewayAPIError(
            "GATEWAY_COMPANY_CONFIGURATION_MISMATCH",
            "Gateway company scope is invalid.",
            http_status=403,
        )
    if company is not None and company != gateway.erpnext_company:
        _record_security_failure("COMPANY_SCOPE_MISMATCH", gateway_id)
        raise GatewayAPIError("COMPANY_SCOPE_MISMATCH", "Company is outside gateway scope.", http_status=403)
    if contract_version != gateway.contract_version or contract_version != settings.contract_version:
        raise GatewayAPIError(
            "UNSUPPORTED_CONTRACT_VERSION",
            "The requested contract version is not supported.",
            http_status=409,
        )
    directions = _scope_values(gateway.supported_directions) & settings.supported_directions
    transaction_types = (
        _scope_values(gateway.supported_transaction_types)
        & settings.supported_transaction_types
    )
    if direction is not None and direction not in directions:
        raise GatewayAPIError("UNSUPPORTED_DIRECTION", "Direction is not supported.", http_status=409)
    if transaction_type is not None and transaction_type not in transaction_types:
        raise GatewayAPIError(
            "UNSUPPORTED_TRANSACTION_TYPE", "Transaction type is not supported.", http_status=409
        )
    return GatewayContext(
        gateway_name=gateway.name,
        gateway_id=gateway.gateway_id,
        user=user,
        company=gateway.erpnext_company,
        contract_version=contract_version,
        directions=directions,
        transaction_types=transaction_types,
        settings=settings,
    )


def safe_client_ip() -> str | None:
    raw = getattr(getattr(frappe, "local", None), "request_ip", None)
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw))
    except ValueError:
        return None
