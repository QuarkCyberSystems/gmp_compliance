// Copyright (c) 2026, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.query_reports["Inventory Status Balance"] = {
    filters: [
        { fieldname: "gmp_only", label: __("GMP Items Only"), fieldtype: "Check", default: 1 },
        { fieldname: "item_group", label: __("Item Group"), fieldtype: "Link", options: "Item Group" },
        { fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item" },
        { fieldname: "batch_no", label: __("Batch"), fieldtype: "Link", options: "Batch" },
        { fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Link", options: "Warehouse" },
        {
            fieldname: "status", label: __("Inventory Status"), fieldtype: "Select",
            options: ["", "Quarantine", "Released", "Blocked", "Rejected", "Conditional Released", "Unclassified"].join("\n"),
        },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "status" && data) {
            const color = {
                Released: "green", Quarantine: "orange", Blocked: "red",
                Rejected: "red", "Conditional Released": "blue", Unclassified: "gray",
            }[data.status] || "gray";
            value = `<span class="indicator-pill ${color}">${frappe.utils.escape_html(data.status || "")}</span>`;
        }
        return value;
    },
};
