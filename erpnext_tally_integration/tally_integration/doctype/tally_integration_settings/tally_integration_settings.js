frappe.ui.form.on("Tally Integration Settings", {
    refresh(frm) {
        frm.add_custom_button(__("Test Connection"), () => {
            frappe.call({
                method: "erpnext_tally_integration.api.test_connection",
                freeze: true,
                freeze_message: __("Connecting to TallyPrime..."),
                callback: (response) => {
                    if (response.message) {
                        frappe.msgprint(response.message);
                    }
                },
            });
        });

        frm.add_custom_button(__("Pull Masters Now"), () => {
            frappe.call({
                method: "erpnext_tally_integration.api.pull_masters_now",
                freeze: true,
                freeze_message: __("Queueing master synchronization..."),
                callback: () => frappe.show_alert({ message: __("Master pull queued"), indicator: "green" }),
            });
        });
    },
});

