app_name = "erpnext_tally_integration"
app_title = "ERPNext Tally Integration"
app_publisher = "ERPNext Tally Integration Team"
app_description = "Synchronize approved ERPNext quotations to TallyPrime sales orders."
app_email = ""
app_license = "MIT"
required_apps = ["erpnext"]

after_install = "erpnext_tally_integration.setup.install.after_install"
after_migrate = "erpnext_tally_integration.setup.install.after_migrate"

doc_events = {
    "Quotation": {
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
}

