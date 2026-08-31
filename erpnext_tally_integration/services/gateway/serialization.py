from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo

from frappe.utils import get_datetime


def decimal_string(value: Any, places: int = 6) -> str:
    try:
        number = Decimal(str(value if value is not None else 0))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Invalid numeric value") from exc
    quantum = Decimal(1).scaleb(-places)
    return format(number.quantize(quantum, rounding=ROUND_HALF_UP), "f")


def date_string(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return get_datetime(value).date().isoformat()


def utc_string(value: Any) -> str | None:
    if value in (None, ""):
        return None
    parsed = get_datetime(value)
    if parsed.tzinfo is None:
        try:
            from frappe.utils import get_system_timezone

            parsed = parsed.replace(tzinfo=ZoneInfo(get_system_timezone()))
        except Exception:
            # Pure unit-test and pre-site contexts have no System Settings cache.
            parsed = parsed.replace(tzinfo=timezone.utc)
        parsed = parsed.astimezone(timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.isoformat(timespec="seconds").replace("+00:00", "Z")


def scalar(value: Any) -> str | int | bool | None:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, (date, datetime)):
        return utc_string(value) if isinstance(value, datetime) else date_string(value)
    if isinstance(value, (float, Decimal)):
        return decimal_string(value)
    return str(value)
