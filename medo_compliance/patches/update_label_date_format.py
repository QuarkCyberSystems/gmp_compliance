import frappe


def execute():
    """FAL decision 05-10-2026: every label prints dates as DD/MM/YYYY and date-times as
    'DD/MM/YYYY HH:MM TZ' (e.g. 25/09/2026 14:57 EEST), not the '23 OKT 2024 14:40' style.
    Re-applies the Weighing, Shipping and Intermediate label formats (the Container and Sample
    labels already used it). Labels render from their ledger snapshot, so reprints follow."""
    from medo_compliance.patches import update_fal_label_print_formats as fal
    from medo_compliance.patches import create_intermediate_label_print_format as inter

    if not frappe.db.exists("DocType", "Label Print Ledger"):
        return
    fal._create_or_update(fal.WEIGHING_LABEL_NAME, fal.WEIGHING_LABEL_HTML)
    fal._create_or_update(fal.SHIPPING_LABEL_NAME, fal.SHIPPING_LABEL_HTML)
    if frappe.db.exists("Print Format", inter.PRINT_FORMAT_NAME):
        frappe.db.set_value("Print Format", inter.PRINT_FORMAT_NAME, "html", inter.INTERMEDIATE_LABEL_HTML)
