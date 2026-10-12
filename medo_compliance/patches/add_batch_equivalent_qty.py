import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
	"""FAL feedback #13: show a batch's qty in the item's alternate UOM (e.g. Kg -> THO) on the
	Batch form, Batch list and Inventory Status Balance. Creates the fields and backfills the
	UOM + factor on existing batches; the equivalent qty is virtual (batch_qty x factor)."""
	create_custom_fields({
		"Batch": [
			{"fieldname": "custom_equivalent_qty", "label": "Equivalent Qty", "fieldtype": "Float",
			 "insert_after": "batch_qty", "read_only": 1, "is_virtual": 1, "precision": "2",
			 "options": "(doc.batch_qty or 0) * (doc.custom_equivalent_factor or 0)",
			 "depends_on": "eval:doc.custom_equivalent_uom",
			 "description": "Batch qty in the item's alternate UOM (see Equivalent UOM)."},
			{"fieldname": "custom_equivalent_uom", "label": "Equivalent UOM", "fieldtype": "Link",
			 "options": "UOM", "insert_after": "custom_equivalent_qty", "read_only": 1},
			{"fieldname": "custom_equivalent_factor", "label": "Equivalent per Stock UOM", "fieldtype": "Float",
			 "insert_after": "custom_equivalent_uom", "read_only": 1, "hidden": 1},
		]
	}, update=True)

	from medo_compliance.controller.batch import equivalent_uom
	cache = {}
	for b in frappe.get_all("Batch", filters={"custom_equivalent_uom": ["is", "not set"]}, fields=["name", "item"]):
		if b.item not in cache:
			cache[b.item] = equivalent_uom(b.item)
		uom, factor = cache[b.item]
		if uom:
			frappe.db.set_value("Batch", b.name, {"custom_equivalent_uom": uom, "custom_equivalent_factor": factor},
			                    update_modified=False)
