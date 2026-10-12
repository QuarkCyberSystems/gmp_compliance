import frappe


def execute():
    """FAL request 12-10-2026: the Shipping Label prints the customer's purchase order number
    (Sales Order.po_no) as "PURCHASE ORDER No." instead of our Sales Order number. Re-applies
    only the shipping format."""
    from medo_compliance.patches import update_fal_label_print_formats as fal

    if not frappe.db.exists("DocType", "Label Print Ledger"):
        return
    fal._create_or_update(fal.SHIPPING_LABEL_NAME, fal.SHIPPING_LABEL_HTML)
