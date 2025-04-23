import frappe
from frappe.utils import get_link_to_form
from frappe import _
from frappe.model.mapper import get_mapped_doc
from frappe.utils import get_link_to_form


@frappe.whitelist()
def duplicate_item(item):

	original_doc = frappe.get_doc("Item", item)
	previous_category = frappe.db.get_value("Item", original_doc.name, "custom_category")
	if previous_category == "R&D":

		frappe.msgprint(
			msg=_("Please wait, the process is running. It may take 1-2 minutes."),
			indicator="blue",
			alert=True
		)

		# Check if there are any Work Orders linked to this item

		wo_list = frappe.get_all("Work Order", filters={"production_item": original_doc.name, "status": ["in", ["Draft", "Not Started"]]}, pluck="name")
		if wo_list:
			wo_links = ", ".join([get_link_to_form("Work Order", wo) for wo in wo_list])
			frappe.throw(
				_("The following Work Orders are linked to this item. Please cancel or close them before renaming:<br>{0}").format(wo_links)
			)

		# Deactivate Active BOMs

		doc = frappe.get_all("BOM", filters={"item": original_doc.name, "is_active": 1}, fields=["name"])
		if doc:
			for i in doc:
				bom = frappe.get_doc("BOM", i.name)
				bom.is_default = 0
				bom.is_active = 0
				bom.save()
				frappe.db.commit()
			frappe.msgprint("Active BOMs Deactivated")


		#  Quarantine all Existing Stock - it means block the stock

		batch = frappe.get_all("Batch", filters={"item": original_doc.name, "custom_status": ["!=", "Quarantine"]}, fields=["name"])
		if batch:
			for i in batch:
				batch_doc = frappe.get_doc("Batch", i.name)
				batch_doc.custom_status = "Quarantine"
				batch_doc.save()
				frappe.db.commit()
			frappe.msgprint("All the Existing Stock Quarantined")

		# Move existing stock to R&D Warehouse

		r_and_d_warehouse = frappe.get_all("Warehouse", filters={"name": "R&D - M"}, fields=["name"])
		if not r_and_d_warehouse:
			frappe.throw(_("Please create a warehouse named 'R&D - M' before R&D Stock Transfer"))
		r_and_d_warehouse_name = r_and_d_warehouse[0]["name"]

		bins = frappe.get_all("Bin", filters={"item_code": original_doc.name, "warehouse":["!=", r_and_d_warehouse_name], "actual_qty": (">", 0)}, fields=["warehouse", "actual_qty"])

		if bins:
			stock_entry = frappe.new_doc("Stock Entry")
			stock_entry.stock_entry_type = "Material Transfer"
			stock_entry.to_warehouse = r_and_d_warehouse_name

			for entry in bins:
				if entry["actual_qty"] > 0:
					stock_entry.append("items", {
						"item_code": original_doc.item_code,
						"s_warehouse": entry["warehouse"],
						"t_warehouse": r_and_d_warehouse_name,
						"qty": entry["actual_qty"],
					})

			stock_entry.insert(ignore_permissions=True)
			stock_entry.submit()
			frappe.msgprint(f"Stock for {original_doc.item_name} has been moved to {r_and_d_warehouse_name} Warehouse")


		# Create a new item with the same details as the original item

		new_item = frappe.get_doc(original_doc.as_dict())
		item_group = frappe.get_doc("Item Group", original_doc.item_group)
		prefix = item_group.custom__numbering_prefix

		if not prefix:
			frappe.throw(_("No custom numbering prefix found in Item Group {0}.").format(item_group.name))

		new_item.item_code = f"{prefix}-{original_doc.item_code}"
		new_item.item_name = f"{prefix}-{original_doc.item_name}"
		new_item.custom_category = "Commercial"
		new_item.custom_is_rnd = 0

		new_item.name = None
		new_item.flags.ignore_permissions = True

		new_item.insert()
		original_doc.disabled = 1
		original_doc.save()

		frappe.msgprint(f"Item {new_item.item_name} has been created with code {new_item.item_code}")

		return new_item.name


@frappe.whitelist()
def create_supplier_specific_item(source_name, target_doc=None):
	doclist = get_mapped_doc(
		"Item",
		source_name,
		{
			"Item": {
				"doctype": "Party Specific Item",
				"field_map": {
					"item_code": "based_on_value",
				},
			},
		},
		target_doc,
	)
	return doclist


def bacth_series(self, event):
	if self.item_group:
		item_group = frappe.get_doc("Item Group", self.item_group)
		if item_group.custom_batch_numbering_series:
			self.has_batch_no = 1
			self.create_new_batch = 1
			self.batch_number_series = item_group.custom_batch_numbering_series


def min_qty_notofication():
	item_list = frappe.get_all("Item", filters={"disabled": ["!=", 1], "is_stock_item":["!=", 0]}, fields=["name", "custom_min_wo_qty"])
	for i in item_list:
		bin_list = frappe.get_all("Bin", filters={"item_code": i.get("name")}, fields=["name", "actual_qty", "reserved_qty_for_production"])
		if bin_list:
			actual_qty1 = [0]
			reserved_qty_for_production1 = [0]
			for j in bin_list:
				actual_qty1.append(j.get("actual_qty"))
				reserved_qty_for_production1.append(j.get("reserved_qty_for_production"))
	
			stock_qty = sum(actual_qty1)-sum(reserved_qty_for_production1)
			min_qty = i.get("custom_min_wo_qty") or 0
			if stock_qty == 0 and min_qty == 0:
				continue
			if stock_qty <= (i.get("custom_min_wo_qty") or 0):
				notification = frappe.new_doc("Notification Log")
				notification.update({
					"for_user": "Administrator",
					"subject": "Minimum Stock Alert",
					"email_content": f"""<b>{i.get('name')}</b> has fallen below minimum stock.<br>Available: {stock_qty}, Minimum Required: {i.get("custom_min_wo_qty")}""",
					"type": "Alert"
				})
				notification.insert(ignore_permissions=True)
				
	

			
	
