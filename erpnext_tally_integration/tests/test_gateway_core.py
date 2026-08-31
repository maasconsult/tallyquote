from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from erpnext_tally_integration.services.eligibility import quotation_eligibility
from erpnext_tally_integration.services.gateway import lifecycle
from erpnext_tally_integration.services.gateway.payload import build_sales_order_envelope
from erpnext_tally_integration.services.gateway.security import (
    GatewayAPIError,
    GatewayContext,
    lease_digest,
    lease_matches,
    response_envelope,
    sanitized,
)
from erpnext_tally_integration.services.gateway.serialization import (
    date_string,
    decimal_string,
    utc_string,
)
from erpnext_tally_integration.services.queue import business_idempotency_key


class _Meta:
    def __init__(self, fields=()):
        self.fields = set(fields)

    def has_field(self, fieldname):
        return fieldname in self.fields


def _settings(**overrides):
    values = {
        "enabled": True,
        "active_mode": "Gateway",
        "gateway_mode_enabled": True,
        "direct_connect_enabled": False,
        "erpnext_company": "Example Company",
        "company": "Example Tally Company",
        "approved_states": frozenset({"Approved"}),
        "item_name_source": "Item Name",
        "contract_version": "1.0",
        "max_retries": 3,
        "maximum_batch_size": 10,
        "job_lease_seconds": 120,
        "retry_delay_minutes": 5,
        "retry_backoff_multiplier": 2,
        "preserve_quotation_name": True,
        "voucher_type": "Sales Order",
        "godown": "Main Location",
        "sales_ledger": "Sales",
        "custom_payload_fields": (),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _quotation(**overrides):
    item = SimpleNamespace(
        name="ROW-1",
        idx=1,
        item_code="ITEM-001",
        description="<p>Consulting</p>",
        qty=2,
        stock_qty=2,
        uom="Nos",
        conversion_factor=1,
        rate=100,
        net_rate=90,
        amount=200,
        net_amount=180,
        base_rate=100,
        base_net_rate=90,
        base_amount=200,
        base_net_amount=180,
        discount_percentage=10,
        discount_amount=20,
        margin_type=None,
        margin_rate_or_amount=0,
        warehouse="Stores - EC",
        schedule_date=date(2026, 9, 2),
    )
    tax = SimpleNamespace(
        name="TAX-1",
        idx=1,
        charge_type="On Net Total",
        account_head="VAT 15% - EC",
        description="VAT",
        rate=15,
        tax_amount=27,
        tax_amount_after_discount_amount=27,
        base_tax_amount=27,
        total=207,
        included_in_print_rate=0,
        add_deduct_tax="Add",
        category="Total",
    )
    values = {
        "name": "QTN-0001",
        "docstatus": 1,
        "status": "Open",
        "tally_is_approved": 1,
        "workflow_state": None,
        "meta": _Meta(),
        "company": "Example Company",
        "quotation_to": "Customer",
        "party_name": "CUST-001",
        "items": [item],
        "taxes": [tax],
        "modified": datetime(2026, 8, 29, 12, 0),
        "transaction_date": date(2026, 8, 29),
        "valid_till": date(2026, 9, 5),
        "currency": "SAR",
        "conversion_rate": 1,
        "selling_price_list": "Standard Selling",
        "price_list_currency": "SAR",
        "plc_conversion_rate": 1,
        "customer_address": None,
        "shipping_address_name": None,
        "contact_person": None,
        "contact_email": None,
        "contact_mobile": None,
        "tax_id": "300000000000003",
        "payment_schedule": [],
        "payment_terms_template": None,
        "taxes_and_charges": "VAT 15% - EC",
        "total_qty": 2,
        "net_total": 180,
        "total_taxes_and_charges": 27,
        "discount_amount": 20,
        "additional_discount_percentage": 10,
        "apply_discount_on": "Net Total",
        "grand_total": 207,
        "rounding_adjustment": 0,
        "rounded_total": 207,
        "base_grand_total": 207,
        "po_no": "PO-9",
        "order_type": "Sales",
        "campaign": None,
        "source": None,
        "shipping_rule": None,
        "terms": "<p>Net 30</p>",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class TestGatewaySerialization(TestCase):
    def test_decimal_quantity_currency_and_date_serialization(self):
        self.assertEqual(decimal_string("1.2"), "1.200000")
        self.assertEqual(decimal_string("12.3456789"), "12.345679")
        self.assertEqual(date_string(date(2026, 8, 29)), "2026-08-29")
        self.assertEqual(
            utc_string(datetime(2026, 8, 29, 12, 0, tzinfo=timezone(timedelta(hours=3)))),
            "2026-08-29T09:00:00Z",
        )

    def test_secret_redaction_is_recursive(self):
        value = sanitized(
            {
                "api_secret": "should-not-appear",
                "nested": {"Authorization": "token abc:def", "message": "Bearer abc.xyz"},
            }
        )
        rendered = str(value)
        self.assertNotIn("should-not-appear", rendered)
        self.assertNotIn("abc:def", rendered)
        self.assertNotIn("abc.xyz", rendered)
        self.assertIn("[REDACTED]", rendered)

    def test_response_envelope_shape(self):
        with patch(
            "erpnext_tally_integration.services.gateway.security.now_datetime",
            return_value=datetime(2026, 8, 29, 12, 0),
        ):
            response = response_envelope("1.0", success=True, data={"ok": True})
        self.assertEqual(
            set(response),
            {
                "contract_version", "success", "server_time_utc", "data",
                "error_code", "message", "retryable", "retry_after_seconds",
            },
        )
        self.assertTrue(response["server_time_utc"].endswith("Z"))

    def test_response_envelope_preserves_typed_protocol_data(self):
        data = {
            "jobs": [{
                "lease_token": "one-time-token",
                "payload": {
                    "idempotency_key": "business-key",
                    "items": [{"line_number": 1, "included_in_print_rate": False}],
                },
            }]
        }
        with patch(
            "erpnext_tally_integration.services.gateway.security.now_datetime",
            return_value=datetime(2026, 8, 29, 12, 0),
        ):
            response = response_envelope("1.0", success=True, data=data)
        job = response["data"]["jobs"][0]
        self.assertEqual(job["lease_token"], "one-time-token")
        self.assertEqual(job["payload"]["idempotency_key"], "business-key")
        self.assertEqual(job["payload"]["items"][0]["line_number"], 1)
        self.assertIs(job["payload"]["items"][0]["included_in_print_rate"], False)

    def test_lease_tokens_are_hashed_and_compared(self):
        digest = lease_digest("opaque-token")
        self.assertEqual(len(digest), 64)
        self.assertTrue(lease_matches("opaque-token", digest))
        self.assertFalse(lease_matches("wrong", digest))


class TestQuotationEligibility(TestCase):
    def setUp(self):
        self.translation = patch(
            "erpnext_tally_integration.services.eligibility._", side_effect=lambda value: value
        )
        self.translation.start()

    def tearDown(self):
        self.translation.stop()

    def test_submitted_approved_customer_quote_is_eligible(self):
        self.assertTrue(quotation_eligibility(_quotation(), _settings()).eligible)

    def test_draft_is_rejected(self):
        result = quotation_eligibility(_quotation(docstatus=0), _settings())
        self.assertEqual(result.code, "QUOTATION_NOT_SUBMITTED")

    def test_unapproved_is_rejected(self):
        result = quotation_eligibility(_quotation(tally_is_approved=0), _settings())
        self.assertEqual(result.code, "QUOTATION_NOT_APPROVED")

    def test_cancelled_and_lost_are_rejected(self):
        self.assertEqual(
            quotation_eligibility(_quotation(docstatus=2), _settings()).code,
            "QUOTATION_CANCELLED",
        )
        self.assertEqual(
            quotation_eligibility(_quotation(status="Lost"), _settings()).code,
            "QUOTATION_LOST",
        )

    def test_incorrect_company_is_rejected(self):
        result = quotation_eligibility(_quotation(company="Other"), _settings())
        self.assertEqual(result.code, "COMPANY_SCOPE_MISMATCH")

    def test_direct_and_gateway_mode_separation(self):
        self.assertEqual(_settings().active_mode, "Gateway")
        self.assertFalse(_settings().direct_connect_enabled)


class TestGatewayPayload(TestCase):
    def _fake_frappe(self):
        customer = SimpleNamespace(
            name="CUST-001", customer_name="Customer Exact", tax_id="300", customer_group="Commercial", territory="Saudi Arabia"
        )
        item = SimpleNamespace(name="ITEM-001", item_name="Item Exact", stock_uom="Nos")
        database = Mock()
        database.exists.return_value = False

        def get_value(doctype, name_or_filters, fieldname):
            if doctype == "Warehouse":
                return "Stores"
            if doctype == "Account":
                return "VAT 15%"
            return None

        database.get_value.side_effect = get_value

        def get_doc(doctype, name):
            if doctype == "Customer":
                return customer
            if doctype == "Item":
                return item
            raise AssertionError((doctype, name))

        return SimpleNamespace(db=database, get_doc=get_doc)

    def test_allowlisted_payload_and_name_preservation(self):
        with (
            patch("erpnext_tally_integration.services.gateway.payload.frappe", self._fake_frappe()),
            patch("erpnext_tally_integration.services.eligibility._", side_effect=lambda value: value),
        ):
            payload = build_sales_order_envelope(
                _quotation(),
                job_id="JOB-1",
                idempotency_key="a" * 64,
                created_at=datetime(2026, 8, 29, 12, 0),
                settings=_settings(),
            )
        self.assertEqual(payload["naming"]["voucher_number"], "QTN-0001")
        self.assertEqual(payload["customer"]["tally_ledger_name"], "Customer Exact")
        self.assertEqual(payload["items"][0]["quantity"], "2.000000")
        self.assertEqual(payload["taxes"][0]["tally_ledger_name"], "VAT 15%")
        self.assertEqual(payload["totals"]["grand_total"], "207.000000")
        sales_ledgers = [
            master for master in payload["required_masters"]
            if master["master_type"] == "Sales Ledger"
        ]
        self.assertEqual(len(sales_ledgers), 1)
        self.assertEqual(sales_ledgers[0]["expected_tally_name"], "Sales")
        self.assertNotIn("__dict__", payload)

    def test_name_preservation_can_be_disabled(self):
        with (
            patch("erpnext_tally_integration.services.gateway.payload.frappe", self._fake_frappe()),
            patch("erpnext_tally_integration.services.eligibility._", side_effect=lambda value: value),
        ):
            payload = build_sales_order_envelope(
                _quotation(),
                job_id="JOB-1",
                idempotency_key="a" * 64,
                created_at=datetime(2026, 8, 29, 12, 0),
                settings=_settings(preserve_quotation_name=False),
            )
        self.assertIsNone(payload["naming"]["voucher_number"])
        self.assertEqual(payload["naming"]["reference"], "QTN-0001")


class TestIdempotencyAndLifecycle(TestCase):
    def test_business_idempotency_is_deterministic_and_event_scoped(self):
        fake_frappe = SimpleNamespace(local=SimpleNamespace(site="erpnext.localhost"))
        with patch("erpnext_tally_integration.services.queue.frappe", fake_frappe):
            first = business_idempotency_key(
                company="Example Company", job_type="Create Sales Order", direction="ERPNext to Tally",
                doctype="Quotation", name="QTN-0001", business_event="approved", contract_version="1.0",
            )
            duplicate = business_idempotency_key(
                company="Example Company", job_type="Create Sales Order", direction="ERPNext to Tally",
                doctype="Quotation", name="QTN-0001", business_event="approved", contract_version="1.0",
            )
            changed = business_idempotency_key(
                company="Example Company", job_type="Create Sales Order", direction="ERPNext to Tally",
                doctype="Quotation", name="QTN-0001", business_event="cancelled", contract_version="1.0",
            )
        self.assertEqual(first, duplicate)
        self.assertNotEqual(first, changed)

    def _context(self):
        return GatewayContext(
            gateway_name="GW-1", gateway_id="GW-1", user="gateway@example.com",
            company="Example Company", contract_version="1.0",
            directions=frozenset({"ERPNext to Tally"}), transaction_types=frozenset({"Sales Order"}),
            settings=_settings(),
        )

    def test_incorrect_lease_token_is_rejected(self):
        job = SimpleNamespace(
            status="Leased", gateway="GW-1", lease_owner="gateway@example.com",
            lease_token_hash=lease_digest("right"), lease_expires_at=datetime.now() + timedelta(minutes=1),
        )
        with self.assertRaisesRegex(GatewayAPIError, "invalid"):
            lifecycle._assert_lease(job, self._context(), "wrong")

    def test_expired_and_stale_lease_is_rejected(self):
        job = SimpleNamespace(
            status="Leased", gateway="GW-1", lease_owner="gateway@example.com",
            lease_token_hash=lease_digest("right"), lease_expires_at=datetime.now() - timedelta(seconds=1),
        )
        with (
            patch(
                "erpnext_tally_integration.services.gateway.lifecycle.now_datetime",
                return_value=datetime.now(),
            ),
            self.assertRaisesRegex(GatewayAPIError, "expired"),
        ):
            lifecycle._assert_lease(job, self._context(), "right")

    def test_invalid_transition_is_rejected(self):
        job = SimpleNamespace(name="JOB-1", status="Completed")
        with self.assertRaisesRegex(GatewayAPIError, "transition"):
            lifecycle._transition(job, "Pending")

    def test_batch_limit_is_enforced(self):
        with self.assertRaisesRegex(GatewayAPIError, "batch_size"):
            lifecycle.claim_jobs(self._context(), 11)

    def test_no_pending_jobs_and_claim_query_uses_row_locking(self):
        database = Mock()
        database.sql.return_value = []
        fake_frappe = SimpleNamespace(db=database)
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", fake_frappe),
            patch("erpnext_tally_integration.services.gateway.lifecycle.release_expired_leases"),
            patch(
                "erpnext_tally_integration.services.gateway.lifecycle.now_datetime",
                return_value=datetime(2026, 8, 29, 12, 0),
            ),
        ):
            self.assertEqual(lifecycle.claim_jobs(self._context(), 2), [])
        query = database.sql.call_args.args[0]
        self.assertIn("FOR UPDATE SKIP LOCKED", query)

    def test_retry_backoff_is_progressive(self):
        context = self._context()
        self.assertEqual(lifecycle._retry_delay(context, 1), 300)
        self.assertEqual(lifecycle._retry_delay(context, 3), 1200)
