"""Phase 5 Step 1 — classify existing GMP stock in the stock ledger.

Legacy GMP stock sits in the ledger as inventory_status = NULL ("Unclassified"); the intended
status split lives in the legacy `Batch Status Balance`. This patch classifies the actual on-hand
(NULL) stock per (batch, warehouse) according to the Batch Status Balance desired split, by emitting
ONE system reclassification Stock Entry per batch (Material Transfer, same warehouse, NULL ->
to_inventory_status). Real stock wins: we only move what the NULL bucket actually holds; mismatches
are logged. Leftover on-hand with no desired status defaults to Quarantine (Decision A).

Use run(dry_run=True) to preview without changing data; execute() runs it live (idempotent: a batch
already fully classified has no NULL bucket left, so it is skipped on re-run).
"""

import frappe
from frappe.utils import flt

DEFAULT_LEFTOVER_STATUS = "Quarantine"


def execute():
    summary = run(dry_run=False)
    frappe.log_error(message=frappe.as_json(summary), title="Phase5 BSB->ledger migration")


def _ledger_balances(batch_no):
    """{warehouse: {status_or_None: qty}} from the SLE dimension (direct + bundle)."""
    rows = frappe.db.sql(
        """
        select warehouse, inv_status, sum(qty) qty from (
            select sle.warehouse warehouse, sle.inventory_status inv_status, sle.actual_qty qty
            from `tabStock Ledger Entry` sle
            where sle.batch_no=%(b)s and sle.is_cancelled=0
            union all
            select sle.warehouse warehouse, sle.inventory_status inv_status, sbe.qty qty
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
            where sbe.batch_no=%(b)s and sle.is_cancelled=0 and (sle.batch_no is null or sle.batch_no='')
        ) t
        group by warehouse, inv_status
        """,
        {"b": batch_no},
        as_dict=True,
    )
    out = {}
    for r in rows:
        out.setdefault(r.warehouse, {})[r.inv_status or None] = flt(r.qty)
    return out


def _desired(batch_no):
    """{warehouse: {status: qty}} from the legacy Batch Status Balance."""
    rows = frappe.db.sql(
        """select warehouse, status, sum(qty) qty from `tabBatch Status Balance`
           where batch_no=%(b)s and qty>0 group by warehouse, status""",
        {"b": batch_no},
        as_dict=True,
    )
    out = {}
    for r in rows:
        out.setdefault(r.warehouse, {})[r.status] = flt(r.qty)
    return out


def run(dry_run=True):
    # Serial-tracked items need serial numbers in the bundle (not just a batch); they are
    # skipped here and logged for separate handling.
    gmp_items = frappe.get_all("Item", filters={"custom_is_gmp": 1, "has_serial_no": 0}, pluck="name")
    serial_items = frappe.get_all("Item", filters={"custom_is_gmp": 1, "has_serial_no": 1}, pluck="name")
    if not gmp_items:
        return {"batches": 0, "note": "no batch-only GMP items"}

    batches = frappe.get_all("Batch", filters={"item": ["in", gmp_items], "disabled": 0}, pluck="name")
    log = {"dry_run": dry_run, "classified": [], "shortfalls": [], "leftovers": [],
           "stock_entries": [], "skipped_serial_items": serial_items, "errors": []}

    for batch_no in batches:
        ledger = _ledger_balances(batch_no)
        desired = _desired(batch_no)
        warehouses = set(ledger) | set(desired)
        moves = []  # (warehouse, to_status, qty)
        batch_log = {"classified": [], "shortfalls": [], "leftovers": []}

        for wh in warehouses:
            remaining = flt(ledger.get(wh, {}).get(None))  # unclassified on-hand here
            want = dict(desired.get(wh, {}))
            # apply desired statuses (deterministic order), capped at available NULL stock
            for status in ["Released", "Conditional Released", "Quarantine", "Blocked", "Rejected"]:
                qty = flt(want.get(status))
                if qty <= 0:
                    continue
                move = min(qty, remaining)
                if move > 0.0001:
                    moves.append((wh, status, move))
                    batch_log["classified"].append({"batch": batch_no, "warehouse": wh, "status": status, "qty": move})
                    remaining -= move
                if qty - move > 0.0001:
                    batch_log["shortfalls"].append({"batch": batch_no, "warehouse": wh, "status": status,
                                              "desired": qty, "classified": move, "shortfall": qty - move})
            # leftover on-hand with no (remaining) desired status -> Quarantine
            if remaining > 0.0001:
                moves.append((wh, DEFAULT_LEFTOVER_STATUS, remaining))
                batch_log["leftovers"].append({"batch": batch_no, "warehouse": wh, "qty": remaining,
                                         "classified_as": DEFAULT_LEFTOVER_STATUS})

        if not moves:
            continue

        if dry_run:
            log["classified"] += batch_log["classified"]
            log["shortfalls"] += batch_log["shortfalls"]
            log["leftovers"] += batch_log["leftovers"]
            continue

        # Per-batch atomicity: a batch that can't be migrated (disabled/EOL item, etc.)
        # is logged and skipped without aborting the whole migration.
        try:
            se_name = _emit_stock_entry(batch_no, moves)
            frappe.db.commit()
            log["stock_entries"].append({"batch": batch_no, "stock_entry": se_name, "rows": len(moves)})
            log["classified"] += batch_log["classified"]
            log["shortfalls"] += batch_log["shortfalls"]
            log["leftovers"] += batch_log["leftovers"]
        except Exception as e:
            frappe.db.rollback()
            log["errors"].append({"batch": batch_no, "error": str(e)[:200]})

    log["summary"] = {
        "gmp_batches": len(batches),
        "classify_rows": len(log["classified"]),
        "leftover_rows": len(log["leftovers"]),
        "shortfall_rows": len(log["shortfalls"]),
        "stock_entries": len(log["stock_entries"]),
        "errors": len(log["errors"]),
        "skipped_serial_items": len(serial_items),
    }
    return log


def classify_remaining_to_quarantine(dry_run=True):
    """UAT bulk pass: classify ALL still-unclassified GMP on-hand stock to Quarantine.
    Handles non-batch, batch-tracked, and serial-tracked items. Stock that cannot be
    reclassified (batch-tracked stock not linked to any batch — corrupt opening data) is
    reported as unreachable and left Unclassified. Run after the BSB-based migration."""
    items = frappe.get_all(
        "Item", filters={"custom_is_gmp": 1, "disabled": 0},
        fields=["name", "has_batch_no", "has_serial_no", "stock_uom"],
    )
    log = {"dry_run": dry_run, "classified_qty": 0.0, "stock_entries": [],
           "unreachable": [], "errors": [], "skipped_serial": []}

    for it in items:
        if it.has_serial_no:
            # serial-tracked junk items (often thousands of serials) — skip + log
            log["skipped_serial"].append(it.name)
            continue
        rows = _quarantine_rows_for_item(it)
        reachable = [r for r in rows if not r.get("_unreachable")]
        for r in rows:
            if r.get("_unreachable"):
                log["unreachable"].append({"item": it.name, "warehouse": r["s_warehouse"], "qty": r["qty"]})
        if not reachable:
            continue
        if dry_run:
            log["classified_qty"] += sum(r["qty"] for r in reachable)
            continue
        try:
            company = frappe.db.get_value("Warehouse", reachable[0]["s_warehouse"], "company") \
                or frappe.defaults.get_global_default("company")
            se = frappe.new_doc("Stock Entry")
            se.stock_entry_type = "Material Transfer"
            se.purpose = "Material Transfer"
            se.company = company
            for r in reachable:
                r.pop("_unreachable", None)
                se.append("items", r)
            se.flags.from_inventory_status_change = True
            se.insert(ignore_permissions=True)
            se.submit()
            frappe.db.commit()
            log["classified_qty"] += sum(r["qty"] for r in reachable)
            log["stock_entries"].append({"item": it.name, "stock_entry": se.name, "rows": len(reachable)})
        except Exception as e:
            frappe.db.rollback()
            log["errors"].append({"item": it.name, "error": str(e)[:200]})

    log["summary"] = {
        "items": len(items), "classified_qty": round(log["classified_qty"], 2),
        "stock_entries": len(log["stock_entries"]), "unreachable_rows": len(log["unreachable"]),
        "unreachable_qty": round(sum(u["qty"] for u in log["unreachable"]), 2),
        "errors": len(log["errors"]),
    }
    return log


def _quarantine_rows_for_item(it):
    """Build reclassification rows (NULL -> Quarantine) for an item's unclassified on-hand."""
    rows = []
    if it.has_serial_no:
        # per warehouse, gather in-stock serials for this item
        whs = frappe.db.sql(
            """select distinct warehouse from `tabSerial No` where item_code=%s and warehouse is not null""",
            it.name, pluck=True,
        )
        for wh in whs:
            serials = frappe.get_all("Serial No", filters={"item_code": it.name, "warehouse": wh}, pluck="name")
            if not serials:
                continue
            rows.append({"item_code": it.name, "qty": len(serials), "s_warehouse": wh, "t_warehouse": wh,
                         "use_serial_batch_fields": 1, "serial_no": "\n".join(serials),
                         "inventory_status": None, "to_inventory_status": "Quarantine"})
        return rows

    if it.has_batch_no:
        # per (warehouse, batch) unclassified on-hand; batch=NULL => unreachable (unlinked stock)
        bal = frappe.db.sql(
            """select warehouse, batch, sum(q) qty from (
                 select sle.warehouse warehouse, sle.batch_no batch, sle.actual_qty q
                 from `tabStock Ledger Entry` sle
                 where sle.item_code=%(i)s and sle.is_cancelled=0
                   and (sle.inventory_status is null or sle.inventory_status='') and sle.batch_no is not null and sle.batch_no!=''
                 union all
                 select sle.warehouse warehouse, sbe.batch_no batch, sbe.qty q
                 from `tabStock Ledger Entry` sle
                 join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
                 where sle.item_code=%(i)s and sle.is_cancelled=0
                   and (sle.inventory_status is null or sle.inventory_status='') and (sle.batch_no is null or sle.batch_no='')
               ) t group by warehouse, batch having sum(q) > 0.0001""",
            {"i": it.name}, as_dict=True,
        )
        for r in bal:
            row = {"item_code": it.name, "qty": flt(r.qty), "s_warehouse": r.warehouse, "t_warehouse": r.warehouse,
                   "uom": it.stock_uom, "conversion_factor": 1,
                   "inventory_status": None, "to_inventory_status": "Quarantine"}
            if r.batch:
                row.update({"use_serial_batch_fields": 1, "batch_no": r.batch})
            else:
                row["_unreachable"] = True  # stock not linked to any batch
            rows.append(row)
        return rows

    # non-batch, non-serial item: per-warehouse unclassified on-hand
    bal = frappe.db.sql(
        """select warehouse, sum(actual_qty) qty from `tabStock Ledger Entry`
           where item_code=%s and is_cancelled=0 and (inventory_status is null or inventory_status='')
           group by warehouse having sum(actual_qty) > 0.0001""",
        it.name, as_dict=True,
    )
    for r in bal:
        rows.append({"item_code": it.name, "qty": flt(r.qty), "s_warehouse": r.warehouse, "t_warehouse": r.warehouse,
                     "uom": it.stock_uom, "conversion_factor": 1,
                     "inventory_status": None, "to_inventory_status": "Quarantine"})
    return rows


def _emit_stock_entry(batch_no, moves):
    item = frappe.db.get_value("Batch", batch_no, "item")
    rows = [{
        "item_code": item, "qty": qty,
        "s_warehouse": wh, "t_warehouse": wh,
        "use_serial_batch_fields": 1, "batch_no": batch_no,
        "inventory_status": None,            # from = Unclassified
        "to_inventory_status": to_status,    # to = classified status
    } for (wh, to_status, qty) in moves]

    company = frappe.db.get_value("Warehouse", rows[0]["s_warehouse"], "company") \
        or frappe.defaults.get_global_default("company")
    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Transfer"
    se.purpose = "Material Transfer"
    se.company = company
    se.set("items", rows)
    se.flags.from_inventory_status_change = True  # opening classification; skip guard/defaulting
    se.insert(ignore_permissions=True)
    se.submit()
    return se.name
