from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from erpnext_tally_integration.gateway_api import v1


class TestGatewayHeartbeatAPI(TestCase):
    def test_bootstrap_includes_safe_master_creation_defaults(self):
        settings = SimpleNamespace(
            company="Example Tally Company", heartbeat_interval_seconds=60,
            gateway_offline_threshold_seconds=180, polling_interval_seconds=15,
            job_lease_seconds=120, maximum_batch_size=10, max_retries=5,
            retry_delay_minutes=5, retry_backoff_multiplier=2,
            auto_create_masters=True, preserve_quotation_name=True,
            voucher_type="Sales Order", debtor_group="Sundry Debtors",
            stock_group="Services", tax_group="Duties & Taxes", godown="Main Location",
        )
        context = SimpleNamespace(
            gateway_id="GW-1", company="Example Company", contract_version="1.0",
            directions={"ERPNext to Tally"}, transaction_types={"Sales Order"}, settings=settings,
        )
        with (
            patch("erpnext_tally_integration.gateway_api.v1.require_gateway", return_value=context),
            patch("erpnext_tally_integration.gateway_api.v1.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
            patch("erpnext_tally_integration.services.gateway.security.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
        ):
            response = v1.bootstrap(contract_version="1.0", gateway_id="GW-1", company="Example Company")
        self.assertTrue(response["success"])
        self.assertTrue(response["data"]["auto_create_missing_masters"])
        self.assertEqual(response["data"]["master_defaults"]["stock_group"], "Services")
        self.assertEqual(response["data"]["master_defaults"]["godown"], "Main Location")

    def test_heartbeat_records_bounded_health_and_guidance(self):
        settings = SimpleNamespace(
            company="Example Tally Company", heartbeat_interval_seconds=60, polling_interval_seconds=15
        )
        context = SimpleNamespace(gateway_name="GW-1", gateway_id="GW-1", settings=settings)
        database = Mock()
        fake_frappe = SimpleNamespace(db=database, local=SimpleNamespace(response=SimpleNamespace()))
        with (
            patch("erpnext_tally_integration.gateway_api.v1.require_gateway", return_value=context),
            patch("erpnext_tally_integration.gateway_api.v1.frappe", fake_frappe),
            patch("erpnext_tally_integration.gateway_api.v1.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
            patch("erpnext_tally_integration.gateway_api.v1.safe_client_ip", return_value="127.0.0.1"),
            patch("erpnext_tally_integration.services.gateway.security.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
        ):
            response = v1.heartbeat(
                contract_version="1.0", gateway_id="GW-1", company="Example Company",
                connector_version="1.0.0", tally_reachable=True, tally_version="TallyPrime 7.1",
                selected_tally_company="Example Tally Company", health_summary="Healthy",
            )
        self.assertTrue(response["success"])
        self.assertEqual(response["data"]["next_heartbeat_seconds"], 60)
        values = database.set_value.call_args.args[2]
        self.assertEqual(values["status"], "Online")
        self.assertEqual(values["last_ip"], "127.0.0.1")

    def test_heartbeat_rejects_invalid_boolean(self):
        context = SimpleNamespace(
            gateway_name="GW-1", gateway_id="GW-1",
            settings=SimpleNamespace(company="Example Tally Company", heartbeat_interval_seconds=60, polling_interval_seconds=15),
        )
        fake_frappe = SimpleNamespace(db=Mock(), local=SimpleNamespace(response=SimpleNamespace()))
        with (
            patch("erpnext_tally_integration.gateway_api.v1.require_gateway", return_value=context),
            patch("erpnext_tally_integration.gateway_api.v1.frappe", fake_frappe),
            patch("erpnext_tally_integration.services.gateway.security.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
        ):
            response = v1.heartbeat(
                contract_version="1.0", gateway_id="GW-1", company="Example Company",
                connector_version="1.0.0", tally_reachable="yes",
            )
        self.assertFalse(response["success"])
        self.assertEqual(response["error_code"], "INVALID_REQUEST")

    def test_heartbeat_accepts_timezone_aware_last_poll(self):
        settings = SimpleNamespace(
            company="Example Tally Company", heartbeat_interval_seconds=60, polling_interval_seconds=15
        )
        context = SimpleNamespace(gateway_name="GW-1", gateway_id="GW-1", settings=settings)
        database = Mock()
        fake_frappe = SimpleNamespace(db=database, local=SimpleNamespace(response=SimpleNamespace()))
        with (
            patch("erpnext_tally_integration.gateway_api.v1.require_gateway", return_value=context),
            patch("erpnext_tally_integration.gateway_api.v1.frappe", fake_frappe),
            patch("erpnext_tally_integration.gateway_api.v1.get_system_timezone", return_value="Asia/Riyadh"),
            patch("erpnext_tally_integration.gateway_api.v1.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
            patch("erpnext_tally_integration.gateway_api.v1.safe_client_ip", return_value="127.0.0.1"),
            patch("erpnext_tally_integration.services.gateway.security.now_datetime", return_value=datetime(2026, 8, 29, 12, 0)),
        ):
            response = v1.heartbeat(
                contract_version="1.0", gateway_id="GW-1", company="Example Company",
                connector_version="1.0.1", tally_reachable=True,
                selected_tally_company="Example Tally Company",
                last_successful_poll=datetime(2026, 8, 29, 9, 0, tzinfo=timezone.utc).isoformat(),
            )
        self.assertTrue(response["success"])
        stored = database.set_value.call_args.args[2]["last_successful_poll"]
        self.assertIsNone(stored.tzinfo)
        self.assertEqual(stored, datetime(2026, 8, 29, 12, 0))
