from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from erpnext_tally_integration.services.gateway import lifecycle, maintenance
from erpnext_tally_integration.services.gateway.security import GatewayContext, lease_digest


def _settings(**overrides):
    values = {
        "maximum_batch_size": 5,
        "max_retries": 3,
        "job_lease_seconds": 120,
        "retry_delay_minutes": 5,
        "retry_backoff_multiplier": 2,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _context(**settings):
    return GatewayContext(
        gateway_name="GW-1",
        gateway_id="GW-1",
        user="gateway@example.com",
        company="Example Company",
        contract_version="1.0",
        directions=frozenset({"ERPNext to Tally"}),
        transaction_types=frozenset({"Sales Order"}),
        settings=_settings(**settings),
    )


def _leased_job(**overrides):
    values = {
        "name": "JOB-1",
        "status": "Leased",
        "gateway": "GW-1",
        "lease_owner": "gateway@example.com",
        "lease_token_hash": lease_digest("lease-token"),
        "lease_expires_at": datetime(2026, 8, 29, 12, 2),
        "lease_started_at": datetime(2026, 8, 29, 12, 0),
        "attempts": 1,
        "maximum_attempts": 3,
        "reference_doctype": "Quotation",
        "reference_name": "QTN-1",
        "idempotency_key": "a" * 64,
        "result_json": None,
        "started_at": datetime(2026, 8, 29, 12, 0),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class TestGatewayJobLifecycle(TestCase):
    def test_successful_claim_returns_opaque_token_and_payload(self):
        now = datetime(2026, 8, 29, 12, 0)
        job = _leased_job(
            status="Pending", gateway=None, lease_owner=None, lease_token_hash=None,
            lease_expires_at=None, lease_started_at=None, attempts=0, started_at=None,
            creation=now, source_modified=now,
        )
        source = SimpleNamespace(name="QTN-1", modified=now)
        database = Mock()
        database.sql.return_value = [SimpleNamespace(name="JOB-1")]
        database.exists.return_value = True

        def get_doc(doctype, name):
            return source if doctype == "Quotation" else job

        fake_frappe = SimpleNamespace(db=database, get_doc=get_doc)
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", fake_frappe),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=now),
            patch("erpnext_tally_integration.services.gateway.lifecycle.release_expired_leases"),
            patch(
                "erpnext_tally_integration.services.gateway.lifecycle.quotation_eligibility",
                return_value=SimpleNamespace(eligible=True),
            ),
            patch(
                "erpnext_tally_integration.services.gateway.lifecycle.build_sales_order_envelope",
                return_value={"job_id": "JOB-1", "contract_version": "1.0"},
            ),
        ):
            claimed = lifecycle.claim_jobs(_context(), 1)
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]["payload"]["job_id"], "JOB-1")
        self.assertNotEqual(claimed[0]["lease_token"], job.lease_token_hash)
        self.assertEqual(job.status, "Leased")
        self.assertEqual(job.attempts, 1)

    def test_lease_renewal_extends_expiry(self):
        job = _leased_job()
        now = datetime(2026, 8, 29, 12, 1)
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle._job", return_value=job),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=now),
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", SimpleNamespace(db=Mock())),
        ):
            result = lifecycle.renew_lease(_context(), "JOB-1", "lease-token")
        self.assertTrue(result["lease_expires_at_utc"].endswith("Z"))
        self.assertEqual(job.lease_expires_at, now + timedelta(seconds=120))

    def test_successful_and_duplicate_completion(self):
        job = _leased_job()
        now = datetime(2026, 8, 29, 12, 1)
        result = {"tally_voucher_id": "42", "tally_voucher_number": "QTN-1"}
        fake_frappe = SimpleNamespace(db=Mock())
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle._job", return_value=job),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=now),
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", fake_frappe),
            patch("erpnext_tally_integration.services.gateway.lifecycle.create_sync_log", return_value="LOG-1"),
            patch("erpnext_tally_integration.services.gateway.lifecycle._mark_source"),
        ):
            completed = lifecycle.complete_job(_context(), "JOB-1", "lease-token", result)
            duplicate = lifecycle.complete_job(_context(), "JOB-1", "lease-token", result)
        self.assertFalse(completed["duplicate"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(job.status, "Completed")

    def test_invalid_completion_payload_is_rejected(self):
        job = _leased_job()
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle._job", return_value=job),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=datetime(2026, 8, 29, 12, 1)),
            self.assertRaisesRegex(Exception, "voucher"),
        ):
            lifecycle.complete_job(_context(), "JOB-1", "lease-token", {"message": "no identity"})

    def test_retryable_failure_schedules_retry(self):
        job = _leased_job()
        now = datetime(2026, 8, 29, 12, 1)
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle._job", return_value=job),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=now),
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", SimpleNamespace(db=Mock())),
            patch("erpnext_tally_integration.services.gateway.lifecycle._mark_source"),
        ):
            result = lifecycle.retryable_failure(
                _context(), "JOB-1", "lease-token", "TALLY_TIMEOUT", "Timed out"
            )
        self.assertEqual(result["status"], "Retry Pending")
        self.assertEqual(result["retry_after_seconds"], 300)
        self.assertEqual(job.status, "Retry Pending")

    def test_maximum_retry_exhaustion_creates_exception(self):
        job = _leased_job(attempts=3, maximum_attempts=3)
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle._job", return_value=job),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=datetime(2026, 8, 29, 12, 1)),
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", SimpleNamespace(db=Mock())),
            patch("erpnext_tally_integration.services.gateway.lifecycle._exception_for_job", return_value="EXC-1"),
            patch("erpnext_tally_integration.services.gateway.lifecycle._mark_source"),
        ):
            result = lifecycle.retryable_failure(
                _context(), "JOB-1", "lease-token", "TALLY_OFFLINE", "Unavailable"
            )
        self.assertEqual(result, {"job_id": "JOB-1", "status": "Exception", "exception": "EXC-1"})
        self.assertEqual(job.status, "Exception")

    def test_permanent_master_mismatch_creates_exception_without_retry(self):
        job = _leased_job()
        mismatch = {
            "master_type": "Stock Item",
            "erpnext_field": "items.item_code",
            "erpnext_value": "Item Exact",
            "expected_tally_name": "Item Exact",
            "tally_name": "Item Other",
            "tally_result": "Not found",
            "source_document": "QTN-1",
            "source_row": "ROW-1",
            "required_user_action": "Create or correct the stock item in Tally, then retry manually.",
        }
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle._job", return_value=job),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=datetime(2026, 8, 29, 12, 1)),
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", SimpleNamespace(db=Mock())),
            patch("erpnext_tally_integration.services.gateway.lifecycle._exception_for_job", return_value="EXC-1") as creator,
            patch("erpnext_tally_integration.services.gateway.lifecycle._mark_source"),
        ):
            result = lifecycle.permanent_failure(
                _context(), "JOB-1", "lease-token", "Master Data", "MASTER_NOT_FOUND",
                "Exact stock item does not exist.", mismatch,
            )
        self.assertEqual(result["status"], "Exception")
        self.assertIsNone(job.next_retry_at)
        self.assertEqual(creator.call_args.kwargs["exception_type"], "Master Mismatch")

    def test_expired_lease_is_recovered(self):
        job = _leased_job(lease_expires_at=datetime(2026, 8, 29, 11, 59))
        database = Mock()
        database.sql.return_value = [SimpleNamespace(name="JOB-1")]
        fake_frappe = SimpleNamespace(db=database, get_doc=lambda doctype, name: job)
        with (
            patch("erpnext_tally_integration.services.gateway.lifecycle.frappe", fake_frappe),
            patch("erpnext_tally_integration.services.gateway.lifecycle.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
            patch("erpnext_tally_integration.services.gateway.lifecycle._mark_source"),
        ):
            result = lifecycle.release_expired_leases(company="Example Company")
        self.assertEqual(result["released"], 1)
        self.assertEqual(job.status, "Retry Pending")
        self.assertIsNone(job.lease_token_hash)


class TestGatewayMaintenance(TestCase):
    def test_offline_state_calculation(self):
        database = Mock()
        fake_frappe = SimpleNamespace(
            get_all=Mock(side_effect=[["GW-1"], []]),
            db=database,
        )
        with (
            patch("erpnext_tally_integration.services.gateway.maintenance.frappe", fake_frappe),
            patch("erpnext_tally_integration.services.gateway.maintenance.get_settings", return_value=SimpleNamespace(gateway_offline_threshold_seconds=180)),
            patch("erpnext_tally_integration.services.gateway.maintenance.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
        ):
            count = maintenance.mark_stale_gateways_offline()
        self.assertEqual(count, 1)
        self.assertEqual(database.set_value.call_args.args[2]["status"], "Offline")
