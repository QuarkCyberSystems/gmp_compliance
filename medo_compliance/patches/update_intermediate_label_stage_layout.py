import frappe


def execute():
    """FAL feedback 24-09-2026 #4 (different layout per production stage): the Intermediate
    Label (FAL) now takes the printed stage text and the container-line rules from the stage's
    settings in Medo Settings > Production Stages. Overwrites the format's HTML (the create
    patch only inserts when missing) and seeds the settings for the stages configured today,
    per the WO minutes mockups: blend = MENGSEL VOOR TABLETTEREN without a container line,
    cores = KERNEN with the full container line. Only fills empty label texts."""
    from medo_compliance.patches.create_intermediate_label_print_format import (
        INTERMEDIATE_LABEL_HTML,
        PRINT_FORMAT_NAME,
    )

    frappe.reload_doc("medo_compliance", "doctype", "production_stage")
    if frappe.db.exists("Print Format", PRINT_FORMAT_NAME):
        frappe.db.set_value("Print Format", PRINT_FORMAT_NAME, "html", INTERMEDIATE_LABEL_HTML)

    seed = {
        "Mixing": ("MENGSEL VOOR TABLETTEREN", 0, 0),
        "Tableting": ("KERNEN", 1, 1),
    }
    for row in frappe.get_all(
        "Production Stage",
        filters={"parent": "Medo Settings"},
        fields=["name", "stage_name", "label_text"],
    ):
        if row.stage_name in seed and not row.label_text:
            label, line, qty = seed[row.stage_name]
            frappe.db.set_value(
                "Production Stage", row.name,
                {"label_text": label, "print_container_line": line, "print_container_qty": qty},
                update_modified=False,
            )
