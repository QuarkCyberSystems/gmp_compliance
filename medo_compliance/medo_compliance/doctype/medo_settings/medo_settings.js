// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Medo Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Run SSL Expiry Check"), function() {
			frappe.confirm(
				__("This will expire all Supplier Status records where the Valid To date has passed. Continue?"),
				function() {
					frappe.call({
						method: "medo_compliance.controller.supplier_specific_item.status_expired",
						freeze: true,
						freeze_message: __("Checking SSL expiry..."),
						callback: function(r) {
							if (r.message) {
								var count = r.message.expired_count;
								if (count > 0) {
									frappe.msgprint({
										title: __("SSL Expiry Check Complete"),
										message: __("{0} Supplier Status record(s) expired: {1}", [count, r.message.expired_names.join(", ")]),
										indicator: "orange"
									});
								} else {
									frappe.msgprint({
										title: __("SSL Expiry Check Complete"),
										message: __("No records to expire. All Valid To dates are current."),
										indicator: "green"
									});
								}
							}
						}
					});
				}
			);
		}, __("Actions"));

		frm.add_custom_button(__("Reset Batch Counters"), function() {
			frappe.confirm(
				__("This will reset all Supplier Status batch counters to zero. This action cannot be undone. Continue?"),
				function() {
					frappe.call({
						method: "medo_compliance.controller.supplier_specific_item.reset_batch_counters_manual",
						freeze: true,
						freeze_message: __("Resetting batch counters..."),
						callback: function(r) {
							if (r.message) {
								var count = r.message.reset_count;
								if (count > 0) {
									frappe.msgprint({
										title: __("Batch Counters Reset"),
										message: __("{0} Supplier Status record(s) had their batch counter reset to zero.", [count]),
										indicator: "orange"
									});
								} else {
									frappe.msgprint({
										title: __("Batch Counters Reset"),
										message: __("No records had a batch counter greater than zero."),
										indicator: "green"
									});
								}
							}
						}
					});
				}
			);
		}, __("Actions"));
	},
});
