import frappe

# Seed the Label Type master with the types observed in the AS-IS Priority label log
# (PI-WEIGHT, PI-CHEST, GRV-CRATE) plus the produced-product label types from the Work
# Orders minutes. New types can be added later as data (no code change). Idempotent.
LABEL_TYPES = [
    ("Weighing", "Dispensing/weighing label printed per weighed material (AS-IS: PI-WEIGHT)."),
    ("Chest", "Chest / stainless-steel drum label (AS-IS: PI-CHEST)."),
    ("Receipt Crate", "Goods-receipt container/crate label (AS-IS: GRV-CRATE)."),
    ("Intermediate", "Intermediate product label, per container (Work Orders spec)."),
    ("Shipping", "Shipping label, per container (Work Orders spec)."),
    ("Sample", "QC sample container label (Work Orders spec)."),
    ("Batch Release", "Batch release status label."),
]


def execute():
    for name, desc in LABEL_TYPES:
        if frappe.db.exists("Label Type", name):
            continue
        frappe.get_doc({
            "doctype": "Label Type",
            "label_type_name": name,
            "description": desc,
        }).insert(ignore_permissions=True)
