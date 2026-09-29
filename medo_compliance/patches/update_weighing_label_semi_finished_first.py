import frappe


def execute():
    """FAL feedback 24-09-2026 #8: re-ordered Weighing Label (FAL) -- semi-finished product
    first, then the raw material, then the weighed quantity. Updates ONLY the weighing
    format (re-running update_fal_label_print_formats would also reset the other label
    formats). Labels are rendered from their ledger snapshot, so existing weighing labels
    reprint in the new layout too."""
    from medo_compliance.patches.update_fal_label_print_formats import (
        WEIGHING_LABEL_HTML,
        WEIGHING_LABEL_NAME,
        _create_or_update,
        _link,
    )

    if not frappe.db.exists("DocType", "Label Print Ledger"):
        return
    _create_or_update(WEIGHING_LABEL_NAME, WEIGHING_LABEL_HTML)
    _link("Weighing", WEIGHING_LABEL_NAME)
