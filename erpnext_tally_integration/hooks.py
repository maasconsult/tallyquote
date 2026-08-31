app_name = "erpnext_tally_integration"
app_title = "ERPNext Tally Integration"
app_publisher = "ERPNext Tally Integration Team"
app_description = "Synchronize approved ERPNext quotations to TallyPrime sales orders."
app_email = ""
app_license = "MIT"
required_apps = ["erpnext"]

after_install = "erpnext_tally_integration.setup.install.after_install"
after_migrate = "erpnext_tally_integration.setup.install.after_migrate"

app_include_js = ["/assets/erpnext_tally_integration/js/desk.js"]

standard_navbar_items = [
    {
        "item_label": "Show/Hide Other Shortcuts",
        "item_type": "Action",
        "action": "erpnext_tally_integration.toggle_quotation_focus()",
        "icon": "eye",
    }
]

doc_events = {
    "Quotation": {
        "before_validate": "erpnext_tally_integration.events.quotation.before_validate",
        "on_submit": "erpnext_tally_integration.events.quotation.on_submit",
        "on_update_after_submit": "erpnext_tally_integration.events.quotation.on_update_after_submit",
        "on_cancel": "erpnext_tally_integration.events.quotation.on_cancel",
        "on_trash": "erpnext_tally_integration.events.quotation.on_trash",
    },
    "Customer": {
        "after_insert": "erpnext_tally_integration.events.master.after_insert",
        "on_update": "erpnext_tally_integration.events.master.on_update",
        "on_trash": "erpnext_tally_integration.events.master.on_trash",
    },
    "Address": {
        "after_insert": "erpnext_tally_integration.events.address.sync_linked_customers",
        "on_update": "erpnext_tally_integration.events.address.sync_linked_customers",
    },
    "Item": {
        "after_insert": "erpnext_tally_integration.events.master.after_insert",
        "on_update": "erpnext_tally_integration.events.master.on_update",
        "on_trash": "erpnext_tally_integration.events.master.on_trash",
    },
    "UOM": {
        "after_insert": "erpnext_tally_integration.events.master.after_insert",
        "on_update": "erpnext_tally_integration.events.master.on_update",
        "on_trash": "erpnext_tally_integration.events.master.on_trash",
    },
    "Warehouse": {
        "after_insert": "erpnext_tally_integration.events.master.after_insert",
        "on_update": "erpnext_tally_integration.events.master.on_update",
        "on_trash": "erpnext_tally_integration.events.master.on_trash",
    },
}

scheduler_events = {
    "cron": {
        "* * * * *": [
            "erpnext_tally_integration.services.gateway.maintenance.run_gateway_maintenance"
        ],
        "*/5 * * * *": [
            "erpnext_tally_integration.services.queue.process_pending_entries"
        ],
        "0 * * * *": [
            "erpnext_tally_integration.services.reconciliation.pull_tally_masters"
        ],
        "0 2 * * *": [
            "erpnext_tally_integration.services.reconciliation.run_name_sanity_check"
        ],
    }
}

doctype_js = {
    "Quotation": "public/js/quotation.js",
    "Customer": "public/js/master_sync.js",
    "Item": "public/js/master_sync.js",
    "UOM": "public/js/master_sync.js",
    "Warehouse": "public/js/master_sync.js",
}
