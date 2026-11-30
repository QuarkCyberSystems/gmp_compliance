import frappe

# Seed the default Dispensing Route stages on Medo Settings (warehouses left blank for the
# admin to fill). Only runs if no route is configured yet, so it never overwrites edits.
DEFAULT_ROUTE = [
    {"step_order": 10, "stage_label": "Materials Airlock"},
    {"step_order": 20, "stage_label": "Weighing Staging", "is_remainder_target": 1},
    {"step_order": 30, "stage_label": "Weighing Room", "is_weighing_step": 1},
    {"step_order": 40, "stage_label": "Production Floor", "use_wo_wip_warehouse": 1},
]


def execute():
    if not frappe.db.exists("DocType", "Dispensing Route Step"):
        return
    settings = frappe.get_single("Medo Settings")
    if settings.get("dispensing_route"):
        return  # already configured
    for row in DEFAULT_ROUTE:
        settings.append("dispensing_route", row)
    settings.flags.ignore_mandatory = True  # don't trip on unrelated required settings fields
    settings.save(ignore_permissions=True)
