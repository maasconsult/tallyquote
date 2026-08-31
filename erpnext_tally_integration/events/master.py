import frappe

from erpnext_tally_integration.services.exceptions import create_exception
from erpnext_tally_integration.services.masters import display_name, mapping_for
from erpnext_tally_integration.services.queue import enqueue_master
from erpnext_tally_integration.services.settings import get_settings


def _skip() -> bool:
    return bool(getattr(frappe.flags, "in_tally_sync", False))


def after_insert(doc, method=None):
    if _skip():
        return
    settings = get_settings()
    if settings.enabled and settings.direct_connect_enabled and settings.master_sync_enabled:
        enqueue_master(doc.doctype, doc.name, force=True)


def on_update(doc, method=None):
    if _skip() or doc.is_new():
        return
    settings = get_settings()
    if not settings.enabled or not settings.direct_connect_enabled or not settings.master_sync_enabled:
        return
    mapping = mapping_for(doc, settings)
    if not mapping:
        return
    current_name = display_name(doc, settings)
    if mapping.tally_name == current_name:
        enqueue_master(doc.doctype, doc.name, force=True)
        return
    mapping.db_set("status", "Name Mismatch", update_modified=False)
    create_exception(
        "Name Mismatch",
        f"{doc.doctype} {doc.name} was renamed in ERPNext but its linked Tally master still uses a different name.",
        reference_doctype=doc.doctype,
        reference_name=doc.name,
        master_type=doc.doctype,
        erpnext_name=current_name,
        tally_name=mapping.tally_name,
        mapping=mapping.name,
        recommended_action="Choose the authoritative name and apply it to both systems.",
    )


def on_trash(doc, method=None):
    if _skip():
        return
    settings = get_settings()
    mapping = mapping_for(doc, settings)
    if not mapping:
        return
    mapping.db_set("status", "Missing in ERPNext", update_modified=False)
    create_exception(
        "Master Deleted",
        f"{doc.doctype} {doc.name} was deleted in ERPNext. Delete or disable the linked Tally master manually.",
        reference_doctype=doc.doctype,
        reference_name=doc.name,
        master_type=doc.doctype,
        erpnext_name=display_name(doc, settings),
        tally_name=mapping.tally_name,
        mapping=mapping.name,
        recommended_action="Delete or disable the master in TallyPrime, then resolve this exception.",
    )
