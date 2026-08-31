frappe.provide("erpnext_tally_integration");

erpnext_tally_integration.quotation_focus_key = function () {
    return `tally_quotation_focus:${frappe.session.user}`;
};

erpnext_tally_integration.quotation_focus_enabled = function () {
    return localStorage.getItem(erpnext_tally_integration.quotation_focus_key()) === "1";
};

erpnext_tally_integration.apply_quotation_focus = function () {
    if (!erpnext_tally_integration.quotation_focus_enabled()) {
        return;
    }

    const hide_other_icons = (icons) => {
        (icons || []).forEach((icon) => {
            if (icon.label !== "Quotation Workspace") {
                icon.hidden = 1;
            }
        });
    };

    hide_other_icons(frappe.boot?.desktop_icons);
    hide_other_icons(frappe.desktop_icons);
};

erpnext_tally_integration.toggle_quotation_focus = function () {
    const enabled = !erpnext_tally_integration.quotation_focus_enabled();
    localStorage.setItem(erpnext_tally_integration.quotation_focus_key(), enabled ? "1" : "0");
    frappe.show_alert({
        message: enabled
            ? __("Other desktop shortcuts are now hidden.")
            : __("Other permitted desktop shortcuts are now visible."),
        indicator: "blue",
    });
    window.setTimeout(() => window.location.reload(), 250);
};

erpnext_tally_integration.setup_shortcut_action = function () {
    const items = frappe.boot?.navbar_settings?.settings_dropdown;
    if (!items) {
        return;
    }

    let item = items.find((row) => row.item_label === "Show/Hide Other Shortcuts");
    if (!item) {
        item = {
            name: "tally-shortcut-toggle",
            item_label: "Show/Hide Other Shortcuts",
            item_type: "Action",
            icon: "eye",
        };
        items.push(item);
    }
    item.name = item.name || "tally-shortcut-toggle";
    item.label = __(item.item_label);
    item.onClick = erpnext_tally_integration.toggle_quotation_focus;
};

erpnext_tally_integration.setup_desktop_user_menu = function (
    desktop_page = frappe.pages?.desktop?.desktop_page,
    refresh = true
) {
    if (!desktop_page?.add_menu_item) {
        return;
    }

    const label = __("Show/Hide Other Shortcuts");
    const existed = desktop_page.desktop_menu_items?.some((item) => item.label === label);
    desktop_page.add_menu_item({
        icon: "eye",
        label,
        order: 25,
        onClick: erpnext_tally_integration.toggle_quotation_focus,
    });

    if (refresh && !existed && $(".desktop-avatar").length) {
        desktop_page.setup_avatar();
    }
};

erpnext_tally_integration.setup_shortcut_action();
erpnext_tally_integration.apply_quotation_focus();
$(document).on("toolbar_setup page-change", () => {
    erpnext_tally_integration.setup_shortcut_action();
    erpnext_tally_integration.apply_quotation_focus();
    window.setTimeout(erpnext_tally_integration.setup_desktop_user_menu, 0);
});

$(document).on("desktop_screen", (_event, context) => {
    erpnext_tally_integration.setup_desktop_user_menu(context?.desktop, false);
});
