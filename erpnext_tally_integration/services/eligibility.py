from __future__ import annotations

from dataclasses import dataclass

import frappe
from frappe import _

from erpnext_tally_integration.services.settings import (
    IntegrationSettings,
    get_settings,
    workflow_is_approved,
)


@dataclass(frozen=True)
class EligibilityResult:
    eligible: bool
    code: str
    message: str


def quotation_eligibility(doc, settings: IntegrationSettings | None = None) -> EligibilityResult:
    settings = settings or get_settings()
    if not settings.enabled or settings.active_mode == "Disabled":
        return EligibilityResult(False, "INTEGRATION_DISABLED", _("Tally integration is disabled."))
    if doc.docstatus == 2:
        return EligibilityResult(False, "QUOTATION_CANCELLED", _("The quotation is cancelled."))
    if doc.docstatus != 1:
        return EligibilityResult(False, "QUOTATION_NOT_SUBMITTED", _("The quotation is not submitted."))
    if getattr(doc, "status", None) == "Lost":
        return EligibilityResult(False, "QUOTATION_LOST", _("The quotation is marked Lost."))
    if not workflow_is_approved(doc, settings):
        return EligibilityResult(False, "QUOTATION_NOT_APPROVED", _("The quotation is not approved."))
    if getattr(doc, "company", None) != settings.erpnext_company:
        return EligibilityResult(
            False,
            "COMPANY_SCOPE_MISMATCH",
            _("The quotation company is outside the configured integration scope."),
        )
    if getattr(doc, "quotation_to", None) != "Customer" or not getattr(
        doc, "party_name", None
    ):
        return EligibilityResult(
            False, "UNSUPPORTED_PARTY_TYPE", _("Only customer quotations are supported.")
        )
    if not getattr(doc, "items", None):
        return EligibilityResult(False, "QUOTATION_HAS_NO_ITEMS", _("The quotation has no items."))
    return EligibilityResult(True, "ELIGIBLE", _("Quotation is eligible for synchronization."))


def require_eligible_quotation(doc, settings: IntegrationSettings | None = None):
    result = quotation_eligibility(doc, settings)
    if not result.eligible:
        raise frappe.ValidationError(f"{result.code}: {result.message}")
    return result
