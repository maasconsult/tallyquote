from dataclasses import dataclass

import frappe
from frappe.utils import cint


@dataclass(frozen=True)
class IntegrationSettings:
    enabled: bool
    direct_connect_enabled: bool
    gateway_mode_enabled: bool
    host: str
    port: int
    timeout: int
    erpnext_company: str
    company: str
    voucher_type: str
    approved_states: frozenset[str]
    auto_create_masters: bool
    master_sync_enabled: bool
    pull_from_tally: bool
    item_name_source: str
    debtor_group: str
    stock_group: str
    sales_ledger: str
    tax_group: str
    godown: str
    max_retries: int
    retry_delay_minutes: int
    exception_user: str | None
    contract_version: str
    heartbeat_interval_seconds: int
    gateway_offline_threshold_seconds: int
    polling_interval_seconds: int
    job_lease_seconds: int
    maximum_batch_size: int
    retry_backoff_multiplier: int
    job_retention_days: int
    log_retention_days: int
    preserve_quotation_name: bool
    supported_directions: frozenset[str]
    supported_transaction_types: frozenset[str]
    custom_payload_fields: tuple[str, ...]

    @property
    def endpoint(self) -> str:
        host = self.host.rstrip("/")
        if host.startswith(("http://", "https://")):
            if ":" in host.rsplit("/", 1)[-1]:
                return host
            return f"{host}:{self.port}"
        return f"http://{host}:{self.port}"

    @property
    def active_mode(self) -> str:
        if not self.enabled:
            return "Disabled"
        if self.gateway_mode_enabled:
            return "Gateway"
        if self.direct_connect_enabled:
            return "Direct Connect"
        return "Disabled"


def get_settings() -> IntegrationSettings:
    doc = frappe.get_single("Tally Integration Settings")
    states = frozenset(
        value.strip()
        for value in (doc.approved_workflow_states or "Approved").splitlines()
        if value.strip()
    )
    return IntegrationSettings(
        enabled=bool(doc.enabled),
        direct_connect_enabled=bool(
            1
            if getattr(doc, "direct_connect_enabled", None) is None
            else doc.direct_connect_enabled
        ),
        gateway_mode_enabled=bool(getattr(doc, "gateway_mode_enabled", 0)),
        host=(doc.tally_host or "127.0.0.1").strip(),
        port=cint(doc.tally_port or 9000),
        timeout=cint(doc.timeout_seconds or 30),
        erpnext_company=doc.erpnext_company or "",
        company=(doc.company_name or "").strip(),
        voucher_type=(doc.sales_order_voucher_type or "Sales Order").strip(),
        approved_states=states,
        auto_create_masters=bool(doc.auto_create_masters),
        master_sync_enabled=bool(doc.master_sync_enabled),
        pull_from_tally=bool(doc.pull_from_tally),
        item_name_source=doc.item_name_source or "Item Name",
        debtor_group=doc.default_debtor_group or "Sundry Debtors",
        stock_group=doc.default_stock_group or "Primary",
        sales_ledger=doc.default_sales_ledger or "Sales",
        tax_group=doc.default_tax_group or "Duties & Taxes",
        godown=doc.default_godown or "Main Location",
        max_retries=cint(doc.max_retries or 5),
        retry_delay_minutes=cint(doc.retry_delay_minutes or 5),
        exception_user=doc.exception_user or None,
        contract_version=(getattr(doc, "gateway_contract_version", None) or "1.0").strip(),
        heartbeat_interval_seconds=cint(
            getattr(doc, "heartbeat_interval_seconds", None) or 60
        ),
        gateway_offline_threshold_seconds=cint(
            getattr(doc, "gateway_offline_threshold_seconds", None) or 180
        ),
        polling_interval_seconds=cint(
            getattr(doc, "gateway_polling_interval_seconds", None) or 15
        ),
        job_lease_seconds=cint(getattr(doc, "job_lease_seconds", None) or 120),
        maximum_batch_size=cint(getattr(doc, "maximum_batch_size", None) or 10),
        retry_backoff_multiplier=cint(
            getattr(doc, "retry_backoff_multiplier", None) or 2
        ),
        job_retention_days=cint(getattr(doc, "job_retention_days", None) or 365),
        log_retention_days=cint(getattr(doc, "log_retention_days", None) or 180),
        preserve_quotation_name=bool(
            getattr(doc, "preserve_quotation_name", 1)
        ),
        supported_directions=frozenset(
            value.strip()
            for value in (
                getattr(doc, "supported_directions", None) or "ERPNext to Tally"
            ).splitlines()
            if value.strip()
        ),
        supported_transaction_types=frozenset(
            value.strip()
            for value in (
                getattr(doc, "supported_transaction_types", None)
                or "Sales Order"
            ).splitlines()
            if value.strip()
        ),
        custom_payload_fields=tuple(
            value.strip()
            for value in (getattr(doc, "custom_payload_fields", None) or "").splitlines()
            if value.strip()
        ),
    )


def workflow_is_approved(doc, settings: IntegrationSettings) -> bool:
    """Require the explicit quote approval and, when configured, workflow approval."""
    if not bool(getattr(doc, "tally_is_approved", 0)) or doc.status == "Lost":
        return False

    if not settings.approved_states or not doc.meta.has_field("workflow_state"):
        return True

    workflow_state = (getattr(doc, "workflow_state", None) or "").strip()
    return workflow_state in settings.approved_states
