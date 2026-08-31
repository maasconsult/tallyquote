from types import SimpleNamespace
from unittest import TestCase

from erpnext_tally_integration.services.settings import workflow_is_approved


class _Meta:
    def __init__(self, has_workflow=False):
        self.has_workflow = has_workflow

    def has_field(self, fieldname):
        return fieldname == "workflow_state" and self.has_workflow


class TestQuotationApproval(TestCase):
    def _doc(self, approved=0, status="Open", workflow_state=None, has_workflow=False):
        return SimpleNamespace(
            tally_is_approved=approved,
            status=status,
            workflow_state=workflow_state,
            meta=_Meta(has_workflow),
        )

    def test_explicit_approval_is_required(self):
        settings = SimpleNamespace(approved_states=frozenset({"Approved"}))
        self.assertFalse(workflow_is_approved(self._doc(), settings))
        self.assertFalse(workflow_is_approved(self._doc(approved=1, status="Lost"), settings))

    def test_approved_quote_without_workflow_qualifies(self):
        settings = SimpleNamespace(approved_states=frozenset({"Approved"}))
        self.assertTrue(workflow_is_approved(self._doc(approved=1), settings))

    def test_configured_workflow_state_is_also_required(self):
        settings = SimpleNamespace(approved_states=frozenset({"Approved"}))
        self.assertFalse(
            workflow_is_approved(
                self._doc(approved=1, workflow_state="Pending", has_workflow=True),
                settings,
            )
        )
        self.assertTrue(
            workflow_is_approved(
                self._doc(approved=1, workflow_state="Approved", has_workflow=True),
                settings,
            )
        )
