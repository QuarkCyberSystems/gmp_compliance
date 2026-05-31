frappe.query_reports["Reduced Testing"] = {
	filters: [
		{
			fieldname: "received_from",
			label: __("Received Date From"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1)
		},
		{
			fieldname: "received_to",
			label: __("Received Date To"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.get_today()
		}
	]
};
