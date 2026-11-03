"""Per-WO reservation of material in the weighing room, via native Stock Reservation Entries.

The weighing room is a shared warehouse, so without attribution the Dispensing Queue can't tell
which Work Order a drum was moved for -- and a move for WO-A would wrongly flip WO-B and WO-C to
"Ready to Weigh" off the same stock. We fix that natively: when material is moved INTO the weighing
room for a WO we reserve the MOVED qty against that WO (voucher_type 'Work Order'), so ERPNext's own
available-to-reserve math keeps every other WO from claiming it. The queue then credits the weighing
side per-WO from these reservations.

Lifecycle (all three mechanics verified against this ERPNext build):
  move ②  -> reserve(work_order, item, batch, moved_qty)   -- a submitted SRE in the weighing room
  weigh ③ -> reduce(work_order, item, batch, weighed_qty)  -- raise delivered_qty
  return ④-> reduce(work_order, item, batch, returned_qty) -- raise delivered_qty
When delivered_qty reaches reserved_qty the SRE auto-moves to "Delivered" and frees nothing further.

Reserved qty is the MOVED qty (not the BOM requirement): reserving only the requirement would leave
the drum's excess unreserved and the shared pool would hand it straight to the next WO -- the very
bug this prevents. The excess returns to the shared staging pool when the WO returns its leftover.
"""

import frappe
from frappe.utils import flt


def _weighing_warehouse():
    from medo_compliance.controller.dispensing import weighing_stage_warehouse
    return weighing_stage_warehouse()


def _staging_warehouse():
    from medo_compliance.controller.dispensing import staging_stage_warehouse
    return staging_stage_warehouse()


def _batch_available_to_reserve(item_code, batch_no, warehouse):
    """Qty of (item, batch) in `warehouse` still free to reserve. `get_batch_qty` (via
    get_auto_batch_nos) ALREADY nets out active reservations, so it IS the available-to-reserve --
    don't subtract reservations again or you double-count. Call it directly (NOT through
    get_available_qty_to_reserve, whose batch path sends ignore_voucher_nos=[None] and returns 0)."""
    from erpnext.stock.doctype.batch.batch import get_batch_qty

    return flt(get_batch_qty(batch_no=batch_no, warehouse=warehouse, item_code=item_code))


def reserve_in_warehouse(work_order, item_code, batch_no, qty, warehouse, voucher_detail_no=None):
    """Reserve `qty` of (item, batch) in `warehouse` against `work_order` (one SRE per call).
    Caps at the batch's available-to-reserve so two reservations can't over-reserve. Returns the SRE
    name, or None when nothing could be reserved. The warehouse is explicit so the same mechanic
    serves both the weighing room (move ②) and staging (return ④ keeps the WO's claim)."""
    qty = flt(qty)
    if not (work_order and item_code and batch_no and warehouse and qty > 0):
        return None
    if not voucher_detail_no:
        voucher_detail_no = frappe.db.get_value(
            "Work Order Item", {"parent": work_order, "item_code": item_code}, "name"
        )
    if not voucher_detail_no:
        return None
    # Boundary rounding (see qty_precision): reservations are LEDGER-precision numbers, floored
    # so they never exceed availability. Raw 9dp values (e.g. required_qty-derived shorts) would
    # otherwise create sub-quantum sliver reservations that dangle forever and surface as
    # phantom "movable" rows. Below half a quantum there is nothing to reserve.
    from medo_compliance.controller.qty_precision import ledger_floor, qty_eps
    avail = flt(_batch_available_to_reserve(item_code, batch_no, warehouse))
    reserve = ledger_floor(min(qty, avail))
    if reserve < qty_eps():
        return None
    # A single Work Order line can be satisfied by SEVERAL batches (multi-batch dispensing) --
    # each batch is one SRE, but they all share this line's voucher_detail_no. ERPNext's guard is
    #   allowed = min(available_qty, voucher_qty - delivered - reserved_on_OTHER_SREs_of_this_line)
    # so voucher_qty must be the RUNNING total for the line (already-reserved + this reserve), not
    # just this batch's slice -- otherwise the 2nd batch's small voucher_qty minus the 1st batch's
    # larger reservation goes negative and the submit is rejected. Setting it to the cumulative makes
    # allowed collapse to min(available_qty, reserve), i.e. "reserve what was moved", the module's
    # intended behaviour, and it equally covers the weighing room's deliberate over-reserve of a drum.
    from erpnext.stock.doctype.stock_reservation_entry.stock_reservation_entry import (
        get_sre_reserved_qty_for_voucher_detail_no,
    )
    # v16 added item_code as the first argument.
    already = flt(get_sre_reserved_qty_for_voucher_detail_no(item_code, "Work Order", work_order, voucher_detail_no))
    sre = frappe.new_doc("Stock Reservation Entry")
    sre.update({
        "item_code": item_code, "warehouse": warehouse,
        "voucher_type": "Work Order", "voucher_no": work_order, "voucher_detail_no": voucher_detail_no,
        "stock_uom": frappe.db.get_value("Item", item_code, "stock_uom"),
        "company": frappe.db.get_value("Warehouse", warehouse, "company"),
        "voucher_qty": already + reserve, "available_qty": avail, "reserved_qty": reserve,
        "has_batch_no": 1, "reservation_based_on": "Serial and Batch",
    })
    sre.append("sb_entries", {"batch_no": batch_no, "qty": reserve, "warehouse": warehouse})
    sre.insert(ignore_permissions=True)
    sre.submit()
    return sre.name


def reserve_for_weighing(work_order, item_code, batch_no, qty, voucher_detail_no=None):
    """Reserve a moved drum in the weighing room against the WO (move ②)."""
    return reserve_in_warehouse(work_order, item_code, batch_no, qty, _weighing_warehouse(), voucher_detail_no)


def reserve_for_staging(work_order, item_code, batch_no, qty, voucher_detail_no=None):
    """Reserve returned material in staging against the WO (return ④ keeps the claim), so the
    stock stays earmarked for this WO in the shared staging area instead of rejoining the pool."""
    return reserve_in_warehouse(work_order, item_code, batch_no, qty, _staging_warehouse(), voucher_detail_no)


def reduce_reservation(work_order, item_code, batch_no, qty, warehouse):
    """Reduce the WO's reservation of (item, batch) in `warehouse` by `qty` -- used whenever the
    reserved stock leaves that warehouse: weighed (③), returned from the weighing room (④), or moved
    out of staging back to weighing (②, freeing the staging claim). Works exactly like a Sales
    Order's Delivery Note draws down its SRE.

    Bumps the PER-BATCH `Serial and Batch Entry.delivered_qty` (not just the SRE header), because
    ERPNext's batch availability nets `Sum(sb_entry.qty - sb_entry.delivered_qty)` -- so this is what
    actually frees the stock for movement AND keeps a clean delivered audit (the SRE is never
    cancelled; it just shows reserved 44 → delivered 44 as material leaves). Returns the qty
    accounted for. Called ahead of a plain transfer (via on_resolved) so the reserved stock is
    movable when the Stock Entry posts."""
    from medo_compliance.controller.qty_precision import ledger_round, qty_eps

    # Boundary rounding: the reduce must carry the same ledger-precision number the stock
    # movement consumes, or the residue between them dangles on the reservation forever.
    remaining = ledger_round(qty)
    if not (work_order and item_code and batch_no and warehouse and remaining > 0):
        return 0.0
    sres = frappe.db.sql(
        """
        select sre.name, sre.delivered_qty, sre.reserved_qty as sre_reserved,
               sb.name as sb_name, sb.qty as sb_qty,
               sb.delivered_qty as sb_delivered
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        where sre.voucher_type = 'Work Order' and sre.voucher_no = %s and sre.item_code = %s
          and sre.warehouse = %s and sre.docstatus = 1
          and sre.status not in ('Delivered', 'Cancelled') and sb.batch_no = %s
        order by sre.creation asc
        """,
        (work_order, item_code, warehouse, batch_no), as_dict=True,
    )
    accounted = 0.0
    for s in sres:
        if remaining <= 1e-9:
            break
        room = flt(s.sb_qty) - flt(s.sb_delivered)   # per-batch un-delivered = what's still reserved
        take = min(room, remaining)
        if take <= 1e-9:
            continue
        # Sweep: if the residual room after this draw is below half a ledger quantum, deliver the
        # row IN FULL (the residue is unmovable noise). This also guarantees delivered == qty
        # EXACTLY, which ERPNext's SRE update_status requires (bit-exact equality) to flip the
        # reservation to Delivered -- raw-float accumulation would strand it Partially Delivered.
        if room - take < qty_eps():
            take = room
        # the child row's delivered_qty is what the availability nets; the header keeps the totals.
        new_sb_delivered = flt(s.sb_qty) if take == room else flt(s.sb_delivered) + take
        frappe.db.set_value("Serial and Batch Entry", s.sb_name, "delivered_qty",
                            new_sb_delivered, update_modified=False)
        # Header sweep too: ERPNext flips the SRE to Delivered only on delivered == reserved
        # BIT-EXACT, and float a+(b-a) doesn't round-trip -- snap when within half a quantum.
        new_hdr_delivered = flt(s.delivered_qty) + take
        if abs(new_hdr_delivered - flt(s.sre_reserved)) < qty_eps():
            new_hdr_delivered = flt(s.sre_reserved)
        frappe.db.set_value("Stock Reservation Entry", s.name, "delivered_qty", new_hdr_delivered)
        doc = frappe.get_doc("Stock Reservation Entry", s.name)
        doc.update_status()
        doc.update_reserved_stock_in_bin()
        remaining -= take
        accounted += take
    return accounted


def reduce_for_weighing(work_order, item_code, batch_no, qty):
    """Draw down the WO's weighing-room reservation (weigh ③ / return ④)."""
    return reduce_reservation(work_order, item_code, batch_no, qty, _weighing_warehouse())


def reduce_for_staging(work_order, item_code, batch_no, qty):
    """Draw down the WO's staging reservation -- called before move ② posts, so a drum the WO had
    kept reserved in staging is movable to the weighing room (no-op when it wasn't reserved)."""
    return reduce_reservation(work_order, item_code, batch_no, qty, _staging_warehouse())


def release_staging_reservation(work_order, item_code=None, batch_no=None):
    """Unreserve a WO's staging stock IN PLACE (no movement): cancel its active staging SREs so the
    earmarked drums rejoin the shared pool. Optionally scoped to one item / one batch. Used by the
    'Unreserve' action when the operator decides reserved staging stock should be freed for other
    WOs. Returns the number of reservations released."""
    wh = _staging_warehouse()
    if not (work_order and wh):
        return 0
    filters = {
        "voucher_type": "Work Order", "voucher_no": work_order, "warehouse": wh,
        "docstatus": 1, "status": ["not in", ["Delivered", "Cancelled"]],
    }
    if item_code:
        filters["item_code"] = item_code
    released = 0
    for name in frappe.get_all("Stock Reservation Entry", filters=filters, pluck="name"):
        if batch_no and not frappe.db.exists(
            "Serial and Batch Entry", {"parent": name, "batch_no": batch_no}
        ):
            continue
        frappe.get_doc("Stock Reservation Entry", name).cancel()
        released += 1
    return released


def release_for_work_order(work_order):
    """Cancel all of a WO's weighing reservations (e.g. on WO cancel/stop). Frees the room."""
    if not work_order:
        return
    for name in frappe.get_all(
        "Stock Reservation Entry",
        filters={"voucher_type": "Work Order", "voucher_no": work_order, "docstatus": 1,
                 "status": ["not in", ["Delivered", "Cancelled"]]},
        pluck="name",
    ):
        frappe.get_doc("Stock Reservation Entry", name).cancel()


def wo_reserved(work_orders, warehouse):
    """Batched read for the queue: effective reservation per (work_order, item_code) =
    Sum(reserved_qty - delivered_qty) over each WO's active SREs in `warehouse`. One query.
    Returns {(work_order, item_code): qty}."""
    wos = list(work_orders or [])
    if not (warehouse and wos):
        return {}
    ph = ", ".join(["%s"] * len(wos))
    rows = frappe.db.sql(
        f"""
        select voucher_no, item_code, sum(reserved_qty - delivered_qty) qty
        from `tabStock Reservation Entry`
        where voucher_type = 'Work Order' and warehouse = %s and docstatus = 1
          and status not in ('Delivered', 'Cancelled') and voucher_no in ({ph})
        group by voucher_no, item_code
        """,
        [warehouse] + wos, as_dict=True,
    )
    return {(r.voucher_no, r.item_code): flt(r.qty) for r in rows}


def wo_weighing_reserved(work_orders):
    """Per-WO reservation in the weighing room (move ②). {(work_order, item_code): qty}."""
    return wo_reserved(work_orders, _weighing_warehouse())


def wo_staging_reserved(work_orders):
    """Per-WO reservation kept in staging (return ④). {(work_order, item_code): qty}."""
    return wo_reserved(work_orders, _staging_warehouse())


def wo_reserved_in_staging(work_order, item_code, batch_no):
    """This WO's un-delivered staging reservation for a SPECIFIC (item, batch). Lets a move-to-weighing
    cap/snap to the WO's earmarked share of that batch -- moving the WHOLE reservation avoids leaving a
    sub-unit fractional reservation behind, which trips a batch negative-stock rounding error."""
    wh = _staging_warehouse()
    if not (work_order and item_code and batch_no and wh):
        return 0.0
    rows = frappe.db.sql(
        """
        select sum(sre.reserved_qty - sre.delivered_qty)
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        where sre.voucher_type = 'Work Order' and sre.voucher_no = %s and sre.item_code = %s
          and sre.warehouse = %s and sb.batch_no = %s and sre.docstatus = 1
          and sre.status not in ('Delivered', 'Cancelled')
        """,
        (work_order, item_code, wh, batch_no),
    )
    return flt(rows[0][0]) if rows and rows[0][0] else 0.0


def wo_reserved_batches(work_order, item_code):
    """Batches of `item_code` this Work Order has reserved (un-delivered) in the weighing room,
    earliest-expiry first. Returns [{batch_no, expiry_date, qty}]. The weighing console picks from
    this so its batch dropdown offers ONLY what was moved/reserved FOR this WO -- never another WO's
    drum sitting in the shared room (which the weigh-out would otherwise consume off the wrong
    reservation, corrupting the per-WO attribution)."""
    wh = _weighing_warehouse()
    if not (work_order and item_code and wh):
        return []
    rows = frappe.db.sql(
        """
        select sb.batch_no, b.expiry_date, sum(sre.reserved_qty - sre.delivered_qty) qty
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        left join `tabBatch` b on b.name = sb.batch_no
        where sre.voucher_type = 'Work Order' and sre.voucher_no = %s and sre.item_code = %s
          and sre.warehouse = %s and sre.docstatus = 1
          and sre.status not in ('Delivered', 'Cancelled')
        group by sb.batch_no, b.expiry_date
        having sum(sre.reserved_qty - sre.delivered_qty) > 1e-6
        order by b.expiry_date asc, sb.batch_no asc
        """,
        (work_order, item_code, wh), as_dict=True,
    )
    return [{"batch_no": r.batch_no, "expiry_date": r.expiry_date, "qty": flt(r.qty)} for r in rows]
