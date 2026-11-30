// Copyright (c) 2026, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.query_reports["Weighing Report"] = {
    filters: [
        { fieldname: "work_order", label: __("Work Order"), fieldtype: "Link", options: "Work Order" },
        {
            fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company",
            default: frappe.defaults.get_user_default("Company"),
        },
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date",
          default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date",
          default: frappe.datetime.get_today() },
        { fieldname: "item_code", label: __("Material"), fieldtype: "Link", options: "Item" },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "result" && data) {
            const v = data.result || "";
            const color = v.indexOf("In tolerance") >= 0 ? "green" : (v.indexOf("Out") >= 0 ? "red" : "orange");
            value = `<span class="indicator-pill ${color}">${frappe.utils.escape_html(v)}</span>`;
        }
        return value;
    },
};
