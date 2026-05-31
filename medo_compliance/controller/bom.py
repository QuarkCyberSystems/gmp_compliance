import frappe
from frappe import _


def prevent_edit_if_released(doc, event):
	"""Sync is_active with workflow state, and block edits on a Released BOM."""
	# Keep is_active in sync with workflow_state
	if doc.workflow_state == "Inactive" and doc.is_active:
		doc.is_active = 0
	elif doc.workflow_state == "Released" and not doc.is_active:
		doc.is_active = 1

	if doc.workflow_state != "Released":
		return

	db_doc = frappe.db.get_value("BOM", doc.name, ["workflow_state"], as_dict=True)
	if not db_doc or db_doc.workflow_state != "Released":
		# Just transitioned into Released — allow this save
		return

	frappe.throw(
		_("BOM {0} is Released and cannot be edited. Use the workflow 'Inactive' action to deactivate it, then create a new BOM.").format(
			frappe.bold(doc.name)
		),
		title=_("BOM is Released")
	)


def validate_bom_uniqueness(doc, event):
	"""Ensure only one BOM exists per (item, quantity, uom) combination (active or deactivated)."""
	if not (doc.item and doc.quantity and doc.uom):
		return

	existing = frappe.db.get_value(
		"BOM",
		filters={
			"item": doc.item,
			"quantity": doc.quantity,
			"uom": doc.uom,
			"name": ["!=", doc.name or ""],
			"docstatus": ["!=", 2],
		},
		fieldname="name",
	)
	if existing:
		frappe.throw(
			_("A BOM already exists for Item {0} with Batch Size {1} {2}: {3}").format(
				frappe.bold(doc.item),
				frappe.bold(doc.quantity),
				frappe.bold(doc.uom),
				frappe.bold(existing),
			),
			title=_("Duplicate BOM"),
		)


def deactivate_bom():
    doc = frappe.get_all("BOM", filters={"is_active": 1, "workflow_state": "Released"}, fields=["name"])
    if doc:
        for i in doc:
            bom = frappe.get_doc("BOM", i.name)
            item = frappe.get_doc("Item", bom.item)
            if item.custom_category == "R&D":
                bom.is_active = 0
                bom.save()
                frappe.db.commit()
                
def set_bom_version(self, event):
    if self.name and "-" in self.name:
        self.custom_bom_version = self.name.split("-")[-1]
        self.save(ignore_permissions=True)
    
    
                

@frappe.whitelist()
def update_bom_workflow_state(item, category):
    # Permission check for API endpoint
    frappe.only_for(["Manufacturing Manager", "System Manager"])

    bom = frappe.get_all("BOM", filters={"item": item}, fields=["name"])
    if bom:
        for i in bom:
            bom = frappe.get_doc("BOM", i.name)
            if category == "R&D":
                bom.is_active = 0
                bom.save()
                frappe.db.commit()
                frappe.msgprint("BOM is deactivated")
            if category == "Commercial":
                bom.is_active = 1
                bom.save()
                frappe.db.commit()
                frappe.msgprint("BOM is activated")
                
                
@frappe.whitelist()
def get_item_group_items():
    """Get item groups allowed for BOM raw materials from Medo Settings."""
    settings = frappe.get_single("Medo Settings")
    if settings.bom_raw_material_item_groups:
        return [{"name": row.item_group} for row in settings.bom_raw_material_item_groups]
    return []


@frappe.whitelist()
def get_item_group_items1():
    """Get item groups allowed for BOM product (item to manufacture) from Medo Settings."""
    settings = frappe.get_single("Medo Settings")
    if settings.bom_product_item_groups:
        return [{"name": row.item_group} for row in settings.bom_product_item_groups]
    return []                
                
