from __future__ import annotations

import frappe


VAT_RATE = 15


def _configured_company() -> str | None:
    if not frappe.db.exists("DocType", "Tally Integration Settings"):
        return None
    company = frappe.db.get_single_value("Tally Integration Settings", "erpnext_company")
    return company if company and frappe.db.exists("Company", company) else None


def _vat_account(company: str) -> str:
    # Reuse a VAT ledger already present in this company, as requested. Prefer
    # an explicitly rated ledger but also support the common plain "VAT" name.
    for account_name in ("VAT 15%", "VAT"):
        account = frappe.db.get_value(
            "Account",
            {"company": company, "account_name": account_name, "is_group": 0},
            "name",
        )
        if account:
            return account

    parent = frappe.db.get_value(
        "Account",
        {"company": company, "account_name": ("in", ("Duties and Taxes", "Duties & Taxes")), "is_group": 1},
        "name",
    )
    if not parent:
        parent = frappe.db.get_value(
            "Account",
            {"company": company, "account_type": "Tax", "is_group": 1},
            "name",
        )
    if not parent:
        frappe.log_error(
            title=f"VAT setup skipped for {company}",
            message="No group account named Duties and Taxes was found.",
        )
        return ""

    return frappe.get_doc(
        {
            "doctype": "Account",
            "account_name": "VAT 15%",
            "parent_account": parent,
            "company": company,
            "account_type": "Tax",
            "tax_rate": VAT_RATE,
            "is_group": 0,
        }
    ).insert(ignore_permissions=True).name


def _matching_template(company: str, account: str) -> str | None:
    for row in frappe.get_all(
        "Sales Taxes and Charges",
        filters={"account_head": account, "rate": VAT_RATE},
        fields=["parent"],
    ):
        if frappe.db.get_value(
            "Sales Taxes and Charges Template", row.parent, "company"
        ) == company:
            return row.parent
    return None


def ensure_vat_setup() -> str | None:
    """Idempotently ensure the configured company has a 15% sales VAT template."""
    company = _configured_company()
    if not company:
        return None

    account = _vat_account(company)
    if not account:
        return None

    default_exists = bool(
        frappe.db.exists(
            "Sales Taxes and Charges Template",
            {"company": company, "is_default": 1, "disabled": 0},
        )
    )
    template = _matching_template(company, account)
    if template:
        if not default_exists and not frappe.db.get_value(
            "Sales Taxes and Charges Template", template, "disabled"
        ):
            frappe.db.set_value(
                "Sales Taxes and Charges Template", template, "is_default", 1
            )
        return template

    return frappe.get_doc(
        {
            "doctype": "Sales Taxes and Charges Template",
            "title": "VAT 15%",
            "company": company,
            "is_default": 0 if default_exists else 1,
            "taxes": [
                {
                    "charge_type": "On Net Total",
                    "account_head": account,
                    "description": "VAT 15%",
                    "rate": VAT_RATE,
                }
            ],
        }
    ).insert(ignore_permissions=True).name
