import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class TallyIntegrationSettings(Document):
    def validate(self):
        self.tally_host = (self.tally_host or "").strip()
        self.company_name = (self.company_name or "").strip()
        self.sales_order_voucher_type = (self.sales_order_voucher_type or "").strip()

        if self.enabled and (not self.erpnext_company or not self.company_name):
            frappe.throw(_("ERPNext Company and Tally Company Name are required when integration is enabled."))
        if not 1 <= cint(self.tally_port) <= 65535:
            frappe.throw(_("Tally Port must be between 1 and 65535."))
        if cint(self.timeout_seconds) < 1:
            frappe.throw(_("Timeout must be at least one second."))
        if cint(self.max_retries) < 0:
            frappe.throw(_("Maximum retries cannot be negative."))
