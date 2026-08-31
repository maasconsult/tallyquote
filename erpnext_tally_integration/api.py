import frappe
from frappe import _

from erpnext_tally_integration.services.client import TallyClient
from erpnext_tally_integration.services.queue import enqueue_master, enqueue_quotation
from erpnext_tally_integration.services.settings import get_settings, workflow_is_approved
from erpnext_tally_integration.services.xml_builder import connection_test_xml


def _require_manager():
    if "Tally Integration Manager" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
        frappe.throw(_("Tally Integration Manager role is required."), frappe.PermissionError)


@frappe.whitelist()
def test_connection():
    _require_manager()
    settings = get_settings()
    if not settings.direct_connect_enabled:
        frappe.throw(_("Direct-connect mode is disabled."))
    request = connection_test_xml(settings.company)
    response, duration = TallyClient(settings).post(request)
    if "<STATUS>0</STATUS>" in response.upper():
        frappe.throw(_("TallyPrime responded, but the configured company or request was rejected."))
    return _("Connected to TallyPrime successfully in {0} ms.").format(duration)


@frappe.whitelist()
def sync_quotation(quotation: str, force: int = 0):
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("read")
    settings = get_settings()
    if doc.docstatus != 1 or not workflow_is_approved(doc, settings):
        frappe.throw(_("Only a submitted quotation marked Won can be synchronized to Tally."))
    return enqueue_quotation(doc.name, force=bool(int(force)))


@frappe.whitelist()
def set_quotation_as_won(quotation: str):
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("write")
    if doc.docstatus != 1:
        frappe.throw(_("Only a submitted quotation can be set as Won."))
    if doc.status == "Ordered":
        frappe.throw(_("An ordered quotation is already considered successful."))

    frappe.db.set_value(
        "Quotation",
        doc.name,
        {
            "status": "Open",
            "tally_is_approved": 1,
            "tally_is_lost": 0,
        },
        update_modified=True,
    )
    doc.reload()
    doc.add_comment("Label", _("Won"))

    from erpnext_tally_integration.events.quotation import _queue_if_approved

    _queue_if_approved(doc)
    return {"name": doc.name, "status": "Won"}


@frappe.whitelist()
def get_default_sales_taxes(company: str):
    """Return the active default used to initialize a mobile quotation."""
    if not frappe.has_permission("Quotation", "create"):
        frappe.throw(_("Not permitted to create Quotations."), frappe.PermissionError)
    return frappe.db.get_value(
        "Sales Taxes and Charges Template",
        {"company": company, "is_default": 1, "disabled": 0},
        "name",
    )


@frappe.whitelist()
def sync_master(doctype: str, name: str):
    if doctype not in {"Customer", "Item", "UOM", "Warehouse"}:
        frappe.throw(_("Unsupported Tally master type."))
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    return enqueue_master(doc.doctype, doc.name, force=True)


@frappe.whitelist()
def pull_masters_now():
    _require_manager()
    if not get_settings().direct_connect_enabled:
        frappe.throw(_("Master pull is available only in Direct-connect mode."))
    frappe.enqueue(
        "erpnext_tally_integration.services.reconciliation.pull_tally_masters",
        queue="long",
        enqueue_after_commit=True,
        job_id="tally-pull-masters-manual",
    )
    return True


@frappe.whitelist()
def manual_sync_now():
    _require_manager()
    from erpnext_tally_integration.services.queue import enqueue_manual_entries

    outbound_count = enqueue_manual_entries()
    if get_settings().direct_connect_enabled:
        frappe.enqueue(
            "erpnext_tally_integration.services.reconciliation.pull_tally_masters",
            queue="long",
            enqueue_after_commit=True,
            job_id=f"tally-pull-masters-manual-{frappe.generate_hash(length=10)}",
        )
    return {
        "outbound_count": outbound_count,
        "message": _("Manual sync queued {0} outbound record(s); the Tally master pull was queued separately.").format(
            outbound_count
        ),
    }
