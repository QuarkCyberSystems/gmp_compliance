// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.query_reports["Work Order Stock Demand"] = {
	"filters": [
		{
			"fieldname": "include",
			"label": __("Include Expired & Rejected"),
			"fieldtype": "Check",
			"default": 0
		},
	]
};
