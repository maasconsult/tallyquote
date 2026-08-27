import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


CUSTOM_FIELDS = {
    "Quotation": [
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
    for role_name in ("Tally Integration User", "Tally Integration Manager"):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc({"doctype": "Role", "role_name": role_name}).insert(
                ignore_permissions=True
            )


def _setup():
    _ensure_roles()
    create_custom_fields(CUSTOM_FIELDS, update=True)
    frappe.clear_cache()


def after_install():
    _setup()


def after_migrate():
    _setup()

