import frappe

from erpnext_tally_integration.services.exceptions import create_exception
from erpnext_tally_integration.services.queue import enqueue_quotation
from erpnext_tally_integration.services.settings import get_settings


def _qualifies(doc) -> bool:
    settings = get_settings()
    workflow_state = (getattr(doc, "workflow_state", None) or "").strip()
    return (
        settings.enabled
        and doc.docstatus == 1
        and (not settings.approved_states or workflow_state in settings.approved_states)
    )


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

