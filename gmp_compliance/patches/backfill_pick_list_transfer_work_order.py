import frappe


def execute():
    """Pick-list staging transfers (dispensing move 1) were created without the Work Order link.
    Copy it from the Pick List onto those Material Transfers (FAL request 15-10-2026). Traceability
    only: WO roll-ups count Material Transfer for Manufacture / Manufacture entries, not these."""
    rows = frappe.db.sql(
        """
        select se.name, pl.work_order
        from `tabStock Entry` se join `tabPick List` pl on pl.name = se.pick_list
        where se.purpose = 'Material Transfer' and ifnull(se.work_order, '') = ''
          and ifnull(pl.work_order, '') != ''
        """,
        as_dict=True,
    )
    for r in rows:
        frappe.db.set_value("Stock Entry", r.name, "work_order", r.work_order, update_modified=False)
