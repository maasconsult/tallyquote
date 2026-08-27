from __future__ import annotations

import uuid
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, strip_html

from erpnext_tally_integration.services.client import TallyClient, TallyImportError
from erpnext_tally_integration.services.exceptions import block_with_exception
from erpnext_tally_integration.services.logging import create_sync_log
from erpnext_tally_integration.services.masters import (
    display_name,
    ensure_configured_ledger,
    ensure_master,
)
from erpnext_tally_integration.services.settings import get_settings
from erpnext_tally_integration.services.xml_builder import sales_order_xml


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


def _validate_quotation(doc, settings):
    if doc.docstatus != 1:
        block_with_exception(
            "Validation",
            _("Quotation {0} is not submitted.").format(doc.name),
            reference_doctype="Quotation",
            reference_name=doc.name,
            recommended_action="Submit and approve the quotation before retrying.",
        )
    workflow_state = (getattr(doc, "workflow_state", None) or "").strip()
    if settings.approved_states and workflow_state not in settings.approved_states:
        block_with_exception(
            "Validation",
            _("Quotation workflow state {0} is not configured as approved.").format(
                workflow_state or "(empty)"
            ),
            reference_doctype="Quotation",
            reference_name=doc.name,
            recommended_action="Approve the quotation or update the approved workflow states.",
        )
    if doc.quotation_to != "Customer" or not doc.party_name:
        block_with_exception(
            "Validation",
            _("Only customer quotations can be synchronized as Tally Sales Orders."),
            reference_doctype="Quotation",
            reference_name=doc.name,
        )
    if not doc.items:
        block_with_exception(
            "Validation",
            _("Quotation has no items."),
            reference_doctype="Quotation",
            reference_name=doc.name,
        )
    if doc.company != settings.erpnext_company:
        block_with_exception(
            "Validation",
            _("Quotation company {0} does not match configured ERPNext company {1}.").format(
                doc.company, settings.erpnext_company
            ),
            reference_doctype="Quotation",
            reference_name=doc.name,
            recommended_action="Use the matching integration settings/company before retrying.",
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
        "narration": strip_html(doc.terms or ""),
        "items": items,
        "ledger_entries": ledger_entries,
        "grand_total": grand_total,
        **address,
    }


def create_sales_order(quotation_name: str, queue_entry: str | None = None):
    settings = get_settings()
    quotation = frappe.get_doc("Quotation", quotation_name)
    payload = build_order_payload(quotation, queue_entry)
    request = sales_order_xml(settings.company, payload)
    client = TallyClient(settings)
    try:
        result, duration = client.import_xml(request)
    except TallyImportError as exc:
        log = create_sync_log(
            operation="Create Sales Order",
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
        operation="Create Sales Order",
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
