frappe.ui.form.on("Quotation", {
    refresh(frm) {
        if (frm.doc.docstatus === 1 && !["Queued", "In Progress", "Synced"].includes(frm.doc.tally_sync_status)) {
            frm.add_custom_button(__("Sync to Tally"), () => {
                frappe.call({
                    method: "erpnext_tally_integration.api.sync_quotation",
                    args: { quotation: frm.doc.name },
                    freeze: true,
                    freeze_message: __("Queueing Tally synchronization..."),
                    callback: () => {
                        frappe.show_alert({ message: __("Tally synchronization queued"), indicator: "green" });
                        frm.reload_doc();
                    },
                });
            }, __("Tally"));
        }
    },
});

