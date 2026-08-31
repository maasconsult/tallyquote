from __future__ import annotations

import uuid
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, strip_html

from erpnext_tally_integration.services.client import TallyClient, TallyImportError
from erpnext_tally_integration.services.eligibility import quotation_eligibility
from erpnext_tally_integration.services.exceptions import block_with_exception
from erpnext_tally_integration.services.logging import create_sync_log
from erpnext_tally_integration.services.masters import (
    ensure_configured_ledger,
    ensure_master,
)
from erpnext_tally_integration.services.settings import get_settings
from erpnext_tally_integration.services.response import parse_export_objects
from erpnext_tally_integration.services.xml_builder import export_collection_xml, sales_order_xml


def _address_values(name: str | None) -> dict:
    if not name or not frappe.db.exists("Address", name):
        return {}
    address = frappe.get_doc("Address", name)
    return {
        "address_lines": [
            line
            for line in (address.address_line1, address.address_line2, address.city, address.pincode)
            if line
        ],
        "place_of_supply": address.state,
    }


def _sales_user_cost_center(doc, settings) -> tuple[str | None, str]:
    user = frappe.db.get_value(
        "User", doc.owner, ["full_name", "username"], as_dict=True
    )
    display = (user.full_name if user else None) or doc.owner
    candidates = {
        value.strip().casefold()
        for value in (display, user.username if user else None, doc.owner)
        if value and value.strip()
    }
    request = export_collection_xml(settings.company, "CostCentre", ("Name",))
    response, _duration = TallyClient(settings).post(request)
    for cost_center in parse_export_objects(response, ("COSTCENTRE",)):
        name = cost_center.get("NAME", "").strip()
        if name.casefold() in candidates:
            return name, display
    return None, display


def _validate_quotation(doc, settings):
    eligibility = quotation_eligibility(doc, settings)
    if not eligibility.eligible:
        block_with_exception(
            "Validation",
            _("Quotation {0} is not eligible: {1}").format(doc.name, eligibility.message),
            reference_doctype="Quotation",
            reference_name=doc.name,
            differences={"error_code": eligibility.code},
            recommended_action="Correct the quotation eligibility issue and retry manually.",
        )


def build_order_payload(doc, queue_entry: str | None = None) -> dict:
    settings = get_settings()
    _validate_quotation(doc, settings)

    customer = frappe.get_doc("Customer", doc.party_name)
    customer_mapping = ensure_master(customer, queue_entry=queue_entry)
    ensure_configured_ledger(settings.sales_ledger, "Sales Accounts", queue_entry)

    items = []
    item_total = Decimal("0")
    for row in doc.items:
        item = frappe.get_doc("Item", row.item_code)
        item_mapping = ensure_master(item, queue_entry=queue_entry)
        uom = row.uom or item.stock_uom
        uom_mapping = ensure_master(frappe.get_doc("UOM", uom), queue_entry=queue_entry)
        godown = settings.godown
        if getattr(row, "warehouse", None):
            warehouse = frappe.get_doc("Warehouse", row.warehouse)
            warehouse_mapping = ensure_master(warehouse, queue_entry=queue_entry)
            godown = warehouse_mapping.tally_name

        amount = Decimal(str(row.net_amount if row.net_amount is not None else row.amount))
        item_total += amount
        items.append(
            {
                "name": item_mapping.tally_name,
                "description": strip_html(row.description or ""),
                "qty": row.qty,
                "uom": uom_mapping.tally_name,
                "rate": row.net_rate if row.net_rate is not None else row.rate,
                "amount": amount,
                "godown": godown,
                "delivery_date": getattr(row, "schedule_date", None)
                or getattr(doc, "valid_till", None),
                "sales_ledger": settings.sales_ledger,
            }
        )

    ledger_entries = []
    ledger_total = Decimal("0")
    for tax in doc.taxes or []:
        if not tax.account_head:
            continue
        amount = Decimal(
            str(
                tax.tax_amount_after_discount_amount
                if tax.tax_amount_after_discount_amount is not None
                else tax.tax_amount
            )
        )
        if not amount:
            continue
        account = frappe.get_doc("Account", tax.account_head)
        account_mapping = ensure_master(account, queue_entry=queue_entry)
        ledger_entries.append({"name": account_mapping.tally_name, "amount": amount})
        ledger_total += amount

    grand_total = Decimal(str(doc.rounded_total or doc.grand_total))
    difference = grand_total - item_total - ledger_total
    rounding_adjustment = Decimal(str(getattr(doc, "rounding_adjustment", None) or 0))
    if difference and abs(difference - rounding_adjustment) <= Decimal("0.01"):
        round_off_account = frappe.db.get_value(
            "Company", settings.erpnext_company, "round_off_account"
        )
        if round_off_account:
            account = frappe.get_doc("Account", round_off_account)
            account_mapping = ensure_master(account, queue_entry=queue_entry)
            ledger_entries.append({"name": account_mapping.tally_name, "amount": difference})
            ledger_total += difference
            difference = grand_total - item_total - ledger_total
    if abs(difference) > Decimal("0.01"):
        block_with_exception(
            "Validation",
            _("Quotation totals cannot be represented safely in Tally. Difference: {0}").format(
                difference
            ),
            reference_doctype="Quotation",
            reference_name=doc.name,
            queue_entry=queue_entry,
            differences={
                "item_total": str(item_total),
                "ledger_total": str(ledger_total),
                "grand_total": str(grand_total),
                "difference": str(difference),
            },
            recommended_action="Review discounts, rounding, and tax ledger mappings.",
        )

    address = _address_values(doc.customer_address or doc.shipping_address_name)
    tax_id = getattr(doc, "tax_id", None) or getattr(customer, "tax_id", None)
    cost_center, sales_user = _sales_user_cost_center(doc, settings)
    narration = strip_html(doc.terms or "").strip()
    if not cost_center:
        narration = "\n".join(
            value for value in (narration, _("Sales User: {0}").format(sales_user)) if value
        )
    remote_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"erpnext://Quotation/{doc.name}"))
    return {
        "remote_id": remote_id,
        "voucher_type": settings.voucher_type,
        "date": doc.transaction_date,
        "delivery_date": doc.valid_till,
        "number": doc.name,
        "party_name": customer_mapping.tally_name,
        "customer_name": doc.customer_name,
        "customer_reference": doc.order_type if hasattr(doc, "order_type") else doc.name,
        "currency": doc.currency,
        "tax_id": tax_id,
        "shipping_rule": getattr(doc, "shipping_rule", None),
        "shipping_address_name": doc.shipping_address_name,
        "narration": narration,
        "cost_center": cost_center,
        "items": items,
        "ledger_entries": ledger_entries,
        "grand_total": grand_total,
        **address,
    }


def create_sales_order(quotation_name: str, queue_entry: str | None = None):
    settings = get_settings()
    quotation = frappe.get_doc("Quotation", quotation_name)
    payload = build_order_payload(quotation, queue_entry)
    action = "Alter" if quotation.tally_voucher_id else "Create"
    request = sales_order_xml(settings.company, payload, action=action)
    client = TallyClient(settings)
    try:
        result, duration = client.import_xml(request)
    except TallyImportError as exc:
        log = create_sync_log(
            operation=f"{action} Sales Order",
            direction="ERPNext to Tally",
            status="Failed",
            reference_doctype="Quotation",
            reference_name=quotation.name,
            queue_entry=queue_entry,
            request_xml=request,
            response_xml=exc.result.raw if exc.result else None,
            result=exc.result,
            error_message=str(exc),
        )
        frappe.db.set_value(
            "Quotation",
            quotation.name,
            {"tally_sync_status": "Exception", "tally_sync_log": log},
            update_modified=False,
        )
        raise

    log = create_sync_log(
        operation=f"{action} Sales Order",
        direction="ERPNext to Tally",
        status="Success",
        reference_doctype="Quotation",
        reference_name=quotation.name,
        queue_entry=queue_entry,
        request_xml=request,
        result=result,
        duration_ms=duration,
    )
    frappe.db.set_value(
        "Quotation",
        quotation.name,
        {
            "tally_sync_status": "Synced",
            "tally_sync_log": log,
            "tally_voucher_id": result.last_voucher_id,
            "tally_last_synced_at": now_datetime(),
        },
        update_modified=False,
    )
    return {"log": log, "voucher_id": result.last_voucher_id}
