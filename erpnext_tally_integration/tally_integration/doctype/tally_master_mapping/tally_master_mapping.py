import frappe
from frappe import _
from frappe.model.document import Document


class TallyMasterMapping(Document):
    def validate(self):
        self.erpnext_name = (self.erpnext_name or "").strip()
        self.tally_name = (self.tally_name or "").strip()
        if self.erpnext_name and self.tally_name and self.erpnext_name != self.tally_name:
            self.status = "Name Mismatch"

        filters = {
            "tally_company": self.tally_company,
            "master_type": self.master_type,
            "erpnext_doctype": self.erpnext_doctype,
            "erpnext_name": self.erpnext_name,
            "name": ("!=", self.name or ""),
        }
        if frappe.db.exists("Tally Master Mapping", filters):
            frappe.throw(_("A mapping already exists for this ERPNext master and Tally company."))

