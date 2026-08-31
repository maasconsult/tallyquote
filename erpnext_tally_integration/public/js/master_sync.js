["Customer", "Item", "UOM", "Warehouse"].forEach((doctype) => {
    frappe.ui.form.on(doctype, {
        refresh(frm) {
            if (frm.is_new()) {
                return;
            }
            frm.add_custom_button(__("Sync to Tally"), () => {
                frappe.call({
                    method: "erpnext_tally_integration.api.sync_master",
                    args: { doctype: frm.doctype, name: frm.doc.name },
                    freeze: true,
                    freeze_message: __("Queueing Tally synchronization..."),
                    callback: () => frappe.show_alert({
                        message: __("Tally synchronization queued"),
                        indicator: "green",
                    }),
                });
            }, __("Tally"));
        },
    });
});
