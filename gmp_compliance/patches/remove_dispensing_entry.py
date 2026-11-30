import frappe


def execute():
    """Retire the Dispensing Entry doctype.

    Dispensing now follows the standard ERPNext flow: completing weighing at the Job Card
    weighing station posts a 'Material Transfer for Manufacture' Stock Entry with the actual
    weighed quantities and dispensed batches. The Dispensing Entry doctype (and its records),
    plus the now-unused Work Order Item link field, are therefore removed."""
    # Drop the now-unused link field on Work Order Item (delete_doc also drops the column).
    cf = "Work Order Item-custom_dispensing_entry"
    if frappe.db.exists("Custom Field", cf):
        frappe.delete_doc("Custom Field", cf, ignore_missing=True)

    # Drop the doctype together with its table and any existing records.
    if frappe.db.exists("DocType", "Dispensing Entry"):
        frappe.delete_doc("DocType", "Dispensing Entry", force=True, ignore_missing=True)

    frappe.clear_cache()
