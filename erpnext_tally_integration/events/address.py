import frappe

from erpnext_tally_integration.services.queue import enqueue_master
from erpnext_tally_integration.services.settings import get_settings


def sync_linked_customers(doc, method=None):
    if getattr(frappe.flags, "in_tally_sync", False):
        return
    settings = get_settings()
    if not (settings.enabled and settings.direct_connect_enabled and settings.master_sync_enabled):
        return

    customers = {
        link.link_name
        for link in doc.get("links") or []
        if link.link_doctype == "Customer" and link.link_name
    }
    for customer in customers:
        if frappe.db.exists("Customer", customer):
            enqueue_master("Customer", customer, force=True)
