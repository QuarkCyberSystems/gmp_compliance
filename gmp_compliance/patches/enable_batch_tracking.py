import frappe


def execute():
	"""Turn on ERPNext's batch/serial switch, which GMP batch tracking depends on.

	ERPNext v16 added Stock Settings > "Activate Serial / Batch No for Item" and refuses
	`has_batch_no` on any item while it is off. ERPNext's own patch only enables it on sites
	that already hold batches, so a fresh GMP site would start with it off.
	"""
	frappe.db.set_single_value("Stock Settings", "enable_serial_and_batch_no_for_item", 1)
	frappe.db.set_default("enable_serial_and_batch_no_for_item", 1)
