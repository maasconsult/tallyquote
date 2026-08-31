import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class TallyIntegrationException(Document):
    def validate(self):
        if self.status == "Resolved" and not self.resolved_at:
            self.resolved_at = now_datetime()
            self.resolved_by = frappe.session.user
        elif self.status != "Resolved":
            self.resolved_at = None
            self.resolved_by = None

    def on_update(self):
        if self.status == "Resolved" and self.queue_entry:
            queue_status = frappe.db.get_value("Tally Sync Queue", self.queue_entry, "status")
            if queue_status == "Exception":
                from erpnext_tally_integration.services.settings import get_settings

                settings = get_settings()
                frappe.db.set_value(
                    "Tally Sync Queue",
                    self.queue_entry,
                    {
                        "status": "Retry Pending" if settings.gateway_mode_enabled else "Retry",
                        "attempts": 0,
                        "next_retry_at": now_datetime(),
                        "last_error": None,
                        "error_category": None,
                        "error_code": None,
                        "lease_token_hash": None,
                        "lease_owner": None,
                        "lease_started_at": None,
                        "lease_expires_at": None,
                    },
                    update_modified=False,
                )

    def on_trash(self):
        """Deleting an exception explicitly stops its unfinished queue work."""
        if self.mapping and frappe.db.exists("Tally Master Mapping", self.mapping):
            frappe.db.set_value(
                "Tally Master Mapping", self.mapping, "status", "Disabled", update_modified=False
            )

        if self.queue_entry and frappe.db.exists("Tally Sync Queue", self.queue_entry):
            queue_status = frappe.db.get_value("Tally Sync Queue", self.queue_entry, "status")
            if queue_status != "Completed":
                frappe.db.set_value(
                    "Tally Sync Queue",
                    self.queue_entry,
                    {
                        "status": "Cancelled",
                        "next_retry_at": None,
                        "last_error": _("Cancelled because the linked integration exception was deleted."),
                    },
                    update_modified=False,
                )
                if self.reference_doctype == "Quotation" and self.reference_name:
                    frappe.db.set_value(
                        "Quotation",
                        self.reference_name,
                        "tally_sync_status",
                        "Not Queued",
                        update_modified=False,
                    )

    @frappe.whitelist()
    def retry(self):
        if not self.queue_entry:
            frappe.throw(_("This exception is not linked to a queue entry."))
        self.status = "Resolved"
        self.resolution_action = self.resolution_action or "Corrected and Retry"
        self.save()
        from erpnext_tally_integration.services.settings import get_settings

        if get_settings().direct_connect_enabled:
            from erpnext_tally_integration.services.queue import enqueue_existing

            enqueue_existing(self.queue_entry)
        return self.queue_entry
