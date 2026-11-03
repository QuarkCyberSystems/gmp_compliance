// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Supplier Status", {
	custom_valid_from(frm) {
		// Default Valid To to N years after Valid From (N from Medo Settings,
		// "Supplier Status Validity (Years)", default 3). Only fill when Valid To is
		// empty so a value the user has set is kept; it stays editable before submit.
		if (!frm.doc.custom_valid_from || frm.doc.custom_valid_to) {
			return;
		}
		frappe.db.get_single_value("Medo Settings", "supplier_status_validity_years").then((years) => {
			years = parseInt(years, 10) || 3;
			if (frm.doc.custom_valid_from && !frm.doc.custom_valid_to) {
				frm.set_value("custom_valid_to", frappe.datetime.add_months(frm.doc.custom_valid_from, years * 12));
			}
		});
	},
});
