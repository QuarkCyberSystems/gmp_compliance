import frappe
from frappe import _


def execute(filters=None):
	columns = get_columns()
	data = get_data(filters)
	return columns, data


def get_columns():
	return [
		{
			"fieldname": "item_code",
			"label": _("Item"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 150
		},
		{
			"fieldname": "supplier",
			"label": _("Supplier"),
			"fieldtype": "Link",
			"options": "Supplier",
			"width": 150
		},
		{
			"fieldname": "manufacturer",
			"label": _("Manufacturer"),
			"fieldtype": "Link",
			"options": "Manufacturer",
			"width": 150
		},
		{
			"fieldname": "lot_number",
			"label": _("Lot Number"),
			"fieldtype": "Data",
			"width": 130
		},
		{
			"fieldname": "theor_batch_counter",
			"label": _("Theor. Batch Counter"),
			"fieldtype": "Int",
			"width": 120
		},
		{
			"fieldname": "current_batch_counter",
			"label": _("Current Batch Counter"),
			"fieldtype": "Int",
			"width": 120
		},
		{
			"fieldname": "full_testing",
			"label": _("Full Testing?"),
			"fieldtype": "Check",
			"width": 100
		},
	]


def get_data(filters):
	received_from = filters.get("received_from")
	received_to = filters.get("received_to")

	if not received_from or not received_to:
		return []

	# Get Purchase Receipt Items within date range that have batches
	pr_items = frappe.db.sql("""
		SELECT
			pri.item_code,
			pri.batch_no,
			pri.custom_supplier_status,
			pr.supplier,
			pr.posting_date
		FROM `tabPurchase Receipt Item` pri
		JOIN `tabPurchase Receipt` pr ON pr.name = pri.parent
		WHERE pr.posting_date BETWEEN %(received_from)s AND %(received_to)s
			AND pr.docstatus = 1
			AND pri.batch_no IS NOT NULL
			AND pri.batch_no != ''
	""", {"received_from": received_from, "received_to": received_to}, as_dict=True)

	data = []
	seen = set()

	for row in pr_items:
		# Avoid duplicate rows for same batch
		if row.batch_no in seen:
			continue

		# Get Supplier Status - from PR Item link or by lookup
		ssl_name = row.custom_supplier_status
		if not ssl_name:
			ssl_list = frappe.get_all("Supplier Status",
				filters={"based_on_value": row.item_code, "party": row.supplier, "disabled": 0},
				fields=["name"],
				limit=1
			)
			if ssl_list:
				ssl_name = ssl_list[0].name

		if not ssl_name:
			continue

		ssl = frappe.db.get_value("Supplier Status", ssl_name,
			["custom_manufacturer", "custom_batch_counter"], as_dict=True)

		if not ssl or not ssl.custom_manufacturer:
			continue

		# Check if reduced testing applies (from Manufacturer)
		reduced_testing = frappe.db.get_value("Manufacturer", ssl.custom_manufacturer,
			"custom_reduced_testing_applied")

		if not reduced_testing:
			continue

		# Get latest ISC for this batch to check full_testing
		full_testing = 0
		isc = frappe.get_all("Inventory Status Change",
			filters={"batch_no": row.batch_no, "docstatus": 1},
			fields=["full_testing"],
			order_by="creation desc",
			limit=1
		)
		if isc:
			full_testing = isc[0].full_testing or 0

		seen.add(row.batch_no)

		data.append({
			"item_code": row.item_code,
			"supplier": row.supplier,
			"manufacturer": ssl.custom_manufacturer,
			"lot_number": row.batch_no,
			"theor_batch_counter": 10,
			"current_batch_counter": ssl.custom_batch_counter or 0,
			"full_testing": full_testing,
		})

	return data
