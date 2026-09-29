# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt
"""Current inventory-status balances per item / batch / warehouse / status, read from the
native stock ledger (Inventory Status dimension) — the cross-batch view that replaced the
retired Batch Status Balance list. Resolves both direct-batch and bundle-based SLEs."""

import frappe
from frappe import _

BASE = """
    select item_code, batch, warehouse, status, sum(q) as qty from (
        select sle.item_code, nullif(sle.batch_no,'') as batch, sle.warehouse,
               coalesce(nullif(sle.inventory_status,''),'Unclassified') as status, sle.actual_qty as q
        from `tabStock Ledger Entry` sle
        where sle.is_cancelled = 0 and sle.serial_and_batch_bundle is null
        union all
        select sle.item_code, nullif(sbe.batch_no,'') as batch, sle.warehouse,
               coalesce(nullif(sle.inventory_status,''),'Unclassified') as status, sbe.qty as q
        from `tabStock Ledger Entry` sle
        join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
        where sle.is_cancelled = 0
    ) t
    {where}
    group by item_code, batch, warehouse, status
    having abs(sum(q)) > 0.0001
    order by item_code, batch, warehouse, status
"""


def execute(filters=None):
    return get_columns(), get_data(filters or {})


def get_columns():
    return [
        {"label": _("Item"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 140},
        {"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 200},
        {"label": _("Batch"), "fieldname": "batch", "fieldtype": "Link", "options": "Batch", "width": 150},
        {"label": _("Warehouse"), "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 160},
        {"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 130},
        {"label": _("Qty"), "fieldname": "qty", "fieldtype": "Float", "width": 100, "precision": 3},
        {"label": _("UoM"), "fieldname": "uom", "fieldtype": "Data", "width": 80},
    ]


def get_data(filters):
    from medo_compliance.controller.inventory_status import gmp_item_groups

    conditions, params = [], {}
    for field, col in (("item_code", "t.item_code"), ("warehouse", "t.warehouse"),
                       ("status", "t.status"), ("batch_no", "t.batch")):
        if filters.get(field):
            conditions.append(f"{col} = %({field})s")
            params[field] = filters[field]

    # item-group / GMP-only restriction via an item-code set
    groups = [filters["item_group"]] if filters.get("item_group") else None
    if filters.get("gmp_only"):
        gmp = list(gmp_item_groups())
        groups = [g for g in groups if g in gmp] if groups else gmp
    if groups is not None:
        items = frappe.get_all("Item", filters={"item_group": ["in", groups or [""]]}, pluck="name")
        if not items:
            return []
        conditions.append("t.item_code in %(items)s")
        params["items"] = items

    where = ("where " + " and ".join(conditions)) if conditions else ""
    rows = frappe.db.sql(BASE.format(where=where), params, as_dict=True)

    item_codes = list({r.item_code for r in rows})
    meta = {i.name: i for i in frappe.get_all(
        "Item", filters={"name": ["in", item_codes or [""]]}, fields=["name", "item_name", "stock_uom"])}
    for r in rows:
        info = meta.get(r.item_code)
        r["item_name"] = info.item_name if info else None
        r["uom"] = info.stock_uom if info else None
    return rows
