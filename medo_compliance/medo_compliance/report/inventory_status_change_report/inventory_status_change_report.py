# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt
"""Audit log of inventory status changes (FAL Release-of-Batches spec): each row is a
From -> To status move recorded on a submitted Inventory Status Change, with lot, qty,
dates, warehouse, remarks and the e-signature. Complements the current-balance report."""

import frappe
from frappe import _
from frappe.utils import flt

# child column -> target status
STATUS_COLUMNS = {
    "quarantine": "Quarantine",
    "released": "Released",
    "blocked": "Blocked",
    "rejected": "Rejected",
    "conditional_released": "Conditional Released",
}


def execute(filters=None):
    return get_columns(), get_data(filters or {})


def get_columns():
    return [
        {"label": _("Date"), "fieldname": "transaction_date", "fieldtype": "Date", "width": 95},
        {"label": _("Status Change"), "fieldname": "isc", "fieldtype": "Link", "options": "Inventory Status Change", "width": 130},
        {"label": _("Item"), "fieldname": "item", "fieldtype": "Link", "options": "Item", "width": 110},
        {"label": _("Description"), "fieldname": "item_name", "fieldtype": "Data", "width": 170},
        {"label": _("Item Group"), "fieldname": "item_group", "fieldtype": "Link", "options": "Item Group", "width": 120},
        {"label": _("Lot No."), "fieldname": "batch_no", "fieldtype": "Link", "options": "Batch", "width": 130},
        {"label": _("Vendor Lot"), "fieldname": "vendor_lot_number", "fieldtype": "Data", "width": 110},
        {"label": _("From"), "fieldname": "from_status", "fieldtype": "Data", "width": 110},
        {"label": _("To"), "fieldname": "to_status", "fieldtype": "Data", "width": 130},
        {"label": _("Qty"), "fieldname": "qty", "fieldtype": "Float", "width": 90, "precision": 3},
        {"label": _("UoM"), "fieldname": "uom", "fieldtype": "Data", "width": 70},
        # FAL Release-of-Batches spec: show the moved qty also in containers (container size from ASL).
        {"label": _("Qty (Containers)"), "fieldname": "qty_containers", "fieldtype": "Int", "width": 110},
        {"label": _("Warehouse"), "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 150},
        {"label": _("Manuf. Date"), "fieldname": "manufacturing_date", "fieldtype": "Date", "width": 95},
        {"label": _("Retest Date"), "fieldname": "retesting_date", "fieldtype": "Date", "width": 95},
        {"label": _("Expiry Date"), "fieldname": "expiry_date", "fieldtype": "Date", "width": 95},
        {"label": _("Remarks"), "fieldname": "remarks", "fieldtype": "Small Text", "width": 200},
        {"label": _("Signed By"), "fieldname": "full_name", "fieldtype": "Data", "width": 130},
        {"label": _("Signed At"), "fieldname": "signature_timestamp", "fieldtype": "Datetime", "width": 150},
    ]


def get_data(filters):
    pf = {"docstatus": 1}
    if filters.get("from_date") and filters.get("to_date"):
        pf["transaction_date"] = ["between", [filters["from_date"], filters["to_date"]]]
    elif filters.get("from_date"):
        pf["transaction_date"] = [">=", filters["from_date"]]
    elif filters.get("to_date"):
        pf["transaction_date"] = ["<=", filters["to_date"]]
    if filters.get("item_code"):
        pf["item"] = filters["item_code"]
    if filters.get("item_group"):
        pf["item_group"] = filters["item_group"]
    if filters.get("batch_no"):
        pf["batch_no"] = filters["batch_no"]

    parents = frappe.get_all(
        "Inventory Status Change", filters=pf,
        fields=["name", "transaction_date", "batch_no", "item", "item_group", "vendor_lot_number",
                "manufacturing_date", "retesting_date", "expiry_date", "remarks",
                "full_name", "signature_timestamp"],
    )
    if not parents:
        return []
    pmap = {p.name: p for p in parents}
    item_names = {i.name: i.item_name for i in frappe.get_all(
        "Item", filters={"name": ["in", list({p.item for p in parents if p.item}) or [""]]},
        fields=["name", "item_name"])}

    children = frappe.get_all(
        "Inventory Status Table", filters={"parent": ["in", list(pmap)]},
        fields=["parent", "warehouse", "current_status", "uom",
                "quarantine", "released", "blocked", "rejected", "conditional_released"],
    )

    want_to = filters.get("to_status")
    want_from = filters.get("from_status")
    want_wh = filters.get("warehouse")

    # Container size (from the ASL) is per (item, batch) -- cache so we resolve each once.
    from medo_compliance.controller.inventory_status import asl_container_size
    import math
    size_cache = {}

    def qty_in_containers(item, batch, qty):
        key = (item, batch)
        if key not in size_cache:
            size_cache[key] = asl_container_size(item, batch)
        size = size_cache[key]
        return int(math.ceil(flt(qty) / size)) if size > 0 and flt(qty) > 0 else None

    rows = []
    for ch in children:
        if want_wh and ch.warehouse != want_wh:
            continue
        if want_from and (ch.current_status or "") != want_from:
            continue
        p = pmap[ch.parent]
        for col, to_status in STATUS_COLUMNS.items():
            qty = flt(ch.get(col))
            if qty <= 0 or to_status == (ch.current_status or ""):
                continue
            if want_to and to_status != want_to:
                continue
            rows.append({
                "transaction_date": p.transaction_date, "isc": p.name,
                "item": p.item, "item_name": item_names.get(p.item), "item_group": p.item_group,
                "batch_no": p.batch_no, "vendor_lot_number": p.vendor_lot_number,
                "from_status": ch.current_status or "Unclassified", "to_status": to_status,
                "qty": qty, "uom": ch.uom,
                "qty_containers": qty_in_containers(p.item, p.batch_no, qty),
                "warehouse": ch.warehouse,
                "manufacturing_date": p.manufacturing_date, "retesting_date": p.retesting_date,
                "expiry_date": p.expiry_date, "remarks": p.remarks,
                "full_name": p.full_name, "signature_timestamp": p.signature_timestamp,
            })
    rows.sort(key=lambda r: (str(r["transaction_date"]), r["isc"]), reverse=True)
    return rows
