// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.query_reports["Work Order Stock Demand"] = {
	"tree": true,
	"initial_depth": 1,
	"filters": [
		{
			"fieldname": "company",
			"label": __("Company"),
			"fieldtype": "Link",
			"options": "Company",
			"default": frappe.defaults.get_user_default("Company")
		},
		{
			"fieldname": "work_order",
			"label": __("Work Order"),
			"fieldtype": "Link",
			"options": "Work Order",
			"get_query": function () {
				return { filters: { docstatus: 1, status: "Not Started" } };
			}
		},
		{
			"fieldname": "hide_covered",
			"label": __("Only show shortages"),
			"fieldtype": "Check",
			"default": 1
		},
	],
	"formatter": function (value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "coverage" && data) {
			if (data.coverage === "Short") {
				value = `<span style="color:var(--red-500)">${value}</span>`;
			} else if (data.coverage === "In QC") {
				value = `<span style="color:var(--orange-500)">${value}</span>`;
			} else if (data.coverage === "OK") {
				value = `<span style="color:var(--green-600)">${value}</span>`;
			}
		}
		if (column.fieldname === "shortfall_qty" && data && flt(data.shortfall_qty) > 0) {
			value = `<span style="color:var(--red-500);font-weight:600">${value}</span>`;
		}
		return value;
	},
};
