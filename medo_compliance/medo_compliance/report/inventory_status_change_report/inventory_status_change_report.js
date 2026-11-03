// Copyright (c) 2026, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.query_reports["Inventory Status Change Report"] = {
    filters: [
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date",
          default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date",
          default: frappe.datetime.get_today() },
        { fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
        { fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
        { fieldname: "batch_no", label: __("Lot / Batch"), fieldtype: "Link", options: "Batch" },
        { fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Link", options: "Warehouse" },
        {
            fieldname: "from_status", label: __("From Status"), fieldtype: "Select",
            options: ["", "Quarantine", "Released", "Blocked", "Rejected", "Conditional Released", "Unclassified"].join("\n"),
        },
        {
            fieldname: "to_status", label: __("To Status"), fieldtype: "Select",
            options: ["", "Quarantine", "Released", "Blocked", "Rejected", "Conditional Released"].join("\n"),
        },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (["from_status", "to_status"].includes(column.fieldname) && data) {
            const status = data[column.fieldname];
            const color = {
                Released: "green", Quarantine: "orange", Blocked: "red",
                Rejected: "red", "Conditional Released": "blue", Unclassified: "gray",
            }[status] || "gray";
            value = `<span class="indicator-pill ${color}">${frappe.utils.escape_html(status || "")}</span>`;
        }
        return value;
    },
};
