# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt
"""Weighing / dispensing report — the standalone, filterable view of what was weighed for
production. Weighing runs through the dispensing queue + weighing station (no Job Cards / time
sheets), so the record is the per-batch **Material Transfer for Manufacture** Stock Entries: one
row per dispensed batch, with the material's required qty + BOM dispensing tolerance and the
in/out-of-tolerance result. Filter by Work Order, posting date range, company, and/or material."""

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
    filters = frappe._dict(filters or {})
    return get_columns(), get_data(filters)


def get_columns():
    return [
        {"label": _("Work Order"), "fieldname": "work_order", "fieldtype": "Link", "options": "Work Order", "width": 130},
        {"label": _("Product"), "fieldname": "production_item", "fieldtype": "Link", "options": "Item", "width": 110},
        {"label": _("Product Name"), "fieldname": "product_name", "fieldtype": "Data", "width": 170},
        {"label": _("FG Batch"), "fieldname": "fg_batch", "fieldtype": "Data", "width": 100},
        {"label": _("Material"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 110},
        {"label": _("Material Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 160},
        {"label": _("Dispensed Batch"), "fieldname": "batch_no", "fieldtype": "Link", "options": "Batch", "width": 130},
        {"label": _("Dispensed Qty"), "fieldname": "dispensed_qty", "fieldtype": "Float", "width": 115, "precision": 3},
        {"label": _("Required"), "fieldname": "required_qty", "fieldtype": "Float", "width": 100, "precision": 3},
        {"label": _("Total Dispensed"), "fieldname": "total_dispensed", "fieldtype": "Float", "width": 125, "precision": 3},
        {"label": _("Tol %"), "fieldname": "tolerance", "fieldtype": "Float", "width": 70, "precision": 2},
        {"label": _("Result"), "fieldname": "result", "fieldtype": "Data", "width": 140},
        {"label": _("Operator"), "fieldname": "operator", "fieldtype": "Data", "width": 130},
        {"label": _("Posted On"), "fieldname": "posted_on", "fieldtype": "Data", "width": 150},
        {"label": _("Stock Entry"), "fieldname": "stock_entry", "fieldtype": "Link", "options": "Stock Entry", "width": 150},
    ]


def get_data(filters):
    conditions = [
        "se.docstatus = 1",
        "se.purpose = 'Material Transfer for Manufacture'",
        "se.work_order is not null", "se.work_order != ''",
    ]
    params = {}
    if filters.get("work_order"):
        conditions.append("se.work_order = %(work_order)s"); params["work_order"] = filters.work_order
    if filters.get("company"):
        conditions.append("se.company = %(company)s"); params["company"] = filters.company
    if filters.get("from_date"):
        conditions.append("se.posting_date >= %(from_date)s"); params["from_date"] = filters.from_date
    if filters.get("to_date"):
        conditions.append("se.posting_date <= %(to_date)s"); params["to_date"] = filters.to_date
    if filters.get("item_code"):
        conditions.append("sed.item_code = %(item_code)s"); params["item_code"] = filters.item_code

    rows = frappe.db.sql(
        f"""
        select se.name as stock_entry, se.work_order, se.posting_date, se.posting_time, se.owner,
               sed.item_code, sed.item_name, sed.qty, sed.batch_no
        from `tabStock Entry` se
        join `tabStock Entry Detail` sed on sed.parent = se.name
        where {" and ".join(conditions)}
        order by se.work_order, sed.item_code, se.posting_date, se.posting_time
        """,
        params, as_dict=True,
    )
    if not rows:
        return []

    wos = list({r.work_order for r in rows})
    wo_info = {w.name: w for w in frappe.get_all(
        "Work Order", filters={"name": ["in", wos]},
        fields=["name", "production_item", "item_name", "custom_assigned_batch", "bom_no"])}

    # Required qty per (work order, material) -- summed across the WO's rows (factorizing/split lines).
    required = {}
    for wi in frappe.get_all("Work Order Item", filters={"parent": ["in", wos]},
                             fields=["parent", "item_code", "required_qty"]):
        required[(wi.parent, wi.item_code)] = required.get((wi.parent, wi.item_code), 0.0) + flt(wi.required_qty)

    # Dispensing tolerance % per (BOM, material).
    boms = list({w.bom_no for w in wo_info.values() if w.bom_no})
    tol = {}
    if boms:
        for bi in frappe.get_all(
            "BOM Item",
            filters={"parent": ["in", boms], "custom_dispensing_toleranc": [">", 0]},
            fields=["parent", "item_code", "custom_dispensing_toleranc"],
        ):
            tol[(bi.parent, bi.item_code)] = flt(bi.custom_dispensing_toleranc)

    # Total dispensed per (work order, material) -- sums the batch passes so the result is material-level.
    total = {}
    for r in rows:
        total[(r.work_order, r.item_code)] = total.get((r.work_order, r.item_code), 0.0) + flt(r.qty)

    op_cache = {}

    def op_name(user):
        if user not in op_cache:
            op_cache[user] = frappe.db.get_value("User", user, "full_name") or user
        return op_cache[user]

    data = []
    for r in rows:
        info = wo_info.get(r.work_order) or frappe._dict()
        t = flt(tol.get((info.get("bom_no"), r.item_code), 1.0))
        req = flt(required.get((r.work_order, r.item_code), 0.0))
        tot = flt(total.get((r.work_order, r.item_code), 0.0))
        lo, hi = req * (1 - t / 100.0), req * (1 + t / 100.0)
        if tot <= 0:
            result = _("Not weighed")
        elif req and lo - 1e-6 <= tot <= hi + 1e-6:
            result = _("✓ In tolerance")
        else:
            result = _("⚠ Out of tolerance")
        data.append({
            "work_order": r.work_order,
            "production_item": info.get("production_item"),
            "product_name": info.get("item_name"),
            "fg_batch": info.get("custom_assigned_batch"),
            "item_code": r.item_code,
            "item_name": r.item_name,
            "batch_no": r.batch_no,
            "dispensed_qty": flt(r.qty),
            "required_qty": req,
            "total_dispensed": tot,
            "tolerance": t,
            "result": result,
            "operator": op_name(r.owner),
            "posted_on": f"{r.posting_date} {str(r.posting_time)[:8]}",
            "stock_entry": r.stock_entry,
        })
    return data
