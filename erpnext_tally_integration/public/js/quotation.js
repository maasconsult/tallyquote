frappe.ui.form.on("Quotation", {
    setup(frm) {
        erpnext_tally_integration.apply_mobile_tax_default(frm);
    },

    company(frm) {
        frm.__tally_default_tax_company = null;
        erpnext_tally_integration.apply_mobile_tax_default(frm);
    },

    refresh(frm) {
        erpnext_tally_integration.apply_mobile_tax_default(frm);
        erpnext_tally_integration.add_mobile_discount_button(frm);
        erpnext_tally_integration.setup_quotation_outcome_buttons(frm);

        const approved = cint(frm.doc.tally_is_approved) && frm.doc.status !== "Lost";
        if (
            frm.doc.docstatus !== 1 ||
            !approved ||
            frm.doc.tally_sync_status === "In Progress"
        ) {
            return;
        }

        const is_resync = frm.doc.tally_sync_status === "Synced";
        const is_retry = ["Queued", "Exception"].includes(frm.doc.tally_sync_status);
        const label = is_resync ? "Resync to Tally" : is_retry ? "Retry Sync to Tally" : "Sync to Tally";
        frm.add_custom_button(__(label), () => {
                frappe.call({
                    method: "erpnext_tally_integration.api.sync_quotation",
                    args: { quotation: frm.doc.name, force: is_resync || is_retry ? 1 : 0 },
                    freeze: true,
                    freeze_message: __("Queueing Tally synchronization..."),
                    callback: () => {
                        frappe.show_alert({ message: __("Tally synchronization queued"), indicator: "green" });
                        frm.reload_doc();
                    },
                });
        }, __("Tally"));
    },
});

frappe.provide("erpnext_tally_integration");

erpnext_tally_integration.apply_mobile_tax_default = async function (frm) {
    if (
        !frappe.is_mobile() ||
        !frm.is_new() ||
        !frm.doc.company ||
        frm.doc.taxes_and_charges ||
        (frm.doc.taxes || []).length ||
        frm.__tally_default_tax_company === frm.doc.company
    ) {
        return;
    }
    frm.__tally_default_tax_company = frm.doc.company;
    const response = await frappe.call({
        method: "erpnext_tally_integration.api.get_default_sales_taxes",
        args: { company: frm.doc.company },
    });
    if (response.message && !frm.doc.taxes_and_charges) {
        await frm.set_value("taxes_and_charges", response.message);
        await frm.trigger("taxes_and_charges");
    }
};

erpnext_tally_integration.add_mobile_discount_button = function (frm) {
    if (!frappe.is_mobile() || frm.doc.docstatus !== 0) {
        return;
    }
    frm.add_custom_button(__("Simple Discount"), () => {
        const dialog = new frappe.ui.Dialog({
            title: __("Discount on Net Total"),
            fields: [
                {
                    fieldname: "discount_type",
                    fieldtype: "Select",
                    label: __("Discount Type"),
                    options: ["Percentage", "Amount"],
                    default: "Percentage",
                    reqd: 1,
                },
                {
                    fieldname: "value",
                    fieldtype: "Float",
                    label: __("Value"),
                    reqd: 1,
                },
            ],
            primary_action_label: __("Apply"),
            primary_action: async (values) => {
                if (flt(values.value) < 0) {
                    frappe.msgprint(__("Discount cannot be negative."));
                    return;
                }
                const percentage = values.discount_type === "Percentage";
                if (percentage && flt(values.value) > 100) {
                    frappe.msgprint(__("Percentage discount cannot exceed 100%."));
                    return;
                }
                await frm.set_value({
                    apply_discount_on: "Net Total",
                    additional_discount_percentage: percentage ? flt(values.value) : 0,
                    discount_amount: percentage ? 0 : flt(values.value),
                });
                frm.trigger("calculate_taxes_and_totals");
                dialog.hide();
            },
        });
        dialog.show();
    });
};

erpnext_tally_integration.setup_quotation_outcome_buttons = function (frm) {
    window.setTimeout(() => {
        frm.remove_custom_button(__("Set as Lost"));

        if (frm.doc.docstatus !== 1 || frm.doc.status === "Ordered" || !frm.has_perm("write")) {
            return;
        }

        const group = __("Set Status");
        if (frm.doc.status !== "Lost") {
            frm.add_custom_button(
                __("Set as Lost"),
                () => frm.trigger("set_as_lost_dialog"),
                group
            );
        }

        if (!cint(frm.doc.tally_is_approved) || frm.doc.status === "Lost") {
            frm.add_custom_button(
                __("Set as Won"),
                () => {
                    frappe.call({
                        method: "erpnext_tally_integration.api.set_quotation_as_won",
                        args: { quotation: frm.doc.name },
                        freeze: true,
                        freeze_message: __("Setting quotation as Won..."),
                        callback: () => frm.reload_doc(),
                    });
                },
                group
            );
        } else {
            frm.dashboard.add_indicator(__("Won"), "green");
        }
    }, 0);
};
