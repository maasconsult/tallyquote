import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


CUSTOM_FIELDS = {
    "Quotation": [
        {
            "fieldname": "tally_quote_outcome_section",
            "label": "Quote Outcome",
            "fieldtype": "Section Break",
            "insert_after": "status",
            "hidden": 1,
        },
        {
            "fieldname": "tally_is_approved",
            "label": "Approved",
            "fieldtype": "Check",
            "default": "0",
            "allow_on_submit": 1,
            "hidden": 1,
            "insert_after": "tally_quote_outcome_section",
        },
        {
            "fieldname": "tally_is_lost",
            "label": "Lost",
            "fieldtype": "Check",
            "default": "0",
            "allow_on_submit": 1,
            "hidden": 1,
            "insert_after": "tally_is_approved",
        },
        {
            "fieldname": "tally_integration_section",
            "label": "Tally Integration",
            "fieldtype": "Section Break",
            "insert_after": "terms",
            "collapsible": 1,
        },
        {
            "fieldname": "tally_sync_status",
            "label": "Tally Sync Status",
            "fieldtype": "Select",
            "options": "Not Queued\nQueued\nIn Progress\nSynced\nException",
            "default": "Not Queued",
            "read_only": 1,
            "allow_on_submit": 1,
            "insert_after": "tally_integration_section",
        },
        {
            "fieldname": "tally_sync_log",
            "label": "Latest Tally Sync Log",
            "fieldtype": "Link",
            "options": "Tally Sync Log",
            "read_only": 1,
            "allow_on_submit": 1,
            "insert_after": "tally_sync_status",
        },
        {
            "fieldname": "tally_column_break",
            "fieldtype": "Column Break",
            "insert_after": "tally_sync_log",
        },
        {
            "fieldname": "tally_voucher_id",
            "label": "Tally Voucher ID",
            "fieldtype": "Data",
            "read_only": 1,
            "allow_on_submit": 1,
            "insert_after": "tally_column_break",
        },
        {
            "fieldname": "tally_last_synced_at",
            "label": "Tally Last Synced At",
            "fieldtype": "Datetime",
            "read_only": 1,
            "allow_on_submit": 1,
            "insert_after": "tally_voucher_id",
        },
    ]
}


def _ensure_roles():
    for role_name in ("Tally Integration User", "Tally Integration Manager", "Tally Gateway"):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc({"doctype": "Role", "role_name": role_name}).insert(
                ignore_permissions=True
            )


def _apply_gateway_defaults():
    """Populate new singleton fields without changing explicit administrator choices."""
    defaults = {
        "direct_connect_enabled": 1,
        "gateway_mode_enabled": 0,
        "gateway_contract_version": "1.0",
        "heartbeat_interval_seconds": 60,
        "gateway_offline_threshold_seconds": 180,
        "gateway_polling_interval_seconds": 15,
        "job_lease_seconds": 120,
        "maximum_batch_size": 10,
        "retry_backoff_multiplier": 2,
        "job_retention_days": 365,
        "log_retention_days": 180,
        "preserve_quotation_name": 1,
        "supported_directions": "ERPNext to Tally",
        "supported_transaction_types": "Sales Order",
    }
    for fieldname, value in defaults.items():
        stored = frappe.db.sql(
            """
            SELECT value
            FROM `tabSingles`
            WHERE doctype = %s AND field = %s
            LIMIT 1
            """,
            ("Tally Integration Settings", fieldname),
        )
        if not stored:
            frappe.db.set_single_value("Tally Integration Settings", fieldname, value)


def _setup():
    _ensure_roles()
    _apply_gateway_defaults()
    create_custom_fields(CUSTOM_FIELDS, update=True)
    from erpnext_tally_integration.setup.vat import ensure_vat_setup

    ensure_vat_setup()
    workspace_name = "Quotation Workspace"
    if frappe.db.exists("Workspace", workspace_name):
        legacy_card = frappe.db.get_value(
            "Number Card", "Approved Quotes", ["module", "is_standard"], as_dict=True
        )
        if (
            legacy_card
            and legacy_card.module == "Tally Integration"
            and legacy_card.is_standard
        ):
            frappe.delete_doc(
                "Number Card", "Approved Quotes", force=True, ignore_permissions=True
            )

        legacy_icon = frappe.db.get_value(
            "Desktop Icon", "Quotation", ["link_type", "link_to"], as_dict=True
        )
        if (
            not frappe.db.exists("Workspace", "Quotation")
            and legacy_icon
            and legacy_icon.link_type == "Workspace Sidebar"
            and legacy_icon.link_to == "Quotation"
        ):
            frappe.delete_doc(
                "Desktop Icon", "Quotation", force=True, ignore_permissions=True
            )
            if frappe.db.exists("Workspace Sidebar", "Quotation"):
                frappe.delete_doc(
                    "Workspace Sidebar", "Quotation", force=True, ignore_permissions=True
                )

        shortcuts = {
            "Quotations": {"link_to": "Quotation", "doc_view": "List"},
            "New Quotation": {"link_to": "Quotation", "doc_view": "New"},
            "Items": {"link_to": "Item", "doc_view": "List"},
        }
        for label, values in shortcuts.items():
            shortcut = frappe.db.get_value(
                "Workspace Shortcut",
                {"parent": workspace_name, "label": label},
                "name",
            )
            if shortcut:
                frappe.db.set_value(
                    "Workspace Shortcut",
                    shortcut,
                    {"type": "DocType", "url": None, **values},
                    update_modified=False,
                )

        from frappe.desk.doctype.desktop_icon.desktop_icon import add_workspace_to_desktop

        add_workspace_to_desktop(workspace_name)
    frappe.clear_cache()


def after_install():
    _setup()


def after_migrate():
    _setup()
