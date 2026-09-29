"""Add a Batch Size Type (Fixed / Range) flag on Item Group, driving the Work Order
qty-to-manufacture control:
  - Fixed: qty is taken from the BOM and cannot be modified.
  - Range: qty defaults from the BOM and is editable within the item's Min/Max WO Qty.
Idempotent. Backfills the semi-finished groups by name (…Fixed… -> Fixed, …Range… -> Range)."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    create_custom_fields(
        {
            "Item Group": [
                {
                    "fieldname": "custom_batch_size_type",
                    "label": "Batch Size Type",
                    "fieldtype": "Select",
                    "options": "\nFixed\nRange",
                    "insert_after": "custom_is_gmp" if frappe.db.has_column("Item Group", "custom_is_gmp") else "item_group_name",
                    "description": "Work Order qty control: Fixed = qty from BOM, locked. "
                                   "Range = qty from BOM, editable within the item's Min/Max WO Qty.",
                }
            ]
        },
        ignore_validate=True,
    )

    # Backfill the semi-finished groups (only where not already set)
    for name in frappe.get_all("Item Group", pluck="name"):
        if frappe.db.get_value("Item Group", name, "custom_batch_size_type"):
            continue
        low = (name or "").lower()
        if "fixed" in low:
            frappe.db.set_value("Item Group", name, "custom_batch_size_type", "Fixed", update_modified=False)
        elif "range" in low:
            frappe.db.set_value("Item Group", name, "custom_batch_size_type", "Range", update_modified=False)
    frappe.db.commit()
