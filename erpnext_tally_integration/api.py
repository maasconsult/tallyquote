import frappe
from frappe import _

from erpnext_tally_integration.services.client import TallyClient
from erpnext_tally_integration.services.queue import enqueue_quotation
from erpnext_tally_integration.services.settings import get_settings
from erpnext_tally_integration.services.xml_builder import connection_test_xml


def _require_manager():
    if "Tally Integration Manager" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
        frappe.throw(_("Tally Integration Manager role is required."), frappe.PermissionError)


@frappe.whitelist()
def test_connection():
    _require_manager()
    settings = get_settings()
    request = connection_test_xml(settings.company)
    response, duration = TallyClient(settings).post(request)
    if "<STATUS>0</STATUS>" in response.upper():
        frappe.throw(_("TallyPrime responded, but the configured company or request was rejected."))
    return _("Connected to TallyPrime successfully in {0} ms.").format(duration)


@frappe.whitelist()
def sync_quotation(quotation: str):
    doc = frappe.get_doc("Quotation", quotation)
    doc.check_permission("read")
    return enqueue_quotation(doc.name)


@frappe.whitelist()
def pull_masters_now():
    _require_manager()
    frappe.enqueue(
        "erpnext_tally_integration.services.reconciliation.pull_tally_masters",
        queue="long",
        enqueue_after_commit=True,
        job_id="tally-pull-masters-manual",
    )
    return True
