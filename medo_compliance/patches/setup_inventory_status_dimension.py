"""Phase 1 of the batch-status redesign.

Track inventory status (Quarantine / Released / Blocked / Rejected / Conditional
Released) as a native ERPNext **Inventory Dimension** on the stock ledger, instead
of the hand-maintained `Batch Status Balance` parallel ledger (which drifts from
real stock). Status becomes a column of every Stock Ledger Entry, so one batch can
hold qty in multiple statuses, transfers/consumption/cancels carry the status
automatically, and `validate_negative_stock` enforces conservation.

GMP scoping: status tracking applies to GMP items only. We derive `Item.custom_is_gmp`
from `Medo Settings.gmp_item_groups`, fetch it onto the stock lines, and set the
dimension's `mandatory_depends_on = "doc.custom_is_gmp"`. Non-GMP/R&D items leave the
status empty and are exempt (negative-stock only fires on tagged rows).

Idempotent. Replaces the earlier hand-created (un-versioned) dimension that was
misconfigured against `Inventory State` / `Serial and Batch Entry` and never worked.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

STATUSES = ["Quarantine", "Released", "Blocked", "Rejected", "Conditional Released"]
DIMENSION = "Inventory Status"  # both the dimension name and its master doctype
GENERATED_FIELDS = [
    "inventory_status", "to_inventory_status",
    "from_inventory_status", "rejected_inventory_status", "inventory_status_change",
]
# Operator-facing stock lines where the GMP flag must be visible for the
# mandatory_depends_on expression to evaluate (intake / reclass / transfer / shipment).
GMP_FLAG_DOCTYPES = ["Purchase Receipt Item", "Stock Entry Detail", "Delivery Note Item"]


def execute():
    _ensure_status_master()
    _ensure_gmp_flag_fields()
    _backfill_gmp_flag()
    _rebuild_dimension()
    frappe.db.commit()


def _ensure_status_master():
    for status in STATUSES:
        if not frappe.db.exists(DIMENSION, status):
            frappe.get_doc({"doctype": DIMENSION, "status_name": status}).insert(
                ignore_permissions=True
            )


def _ensure_gmp_flag_fields():
    fields = {
        "Item": [
            dict(
                fieldname="custom_is_gmp",
                label="Is GMP Item",
                fieldtype="Check",
                read_only=1,
                in_standard_filter=1,
                description="Auto-set from Medo Settings GMP item groups. Drives inventory-status tracking.",
                insert_after="item_group",
            )
        ],
    }
    for dt in GMP_FLAG_DOCTYPES:
        fields[dt] = [
            dict(
                fieldname="custom_is_gmp",
                label="Is GMP Item",
                fieldtype="Check",
                read_only=1,
                fetch_from="item_code.custom_is_gmp",
                insert_after="item_code",
                hidden=1,
            )
        ]
    create_custom_fields(fields, ignore_validate=True)


def _backfill_gmp_flag():
    from medo_compliance.controller.purchase_order import _gmp_item_groups

    gmp_groups = _gmp_item_groups()
    if not gmp_groups:
        return
    # Set the flag in bulk by item group (fast, no per-doc hooks needed here).
    frappe.db.sql(
        "update `tabItem` set custom_is_gmp = if(item_group in %(g)s, 1, 0)",
        {"g": tuple(gmp_groups) if len(gmp_groups) > 1 else (next(iter(gmp_groups)), "")},
    )


def _rebuild_dimension():
    if frappe.db.exists("Inventory Dimension", DIMENSION):
        existing = frappe.get_doc("Inventory Dimension", DIMENSION)
        if (
            existing.reference_document == DIMENSION
            and existing.apply_to_all_doctypes
            and existing.mandatory_depends_on == "doc.custom_is_gmp"
        ):
            return  # already correctly configured
        frappe.delete_doc("Inventory Dimension", DIMENSION, force=1)

    for name in frappe.get_all(
        "Custom Field", filters={"fieldname": ["in", GENERATED_FIELDS]}, pluck="name"
    ):
        frappe.delete_doc("Custom Field", name, force=1)

    dimension = frappe.new_doc("Inventory Dimension")
    dimension.dimension_name = DIMENSION
    dimension.reference_document = DIMENSION
    dimension.source_fieldname = "inventory_status"
    dimension.target_fieldname = "inventory_status"
    dimension.apply_to_all_doctypes = 1
    dimension.validate_negative_stock = 1
    dimension.reqd = 0
    dimension.mandatory_depends_on = "doc.custom_is_gmp"
    dimension.insert(ignore_permissions=True)
