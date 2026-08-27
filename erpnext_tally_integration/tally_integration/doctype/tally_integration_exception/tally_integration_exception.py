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
                frappe.db.set_value(
                    "Tally Sync Queue",
                    self.queue_entry,
                    {"status": "Retry", "next_retry_at": now_datetime(), "last_error": None},
                    update_modified=False,
                )

    @frappe.whitelist()
    def retry(self):
        if not self.queue_entry:
            frappe.throw(_("This exception is not linked to a queue entry."))
        self.status = "Resolved"
        self.resolution_action = self.resolution_action or "Corrected and Retry"
        self.save()
        from erpnext_tally_integration.services.queue import enqueue_existing

        enqueue_existing(self.queue_entry)
        return self.queue_entry

