frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Quotation Outcomes"] = {
    method: "erpnext_tally_integration.tally_integration.dashboard_chart_source.quotation_outcomes.quotation_outcomes.get",
    filters: [
        {
            fieldname: "company",
            label: __("Company"),
            fieldtype: "Link",
            options: "Company",
            default: frappe.defaults.get_user_default("Company"),
        },
    ],
};
