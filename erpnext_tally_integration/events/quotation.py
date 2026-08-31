import frappe

from erpnext_tally_integration.services.exceptions import create_exception
from erpnext_tally_integration.services.eligibility import quotation_eligibility
from erpnext_tally_integration.services.queue import enqueue_quotation


def before_validate(doc, method=None):
    """Guarantee a configured default tax template even for mobile-created quotes."""
    if doc.docstatus or doc.taxes_and_charges or doc.get("taxes") or not doc.company:
        return

    template = frappe.db.get_value(
        "Sales Taxes and Charges Template",
        {"company": doc.company, "is_default": 1, "disabled": 0},
        "name",
    )
    if not template:
        return

    from erpnext.controllers.accounts_controller import get_taxes_and_charges

    doc.taxes_and_charges = template
    doc.extend(
        "taxes",
        get_taxes_and_charges("Sales Taxes and Charges Template", template),
    )


def _qualifies(doc) -> bool:
    return quotation_eligibility(doc).eligible


def _queue_if_approved(doc):
    if _qualifies(doc) and doc.tally_sync_status not in {"Queued", "In Progress", "Synced"}:
        enqueue_quotation(doc.name)


def on_submit(doc, method=None):
    _queue_if_approved(doc)


def on_update_after_submit(doc, method=None):
    _queue_if_approved(doc)


def _deletion_exception(doc, action: str):
    if doc.tally_sync_status != "Synced":
        return
    create_exception(
        "Document Cancelled" if action == "cancelled" else "Document Deleted",
        f"Quotation {doc.name} was {action} in ERPNext. Delete the corresponding Sales Order manually in TallyPrime.",
        reference_doctype="Quotation",
        reference_name=doc.name,
        recommended_action="Open TallyPrime, delete the linked Sales Order, then resolve this exception.",
    )


def on_cancel(doc, method=None):
    _deletion_exception(doc, "cancelled")
    frappe.db.set_value(
        "Quotation", doc.name, "tally_sync_status", "Exception", update_modified=False
    )


def on_trash(doc, method=None):
    _deletion_exception(doc, "deleted")
