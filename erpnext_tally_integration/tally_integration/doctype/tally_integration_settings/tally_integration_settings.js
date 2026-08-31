frappe.ui.form.on("Tally Integration Settings", {
    refresh(frm) {
        frm.toggle_display(
            ["tally_host", "tally_port", "timeout_seconds", "master_sync_enabled", "pull_from_tally"],
            Boolean(frm.doc.direct_connect_enabled)
        );

        if (frm.doc.direct_connect_enabled) {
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
        }

        frm.add_custom_button(__("Manual Sync Now"), () => {
            frappe.call({
                method: "erpnext_tally_integration.api.manual_sync_now",
                freeze: true,
                freeze_message: __("Queueing manual synchronization..."),
                callback: (response) => {
                    const message = response.message?.message || __("Manual synchronization queued");
                    frappe.show_alert({ message, indicator: "green" }, 7);
                },
            });
        });
    },
    direct_connect_enabled(frm) {
        if (frm.doc.direct_connect_enabled && frm.doc.gateway_mode_enabled) {
            frm.set_value("gateway_mode_enabled", 0);
        }
    },
    gateway_mode_enabled(frm) {
        if (frm.doc.gateway_mode_enabled && frm.doc.direct_connect_enabled) {
            frm.set_value("direct_connect_enabled", 0);
        }
    },
});
