frappe.ui.form.on("Tally Integration Exception", {
    refresh(frm) {
        if (!frm.is_new() && frm.doc.queue_entry && frm.doc.status !== "Resolved") {
            frm.add_custom_button(__("Resolve and Retry"), () => {
                frm.call("retry").then(() => {
                    frappe.show_alert({ message: __("Queued for retry"), indicator: "green" });
                    frm.reload_doc();
                });
            });
        }
    },
});

