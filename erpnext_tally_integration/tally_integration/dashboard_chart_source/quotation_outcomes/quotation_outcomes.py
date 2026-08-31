from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_to_date, formatdate, getdate, nowdate
from frappe.utils.dashboard import cache_source
from frappe.utils.dateutils import get_from_date_from_timespan, get_period_ending


_INCREMENTS = {
    "Daily": {"days": 1},
    "Weekly": {"days": 7},
    "Monthly": {"months": 1},
    "Quarterly": {"months": 3},
    "Yearly": {"years": 1},
}


@frappe.whitelist()
@cache_source
def get(
    chart_name=None,
    chart=None,
    no_cache=None,
    filters=None,
    from_date=None,
    to_date=None,
    timespan=None,
    time_interval=None,
    heatmap_year=None,
):
    if not frappe.has_permission("Quotation", "read"):
        frappe.throw(_("Not permitted to view Quotations."), frappe.PermissionError)

    if chart_name:
        chart = frappe.get_doc("Dashboard Chart", chart_name)
    elif isinstance(chart, str | dict):
        chart = frappe._dict(frappe.parse_json(chart))
    filters = frappe.parse_json(filters) or frappe.parse_json(chart.filters_json) or {}
    interval = time_interval or chart.time_interval or "Monthly"
    timespan = timespan or chart.timespan or "Last Year"
    to_date = getdate(to_date or chart.to_date or nowdate())
    from_date = getdate(
        from_date
        or (chart.from_date if timespan == "Select Date Range" else None)
        or get_from_date_from_timespan(to_date, timespan)
    )

    periods = _get_periods(from_date, to_date, interval)
    values = {period: [0, 0, 0] for period in periods}
    query_filters = {
        "transaction_date": ["between", [from_date, to_date]],
        "docstatus": ["<", 2],
    }
    if filters.get("company"):
        query_filters["company"] = filters["company"]

    rows = frappe.get_all(
        "Quotation",
        fields=["transaction_date", "docstatus", "status", "tally_is_approved"],
        filters=query_filters,
        limit_page_length=0,
    )
    for row in rows:
        period = getdate(get_period_ending(row.transaction_date, interval))
        if period not in values:
            continue
        values[period][0] += 1
        values[period][1] += int(
            row.docstatus == 1 and row.tally_is_approved and row.status != "Lost"
        )
        values[period][2] += int(row.status == "Lost")

    return {
        "labels": [formatdate(period) for period in periods],
        "datasets": [
            {"name": _("Total Quotes"), "values": [values[p][0] for p in periods]},
            {"name": _("Won"), "values": [values[p][1] for p in periods]},
            {"name": _("Lost"), "values": [values[p][2] for p in periods]},
        ],
    }


def _get_periods(from_date, to_date, interval):
    increment = _INCREMENTS.get(interval, _INCREMENTS["Monthly"])
    periods = [getdate(get_period_ending(from_date, interval))]
    final_period = getdate(get_period_ending(to_date, interval))
    while periods[-1] < final_period:
        next_date = add_to_date(periods[-1], **increment)
        next_period = getdate(get_period_ending(next_date, interval))
        if next_period <= periods[-1]:
            break
        periods.append(next_period)
    return periods
