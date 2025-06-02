# Copyright (c) 2025, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe


def execute(filters=None):
	if not filters:
		filters = {}

	columns = get_columns(filters)
	data = get_data(filters)
	return columns, data


def get_columns(filters):
	columns = [
		{
			"label": ("Item"),
			"fieldname": "item",
			"fieldtype": "Link",
			"options": "Item",
			"width": 150
		},
		{
			"label": "Item Name",
			"fieldname": "item_name",
			"fieldtype": "Data",
			"width": 250
		},
		{
			"label": ("Required Stock"),
			"fieldname": "required_stcok",
			"fieldtype": "Float",
		},
		{
			"label": ("Available Stock"),
			"fieldname": "available_stcok",
			"fieldtype": "Float",
		},
	]
	return columns



# def get_data(filters):
    
# 	raw_materials = frappe.db.sql("""
# 		SELECT 
# 			woi.item_code AS item,
# 			it.item_name AS item_name,
# 			SUM(woi.required_qty) AS required_stcok
# 		FROM 
# 			`tabWork Order` wo
# 		JOIN 
# 			`tabWork Order Item` woi ON wo.name = woi.parent
# 		LEFT JOIN
# 			`tabItem` it ON woi.item_code = it.name
# 		WHERE 
# 			wo.docstatus < 2
# 			AND wo.status IN ('Draft', 'Submitted', 'Not Started', 'In Process')
# 		GROUP BY 
# 			woi.item_code, it.item_name
# 	""", as_dict=True)

# 	return raw_materials


def get_data(filters):
	# Determine valid statuses based on filter
	if filters.get("include") == 1:
		valid_statuses = ("Quarantine", "Released", "Rejected", "Blocked")
	else:
		valid_statuses = ("Quarantine", "Released")

	# Fetch required stock from open work orders
	raw_materials = frappe.db.sql("""
		SELECT 
			woi.item_code AS item,
			it.item_name AS item_name,
			SUM(woi.required_qty) AS required_stcok
		FROM 
			`tabWork Order` wo
		JOIN 
			`tabWork Order Item` woi ON wo.name = woi.parent
		LEFT JOIN
			`tabItem` it ON woi.item_code = it.name
		WHERE 
			wo.docstatus < 2
			AND wo.status IN ('Draft', 'Submitted', 'Not Started', 'In Process')
		GROUP BY 
			woi.item_code, it.item_name
	""", as_dict=True)

	# Get available stock from Batch Status Balance based on status filter
	item_codes = [d["item"] for d in raw_materials]

	if not item_codes:
		return []

	batch_balances = frappe.db.sql("""
		SELECT
			item AS item_code,
			SUM(qty) AS available_stcok
		FROM
			`tabBatch Status Balance`
		WHERE
			status IN %(valid_statuses)s
			AND item IN %(item_codes)s
		GROUP BY
			item
	""", {
		"valid_statuses": valid_statuses,
		"item_codes": item_codes
	}, as_dict=True)

	# Map item_code to available stock
	stock_map = {b.item_code: b.available_stcok for b in batch_balances}

	# Attach available stock to each row and filter by demand
	result = []
	for row in raw_materials:
		available = stock_map.get(row["item"], 0)
		row["available_stcok"] = available
		if row["required_stcok"] > available:
			result.append(row)

	return result



