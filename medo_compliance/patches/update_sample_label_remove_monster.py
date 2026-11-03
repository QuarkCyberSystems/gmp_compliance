import frappe


def execute():
    """FAL feedback 24-09-2026 #5: Sample Label (FAL) -- drop "MONSTER" ("sample") from the
    header and remove the "MONSTER x van y" container-count row. Updates ONLY the sample
    format. Labels render from their ledger snapshot, so reprints use the new layout."""
    from medo_compliance.patches.update_fal_label_print_formats import (
        SAMPLE_LABEL_HTML,
        SAMPLE_LABEL_NAME,
        _create_or_update,
        _link,
    )

    if not frappe.db.exists("DocType", "Label Print Ledger"):
        return
    _create_or_update(SAMPLE_LABEL_NAME, SAMPLE_LABEL_HTML)
    _link("Sample", SAMPLE_LABEL_NAME)
