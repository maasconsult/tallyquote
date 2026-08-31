from types import SimpleNamespace
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from erpnext_tally_integration.services.gateway import security


def _settings():
    return SimpleNamespace(
        enabled=True,
        gateway_mode_enabled=True,
        erpnext_company="Example Company",
        contract_version="1.0",
        supported_directions=frozenset({"ERPNext to Tally"}),
        supported_transaction_types=frozenset({"Sales Order"}),
    )


class _DB:
    def __init__(self, gateway_name="GW-1"):
        self.gateway_name = gateway_name

    def get_value(self, doctype, key, fieldname):
        if doctype == "User":
            return 1
        if doctype == "Tally Gateway":
            return self.gateway_name
        return None


def _gateway(enabled=1, status="Offline"):
    return SimpleNamespace(
        name="GW-1", gateway_id="GW-1", integration_user="gateway@example.com",
        enabled=enabled, status=status, erpnext_company="Example Company", contract_version="1.0",
        supported_directions="ERPNext to Tally", supported_transaction_types="Sales Order",
    )


def _frappe(*, user="gateway@example.com", roles=("Tally Gateway",), gateway=None):
    gateway = gateway or _gateway()
    return SimpleNamespace(
        local=SimpleNamespace(request=None),
        session=SimpleNamespace(user=user),
        db=_DB(),
        get_roles=lambda selected_user: list(roles),
        get_doc=lambda doctype, name: gateway,
        log_error=lambda **kwargs: None,
    )


class TestGatewayAuthorization(TestCase):
    def _require(self, fake, **kwargs):
        with (
            patch("erpnext_tally_integration.services.gateway.security.frappe", fake),
            patch("erpnext_tally_integration.services.gateway.security.get_settings", return_value=_settings()),
        ):
            return security.require_gateway(
                "GW-1", "1.0", company="Example Company", **kwargs
            )

    def test_guest_authentication_failure(self):
        with self.assertRaisesRegex(security.GatewayAPIError, "Authentication"):
            self._require(_frappe(user="Guest"))

    def test_missing_gateway_role(self):
        with self.assertRaisesRegex(security.GatewayAPIError, "role"):
            self._require(_frappe(roles=()))

    def test_disabled_gateway(self):
        with self.assertRaisesRegex(security.GatewayAPIError, "disabled"):
            self._require(_frappe(gateway=_gateway(enabled=0, status="Disabled")))

    def test_incorrect_company(self):
        fake = _frappe()
        with (
            patch("erpnext_tally_integration.services.gateway.security.frappe", fake),
            patch("erpnext_tally_integration.services.gateway.security.get_settings", return_value=_settings()),
            self.assertRaisesRegex(security.GatewayAPIError, "scope"),
        ):
            security.require_gateway("GW-1", "1.0", company="Other Company")

    def test_unsupported_contract_version(self):
        fake = _frappe()
        with (
            patch("erpnext_tally_integration.services.gateway.security.frappe", fake),
            patch("erpnext_tally_integration.services.gateway.security.get_settings", return_value=_settings()),
            self.assertRaisesRegex(security.GatewayAPIError, "not supported"),
        ):
            security.require_gateway("GW-1", "2.0", company="Example Company")

    def test_unsupported_transaction_type_and_direction(self):
        with self.assertRaisesRegex(security.GatewayAPIError, "Direction"):
            self._require(_frappe(), direction="Tally to ERPNext")
        with self.assertRaisesRegex(security.GatewayAPIError, "Transaction"):
            self._require(_frappe(), transaction_type="Purchase Order")

    def test_enabled_assigned_gateway_is_authorized(self):
        context = self._require(
            _frappe(), direction="ERPNext to Tally", transaction_type="Sales Order"
        )
        self.assertEqual(context.gateway_id, "GW-1")
        self.assertEqual(context.company, "Example Company")

    def test_oversized_json_request_is_rejected(self):
        request = SimpleNamespace(
            method="POST", content_length=security.MAX_REQUEST_BYTES + 1, content_type="application/json"
        )
        fake = SimpleNamespace(local=SimpleNamespace(request=request))
        with (
            patch("erpnext_tally_integration.services.gateway.security.frappe", fake),
            self.assertRaisesRegex(security.GatewayAPIError, "too large"),
        ):
            security.validate_request_transport()

    def test_non_json_request_is_rejected(self):
        request = SimpleNamespace(method="POST", content_length=10, content_type="text/plain")
        fake = SimpleNamespace(local=SimpleNamespace(request=request))
        with (
            patch("erpnext_tally_integration.services.gateway.security.frappe", fake),
            self.assertRaisesRegex(security.GatewayAPIError, "application/json"),
        ):
            security.validate_request_transport()
