from __future__ import annotations

from datetime import timedelta
from typing import Any
import uuid

import frappe
from frappe.utils import now_datetime, strip_html

from erpnext_tally_integration.services.eligibility import require_eligible_quotation
from erpnext_tally_integration.services.gateway.serialization import (
    date_string,
    decimal_string,
    scalar,
    utc_string,
)
from erpnext_tally_integration.services.settings import IntegrationSettings, get_settings


SENSITIVE_FIELD_FRAGMENTS = ("password", "secret", "token", "private_key", "api_key")


def _address(name: str | None) -> dict[str, Any] | None:
    if not name or not frappe.db.exists("Address", name):
        return None
    doc = frappe.get_doc("Address", name)
    return {
        "name": doc.name,
        "title": doc.address_title,
        "type": doc.address_type,
        "line1": doc.address_line1,
        "line2": doc.address_line2,
        "city": doc.city,
        "county": doc.county,
        "state": doc.state,
        "postal_code": doc.pincode,
        "country": doc.country,
        "email": doc.email_id,
        "phone": doc.phone,
        "tax_id": getattr(doc, "tax_id", None),
    }


def _contact(doc) -> dict[str, Any] | None:
    contact_name = getattr(doc, "contact_person", None)
    if not contact_name or not frappe.db.exists("Contact", contact_name):
        return None
    contact = frappe.get_doc("Contact", contact_name)
    return {
        "name": contact.name,
        "full_name": contact.full_name,
        "email": getattr(doc, "contact_email", None) or contact.email_id,
        "phone": getattr(doc, "contact_mobile", None) or contact.mobile_no,
    }


def _mapped_name(master_type: str, doctype: str, name: str, fallback: str, tally_company: str):
    mapped = frappe.db.get_value(
        "Tally Master Mapping",
        {
            "tally_company": tally_company,
            "master_type": master_type,
            "erpnext_doctype": doctype,
            "erpnext_name": name,
            "status": ("!=", "Disabled"),
        },
        "tally_name",
    )
    return mapped or fallback


def _extensions(doc, settings: IntegrationSettings) -> dict[str, Any]:
    values = {}
    for fieldname in settings.custom_payload_fields:
        lowered = fieldname.casefold()
        if any(fragment in lowered for fragment in SENSITIVE_FIELD_FRAGMENTS):
            continue
        if not doc.meta.has_field(fieldname):
            continue
        value = doc.get(fieldname)
        if isinstance(value, (dict, list, tuple)):
            continue
        values[fieldname] = scalar(value)
    return values


def build_sales_order_envelope(
    doc,
    *,
    job_id: str,
    idempotency_key: str,
    created_at=None,
    settings: IntegrationSettings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    require_eligible_quotation(doc, settings)
    created_at = created_at or now_datetime()
    customer = frappe.get_doc("Customer", doc.party_name)
    customer_name = customer.customer_name or customer.name
    tally_customer = _mapped_name(
        "Customer", "Customer", customer.name, customer_name, settings.company
    )

    prerequisites: list[dict[str, Any]] = [
        {
            "master_type": "Customer",
            "erpnext_field": "party_name",
            "erpnext_value": customer_name,
            "expected_tally_name": tally_customer,
            "source_row": None,
        },
        {
            "master_type": "Sales Ledger",
            "erpnext_field": "default_sales_ledger",
            "erpnext_value": settings.sales_ledger,
            "expected_tally_name": settings.sales_ledger,
            "source_row": None,
        },
    ]
    items = []
    for row in doc.items:
        item = frappe.get_doc("Item", row.item_code)
        item_name = item.name if settings.item_name_source == "Item Code" else (item.item_name or item.name)
        tally_item = _mapped_name("Item", "Item", item.name, item_name, settings.company)
        uom = row.uom or item.stock_uom
        tally_uom = _mapped_name("UOM", "UOM", uom, uom, settings.company)
        warehouse = getattr(row, "warehouse", None)
        tally_warehouse = settings.godown
        if warehouse:
            warehouse_name = frappe.db.get_value("Warehouse", warehouse, "warehouse_name") or warehouse
            tally_warehouse = _mapped_name(
                "Warehouse", "Warehouse", warehouse, warehouse_name, settings.company
            )
            prerequisites.append(
                {
                    "master_type": "Warehouse",
                    "erpnext_field": "items.warehouse",
                    "erpnext_value": warehouse_name,
                    "expected_tally_name": tally_warehouse,
                    "source_row": row.name,
                }
            )
        prerequisites.extend(
            [
                {
                    "master_type": "Item",
                    "erpnext_field": "items.item_code",
                    "erpnext_value": item_name,
                    "expected_tally_name": tally_item,
                    "source_row": row.name,
                },
                {
                    "master_type": "Unit",
                    "erpnext_field": "items.uom",
                    "erpnext_value": uom,
                    "expected_tally_name": tally_uom,
                    "source_row": row.name,
                },
            ]
        )
        items.append(
            {
                "row_id": row.name,
                "line_number": int(row.idx),
                "item_code": row.item_code,
                "item_name": item.item_name,
                "tally_item_name": tally_item,
                "description": strip_html(row.description or ""),
                "quantity": decimal_string(row.qty),
                "stock_quantity": decimal_string(getattr(row, "stock_qty", 0)),
                "unit": tally_uom,
                "erpnext_unit": uom,
                "stock_unit": item.stock_uom,
                "conversion_factor": decimal_string(getattr(row, "conversion_factor", 1)),
                "rate": decimal_string(row.rate),
                "net_rate": decimal_string(row.net_rate),
                "amount": decimal_string(row.amount),
                "net_amount": decimal_string(row.net_amount),
                "base_rate": decimal_string(getattr(row, "base_rate", 0)),
                "base_net_rate": decimal_string(getattr(row, "base_net_rate", 0)),
                "base_amount": decimal_string(getattr(row, "base_amount", 0)),
                "base_net_amount": decimal_string(getattr(row, "base_net_amount", 0)),
                "discount_percentage": decimal_string(getattr(row, "discount_percentage", 0)),
                "discount_amount": decimal_string(getattr(row, "discount_amount", 0)),
                "margin_type": getattr(row, "margin_type", None),
                "margin_rate_or_amount": decimal_string(getattr(row, "margin_rate_or_amount", 0)),
                "warehouse": tally_warehouse,
                "erpnext_warehouse": warehouse,
                "delivery_date": date_string(
                    getattr(row, "schedule_date", None) or getattr(doc, "valid_till", None)
                ),
            }
        )

    taxes = []
    for row in doc.taxes or []:
        account_name = None
        if row.account_head:
            account_name = frappe.db.get_value("Account", row.account_head, "account_name") or row.account_head
            tally_ledger = _mapped_name(
                "Account", "Account", row.account_head, account_name, settings.company
            )
            prerequisites.append(
                {
                    "master_type": "Tax Ledger",
                    "erpnext_field": "taxes.account_head",
                    "erpnext_value": account_name,
                    "expected_tally_name": tally_ledger,
                    "source_row": row.name,
                }
            )
        else:
            tally_ledger = None
        taxes.append(
            {
                "row_id": row.name,
                "line_number": int(row.idx),
                "charge_type": row.charge_type,
                "account_head": row.account_head,
                "tally_ledger_name": tally_ledger,
                "description": row.description,
                "rate": decimal_string(row.rate),
                "tax_amount": decimal_string(row.tax_amount),
                "tax_amount_after_discount": decimal_string(
                    row.tax_amount_after_discount_amount
                ),
                "base_tax_amount": decimal_string(getattr(row, "base_tax_amount", 0)),
                "total": decimal_string(row.total),
                "included_in_print_rate": bool(row.included_in_print_rate),
                "add_or_deduct": getattr(row, "add_deduct_tax", None),
                "category": getattr(row, "category", None),
            }
        )

    payment_terms = [
        {
            "row_id": row.name,
            "payment_term": row.payment_term,
            "description": row.description,
            "due_date": date_string(row.due_date),
            "invoice_portion": decimal_string(row.invoice_portion),
            "payment_amount": decimal_string(row.payment_amount),
        }
        for row in (getattr(doc, "payment_schedule", None) or [])
    ]
    voucher_name = doc.name if settings.preserve_quotation_name else None
    return {
        "contract_version": settings.contract_version,
        "payload_version": "1.0",
        "job_id": job_id,
        "idempotency_key": idempotency_key,
        "job_type": "Sales Order",
        "direction": "ERPNext to Tally",
        "company": doc.company,
        "target_tally_company": settings.company,
        "source": {
            "doctype": "Quotation",
            "name": doc.name,
            "modified_utc": utc_string(doc.modified),
            "business_event": "approved",
        },
        "created_at_utc": utc_string(created_at),
        "expires_at_utc": utc_string(created_at + timedelta(days=7)),
        "transaction_date": date_string(doc.transaction_date),
        "valid_until": date_string(doc.valid_till),
        "currency": doc.currency,
        "conversion_rate": decimal_string(doc.conversion_rate),
        "selling_price_list": doc.selling_price_list,
        "price_list_currency": doc.price_list_currency,
        "plc_conversion_rate": decimal_string(doc.plc_conversion_rate),
        "customer": {
            "erpnext_id": customer.name,
            "name": customer_name,
            "tally_ledger_name": tally_customer,
            "tax_id": getattr(doc, "tax_id", None) or getattr(customer, "tax_id", None),
            "customer_group": customer.customer_group,
            "territory": customer.territory,
        },
        "billing_address": _address(doc.customer_address),
        "shipping_address": _address(doc.shipping_address_name),
        "contact": _contact(doc),
        "items": items,
        "taxes_and_charges_template": doc.taxes_and_charges,
        "taxes": taxes,
        "payment_terms_template": getattr(doc, "payment_terms_template", None),
        "payment_terms": payment_terms,
        "totals": {
            "total_quantity": decimal_string(doc.total_qty),
            "net_total": decimal_string(doc.net_total),
            "total_taxes_and_charges": decimal_string(doc.total_taxes_and_charges),
            "discount_amount": decimal_string(doc.discount_amount),
            "additional_discount_percentage": decimal_string(
                doc.additional_discount_percentage
            ),
            "apply_discount_on": doc.apply_discount_on,
            "grand_total": decimal_string(doc.grand_total),
            "rounding_adjustment": decimal_string(doc.rounding_adjustment),
            "rounded_total": decimal_string(doc.rounded_total),
            "base_grand_total": decimal_string(doc.base_grand_total),
        },
        "references": {
            "customer_reference": getattr(doc, "po_no", None),
            "order_type": getattr(doc, "order_type", None),
            "campaign": getattr(doc, "campaign", None),
            "source": getattr(doc, "source", None),
            "shipping_rule": getattr(doc, "shipping_rule", None),
        },
        "terms": strip_html(doc.terms or ""),
        "naming": {
            "preserve_source_name": settings.preserve_quotation_name,
            "voucher_number": voucher_name,
            "reference": doc.name,
            "voucher_type": settings.voucher_type,
            "remote_id": str(
                uuid.uuid5(uuid.NAMESPACE_URL, f"erpnext-tally:{idempotency_key}")
            ),
        },
        "required_masters": prerequisites,
        "extensions": _extensions(doc, settings),
    }
