import frappe
from frappe import _
from frappe.model.document import Document


ALLOWED_TRANSITIONS = {
    "Pending": {"Leased", "Processing", "Cancelled", "Exception"},
    "Leased": {"Leased", "Retry Pending", "Completed", "Exception", "Cancelled"},
    "Processing": {"Retry Pending", "Completed", "Exception", "Cancelled"},
    "Retry Pending": {"Leased", "Processing", "Exception", "Cancelled"},
    "Completed": set(),
    "Exception": {"Pending", "Retry Pending", "Cancelled"},
    "Cancelled": set(),
    # Existing records created by the direct connector remain compatible.
    "In Progress": {"Retry", "Retry Pending", "Completed", "Exception", "Cancelled"},
    "Retry": {"In Progress", "Processing", "Retry Pending", "Exception", "Cancelled"},
}


class TallySyncQueue(Document):
    def validate(self):
        if self.is_new():
            return
        previous = self.get_doc_before_save()
        if not previous or previous.status == self.status:
            return
        if self.status not in ALLOWED_TRANSITIONS.get(previous.status, set()):
            frappe.throw(
                _("Invalid Tally job transition from {0} to {1}.").format(
                    previous.status, self.status
                )
            )
