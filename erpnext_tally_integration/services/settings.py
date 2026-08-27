from dataclasses import dataclass

import frappe
from frappe.utils import cint


@dataclass(frozen=True)
class IntegrationSettings:
    enabled: bool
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

    @property
    def endpoint(self) -> str:
        host = self.host.rstrip("/")
        if host.startswith(("http://", "https://")):
            if ":" in host.rsplit("/", 1)[-1]:
                return host
            return f"{host}:{self.port}"
        return f"http://{host}:{self.port}"


def get_settings() -> IntegrationSettings:
    doc = frappe.get_single("Tally Integration Settings")
    states = frozenset(
        value.strip()
        for value in (doc.approved_workflow_states or "Approved").splitlines()
        if value.strip()
    )
    return IntegrationSettings(
        enabled=bool(doc.enabled),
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
    )
