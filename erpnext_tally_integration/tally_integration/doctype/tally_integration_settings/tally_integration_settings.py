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
        if self.enabled and self.direct_connect_enabled and self.gateway_mode_enabled:
            frappe.throw(
                _("Direct-connect mode and Gateway mode cannot be enabled together.")
            )
        if self.enabled and not (self.direct_connect_enabled or self.gateway_mode_enabled):
            frappe.throw(_("Enable either Direct-connect mode or Gateway mode."))
        if self.gateway_mode_enabled and not self.erpnext_company:
            frappe.throw(_("ERPNext Company is required for Gateway mode."))
        if not (self.gateway_contract_version or "").strip():
            frappe.throw(_("Gateway Contract Version is required."))
        if cint(self.heartbeat_interval_seconds) < 15:
            frappe.throw(_("Heartbeat interval must be at least 15 seconds."))
        if cint(self.gateway_offline_threshold_seconds) < cint(
            self.heartbeat_interval_seconds
        ) * 2:
            frappe.throw(_("Gateway offline threshold must be at least two heartbeat intervals."))
        if not 1 <= cint(self.maximum_batch_size) <= 100:
            frappe.throw(_("Maximum batch size must be between 1 and 100."))
        if cint(self.job_lease_seconds) < 30:
            frappe.throw(_("Job lease duration must be at least 30 seconds."))
        if cint(self.retry_backoff_multiplier) < 1:
            frappe.throw(_("Retry backoff multiplier must be at least 1."))
        if cint(self.job_retention_days) < 0 or cint(self.log_retention_days) < 0:
            frappe.throw(_("Retention periods cannot be negative."))
