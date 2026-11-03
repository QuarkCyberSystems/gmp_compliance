import frappe
from frappe.utils import add_months, flt, get_link_to_form, nowdate
from frappe import _
from frappe.model.mapper import get_mapped_doc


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

		# batch = frappe.get_all("Batch", filters={"item": original_doc.name, "custom_status": ["!=", "Quarantine"]}, fields=["name"])
		# if batch:
		# 	for i in batch:
		# 		batch_doc = frappe.get_doc("Batch", i.name)
		# 		batch_doc.custom_status = "Quarantine"
		# 		batch_doc.save()
		# 		frappe.db.commit()
		# 	frappe.msgprint("All the Existing Stock Quarantined")
   
		# Batch Status Balance manipulation retired: the R&D conversion moves real stock to the
		# R&D warehouse via the Stock Entry below; inventory status follows the stock in the native
		# ledger. (Converted items become R&D = non-GMP, so status no longer applies.)

		# Move existing stock to R&D Warehouse

		medo_doc = frappe.get_doc("Medo Settings")
		if not medo_doc.r_and_d_warehouse:
			frappe.throw(_("Please Select R&D Warehouse using Medo Settings before R&D Stock Transfer"))
		r_and_d_warehouse = frappe.get_all("Warehouse", filters={"name": medo_doc.r_and_d_warehouse}, fields=["name"])
		r_and_d_warehouse_name = r_and_d_warehouse[0]["name"] if r_and_d_warehouse else None
		if not r_and_d_warehouse_name:
			frappe.throw(_("R&D Warehouse not found"))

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

		# new_item = frappe.get_doc(original_doc.as_dict())
		# item_group = frappe.get_doc("Item Group", original_doc.item_group)
		# prefix = item_group.custom__numbering_prefix

		# if not prefix:
		# 	frappe.throw(_("No custom numbering prefix found in Item Group {0}.").format(item_group.name))

		# new_item.item_code = f"{prefix}-{original_doc.item_code}"
		# new_item.item_name = f"{prefix}-{original_doc.item_name}"
		# new_item.custom_category = "Commercial"
		# new_item.custom_is_rnd = 0
		# new_item.disabled = 1

		# new_item.name = None
		# new_item.flags.ignore_permissions = True

		# new_item.insert()
		# original_doc.disabled = 1
		# original_doc.save()

		# frappe.msgprint(f"Item {new_item.item_name} has been created with code {new_item.item_code}")

		# return new_item.name

		return "Success"


@frappe.whitelist()
def create_new_item(source_name, target_doc=None):
    original_doc = frappe.get_doc("Item", source_name)
    item_group = frappe.get_doc("Item Group", original_doc.item_group)
    prefix = item_group.custom__numbering_prefix

    if not prefix:
        frappe.throw(_("No custom numbering prefix found in Item Group {0}.").format(item_group.name))

    def set_custom_fields(source, target):
        target.item_code = f"{prefix}-{source.item_code}"
        target.item_name = f"{prefix}-{source.item_name}"
        target.custom_category = "Commercial"
        target.custom_is_rnd = 0
        target.disabled = 1
        target.item_group = ""
        target.variant_of = ""

        target.name = None
        target.flags.ignore_permissions = True

    new_doc = get_mapped_doc(
        "Item",
        source_name,
        {
            "Item": {
                "doctype": "Item"
            }
        },
        target_doc,
        set_custom_fields
    )
    
    original_doc.disabled = 1
    original_doc.save()

    return new_doc



@frappe.whitelist()
def create_supplier_specific_item(source_name, target_doc=None):
	doclist = get_mapped_doc(
		"Item",
		source_name,
		{
			"Item": {
				"doctype": "Supplier Status",
				"field_map": {
					"item_code": "based_on_value",
				},
			},
		},
		target_doc,
	)
	return doclist


@frappe.whitelist()
def item_rename(item, custom_item_group_prefix, item_group):
	# Permission check for API endpoint
	frappe.only_for(["Stock Manager", "System Manager"])

	# Validate item exists
	if not frappe.db.exists("Item", item):
		frappe.throw(_("Item {0} does not exist").format(item))

	if not frappe.db.exists("Item Group", item_group):
		frappe.throw(_("Item Group {0} does not exist").format(item_group))

	original_doc = frappe.get_doc("Item", item)
	previous_prefix = original_doc.custom_item_group_prefix

	if custom_item_group_prefix == previous_prefix:
		return

	series = f".{custom_item_group_prefix}..#####"
	new_item_name = frappe.model.naming.make_autoname(series)

	renamed_item = frappe.rename_doc("Item", item, new_item_name, force=True)

	new_doc = frappe.get_doc("Item", renamed_item)
	new_doc.item_group = item_group
	new_doc.custom_item_group_prefix = custom_item_group_prefix
	new_doc.save(ignore_permissions=True)
	frappe.db.commit()
	return renamed_item


def set_is_gmp_flag(self, event=None):
	"""Maintain Item.custom_is_gmp from the GMP item-group list (Medo Settings).
	This boolean is fetched onto stock lines and drives the Inventory Status
	dimension's mandatory_depends_on, so inventory-status tracking applies only
	to GMP items (non-GMP/R&D items are exempt)."""
	from medo_compliance.controller.inventory_status import is_gmp_item_group

	self.custom_is_gmp = 1 if is_gmp_item_group(self.item_group) else 0


def batch_series(self, event):
	if self.item_group:
		item_group = frappe.get_doc("Item Group", self.item_group)
		if item_group.custom_batch_numbering_series:
			self.has_batch_no = 1
			self.create_new_batch = 1
			self.batch_number_series = item_group.custom_batch_numbering_series


def min_qty_notification():
	"""Forward-looking minimum-stock alert (spec: Work Orders workshop / Notifications).

	Rather than only reacting once stock is already below minimum, this projects ~2 months
	ahead: it subtracts the demand from open/draft Work Orders that are scheduled to start
	within the look-ahead window (or have no planned start date, treated as imminent) from
	current free stock. If that projection breaches the item minimum, Logistics is alerted
	now -- i.e. roughly two months before the inventory would actually fall below minimum."""
	horizon = add_months(nowdate(), 2)
	item_list = frappe.get_all("Item", filters={"disabled": ["!=", 1], "is_stock_item":["!=", 0]}, fields=["name", "custom_min_wo_qty"])
	for i in item_list:
		bin_list = frappe.get_all("Bin", filters={"item_code": i.get("name")}, fields=["name", "actual_qty", "reserved_qty_for_production"])
		if bin_list:
			stock_qty = sum(flt(j.get("actual_qty")) for j in bin_list) \
				- sum(flt(j.get("reserved_qty_for_production")) for j in bin_list)

			# Demand from open Work Orders scheduled to start within the look-ahead window
			# (or with no planned start date -> treated as imminent demand).
			horizon_demand = frappe.db.sql("""
				SELECT COALESCE(SUM(woi.required_qty - woi.transferred_qty), 0) as pending_qty
				FROM `tabWork Order Item` woi
				INNER JOIN `tabWork Order` wo ON wo.name = woi.parent
				WHERE woi.item_code = %s
				AND wo.status IN ('Not Started', 'In Process', 'Draft')
				AND wo.docstatus < 2
				AND (wo.planned_start_date IS NULL OR wo.planned_start_date <= %s)
			""", (i.get("name"), horizon), as_dict=True)
			wo_demand = flt(horizon_demand[0].pending_qty) if horizon_demand else 0
			projected_available = stock_qty - wo_demand

			min_qty = flt(i.get("custom_min_wo_qty"))
			if projected_available == 0 and min_qty == 0:
				continue
			if projected_available <= min_qty:
				# Get Logistics role users for notification
				users = frappe.get_all("Has Role", filters={"role": "Logistics", "parenttype": "User"}, pluck="parent")
				if not users:
					users = ["Administrator"]
				for user in users:
					notification = frappe.new_doc("Notification Log")
					notification.update({
						"for_user": user,
						"subject": "Projected Minimum Stock Alert",
						"email_content": f"""<b>{i.get('name')}</b> is projected to fall below minimum stock within 2 months (by {horizon}).<br>Current free stock: {stock_qty}, Demand due in window: {wo_demand}, Projected available: {projected_available}, Minimum required: {min_qty}""",
						"type": "Alert"
					})
					notification.insert(ignore_permissions=True)


def sync_ssl_item_fields(self, event):
	"""When Item data changes, update all linked Supplier Status records."""
	field_map = {
		"item_name": "custom_internal_article_number_jkz",
		"item_group": "custom_item_group",
		"custom_internal_article_number": "internal_article_number",
	}

	ssl_list = frappe.get_all("Supplier Status",
		filters={"based_on_value": self.name},
		fields=["name"]
	)

	if not ssl_list:
		return

	updates = {}
	for item_field, ssl_field in field_map.items():
		updates[ssl_field] = self.get(item_field)

	for ssl in ssl_list:
		frappe.db.set_value("Supplier Status", ssl.name, updates, update_modified=False)
