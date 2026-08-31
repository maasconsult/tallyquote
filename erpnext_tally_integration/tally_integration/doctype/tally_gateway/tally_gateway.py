import re

import frappe
from frappe import _
from frappe.model.document import Document


GATEWAY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")


class TallyGateway(Document):
    def validate(self):
        self.gateway_id = (self.gateway_id or "").strip()
        self.display_name = (self.display_name or "").strip()
        self.contract_version = (self.contract_version or "1.0").strip()
        if not GATEWAY_ID_PATTERN.fullmatch(self.gateway_id):
            frappe.throw(
                _("Gateway Identifier must be 3-64 letters, numbers, dots, hyphens, or underscores.")
            )
        if not frappe.db.get_value("User", self.integration_user, "enabled"):
            frappe.throw(_("The assigned integration user must be enabled."))
        if not frappe.db.exists(
            "Has Role", {"parent": self.integration_user, "role": "Tally Gateway"}
        ):
            frappe.throw(_("Assign the Tally Gateway role to the integration user first."))
        if not self.enabled:
            self.status = "Disabled"
        elif self.status in {None, "", "Disabled"}:
            self.status = "Offline"
