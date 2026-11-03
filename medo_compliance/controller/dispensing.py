"""Dispensing Route helpers + the Dispensing Queue feed.

The dispensing location chain (airlock -> staging -> weighing room -> production) is configured
as an ordered table on Medo Settings (Dispensing Route Step rows). This module reads it; the
Station engine (later) walks it. Keeping the route in config means a new stage is a new row,
not a code change.

The Dispensing Queue page (get_dispensing_queue / get_wo_dispensing_detail) sits on top of the
same route: a Work Order is "ready to dispense" (Green) when every required material is present,
in a usable status, in the Staging warehouse (the route stage before the weighing step).
"""

import frappe
from frappe import _
from frappe.utils import flt

from medo_compliance.controller.qty_precision import (
    cover_eps as _cover_eps, ledger_floor, ledger_round, qty_eps as _qty_eps,
)


def bypass_job_cards():
    """True when weighing is driven from the Dispensing Queue against the Work Order and
    Job Cards are skipped (Medo Settings -> Weigh via Dispensing Queue). Controls WO
    Job-Card creation and which anchor (Work Order vs Job Card) the weighing console uses.
    Existing Work Orders that already have a Job Card keep the legacy flow regardless."""
    return bool(frappe.db.get_single_value("Medo Settings", "weighing_via_dispensing_queue"))


@frappe.whitelist()
def get_production_stages():
    """The controlled production-stage vocabulary from Medo Settings (e.g. MENGSEL VOOR
    TABLETTEREN, KERNEN), for the intermediate-label Production Stage picker. Not scoped to
    the BOM/WO operations -- the operator picks any stage."""
    settings = frappe.get_cached_doc("Medo Settings")
    return [s.stage_name for s in (settings.get("production_stages") or []) if s.stage_name]


@frappe.whitelist()
def get_dispensing_route():
    """The ordered Dispensing Route from Medo Settings, sorted by step_order. Each entry:
    {step_order, stage_label, warehouse, use_wo_wip_warehouse, is_weighing_step,
    is_remainder_target}."""
    settings = frappe.get_cached_doc("Medo Settings")
    steps = sorted((settings.get("dispensing_route") or []), key=lambda r: r.step_order or 0)
    return [
        {
            "step_order": s.step_order or 0,
            "stage_label": s.stage_label,
            "warehouse": s.warehouse,
            "use_wo_wip_warehouse": int(s.use_wo_wip_warehouse or 0),
            "is_weighing_step": int(s.is_weighing_step or 0),
            "is_remainder_target": int(s.is_remainder_target or 0),
        }
        for s in steps
    ]


def resolve_stage_warehouse(step, work_order=None):
    """The warehouse for a route step: the WO's WIP warehouse when the step is flagged
    use_wo_wip_warehouse, otherwise the step's own warehouse."""
    if step.get("use_wo_wip_warehouse") and work_order:
        return frappe.db.get_value("Work Order", work_order, "wip_warehouse")
    return step.get("warehouse")


def staging_stage_warehouse():
    """The Staging warehouse = the route stage immediately before the weighing step
    (the 'Weighing Staging' area materials are moved to before being taken to the scale).
    None if the route has no weighing step (or it is first)."""
    route = get_dispensing_route()
    widx = next((i for i, s in enumerate(route) if s.get("is_weighing_step")), None)
    if widx is None or widx == 0:
        return None
    return route[widx - 1].get("warehouse")


def weighing_stage_warehouse():
    """The Weighing warehouse = the route stage flagged is_weighing_step (the weighing room
    materials are moved into before weighing). None if not configured."""
    step = next((s for s in get_dispensing_route() if s.get("is_weighing_step")), None)
    return step.get("warehouse") if step else None


def _item_usable_qty(item_code, warehouse, statuses):
    """Total usable-status qty of an item held in `warehouse`, read from the native stock
    ledger (item-level rollup of releasable_qty across the item's batches). Resolves both
    direct-batch and bundle-based SLEs. Used by the queue to decide whether a material is
    'staged'."""
    if not (item_code and warehouse and statuses):
        return 0.0
    ph = ", ".join(["%s"] * len(statuses))
    rows = frappe.db.sql(
        f"""
        select coalesce(sum(q), 0) from (
            select sle.actual_qty q
            from `tabStock Ledger Entry` sle
            join `tabBatch` b on b.name = sle.batch_no
            where b.item = %s and sle.warehouse = %s and sle.is_cancelled = 0
              and sle.inventory_status in ({ph})
              and sle.batch_no is not null and sle.batch_no != ''
            union all
            select sbe.qty q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            join `tabBatch` b on b.name = sbe.batch_no
            where b.item = %s and sle.warehouse = %s and sle.is_cancelled = 0
              and sle.inventory_status in ({ph})
              and (sle.batch_no is null or sle.batch_no = '')
        ) t
        """,
        [item_code, warehouse] + list(statuses) + [item_code, warehouse] + list(statuses),
    )
    return flt(rows[0][0]) if rows and rows[0][0] else 0.0


def _usable_qty_by_item(warehouse, item_codes):
    """Batched form of `_item_usable_qty`: usable-status qty per item held in `warehouse` for a set
    of items, in ONE aggregate query (replaces the per-item N+1 in the queue feed). Returns
    {item_code: qty}. Each item is filtered by its OWN usable_statuses, so the per-item Quarantine
    exception is honoured. Resolves both direct-batch and bundle-based SLEs."""
    from medo_compliance.controller.inventory_status import usable_statuses

    items = list(item_codes or [])
    if not (warehouse and items):
        return {}
    ph = ", ".join(["%s"] * len(items))
    rows = frappe.db.sql(
        f"""
        select item_code, inv_status, sum(q) qty from (
            select b.item item_code, sle.inventory_status inv_status, sle.actual_qty q
            from `tabStock Ledger Entry` sle
            join `tabBatch` b on b.name = sle.batch_no
            where sle.warehouse = %s and sle.is_cancelled = 0
              and sle.batch_no is not null and sle.batch_no != '' and b.item in ({ph})
            union all
            select b.item item_code, sle.inventory_status inv_status, sbe.qty q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            join `tabBatch` b on b.name = sbe.batch_no
            where sle.warehouse = %s and sle.is_cancelled = 0
              and (sle.batch_no is null or sle.batch_no = '') and b.item in ({ph})
        ) t group by item_code, inv_status
        """,
        [warehouse] + items + [warehouse] + items,
        as_dict=True,
    )
    out = {}
    for r in rows:
        if r.inv_status in usable_statuses(r.item_code):
            out[r.item_code] = out.get(r.item_code, 0.0) + flt(r.qty)
    return out


def _required_items(work_order):
    return frappe.get_all(
        "Work Order Item",
        filters={"parent": work_order},
        fields=["item_code", "item_name", "required_qty", "stock_uom", "transferred_qty", "custom_batch"],
        order_by="idx asc",
    )


def _wo_material_batches(work_order, staging, weighing):
    """Per material, the raw-material batches behind this WO (FAL feedback #6): reserved for it
    in staging / the weighing room (Stock Reservation Entries) and already dispensed to WIP
    (the per-pass Material Transfer for Manufacture entries out of the weighing room).
    Returns {item_code: [{batch_no, qty, where}]} with where in staging/weighing/dispensed."""
    out = {}
    eps = _qty_eps()
    reserved = frappe.db.sql(
        """
        select sre.item_code, sre.warehouse, sb.batch_no,
               sum(sb.qty - sb.delivered_qty) qty
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        where sre.voucher_type = 'Work Order' and sre.voucher_no = %s
          and sre.warehouse in %s and sre.docstatus = 1
          and sre.status not in ('Delivered', 'Cancelled')
        group by sre.item_code, sre.warehouse, sb.batch_no
        """,
        (work_order, tuple(w for w in (staging, weighing) if w) or ("",)), as_dict=True,
    )
    for r in reserved:
        if flt(r.qty) > eps:
            where = "weighing" if r.warehouse == weighing else "staging"
            out.setdefault(r.item_code, []).append({"batch_no": r.batch_no, "qty": flt(r.qty), "where": where})
    if weighing:
        dispensed = frappe.db.sql(
            """
            select sed.item_code, sed.batch_no, sum(sed.qty) qty
            from `tabStock Entry` se join `tabStock Entry Detail` sed on sed.parent = se.name
            where se.work_order = %s and se.docstatus = 1
              and se.purpose = 'Material Transfer for Manufacture' and sed.s_warehouse = %s
            group by sed.item_code, sed.batch_no
            """,
            (work_order, weighing), as_dict=True,
        )
        for r in dispensed:
            if flt(r.qty) > eps:
                out.setdefault(r.item_code, []).append(
                    {"batch_no": r.batch_no or "", "qty": flt(r.qty), "where": "dispensed"})
    return out


@frappe.whitelist()
def get_dispensing_queue(status_filter=None, search=None):
    """The Dispensing Queue feed: released Work Orders (a batch has been assigned at release)
    that are not yet completed, each with a readiness summary.

    The WEIGHING side is per-WO and attributed: a WO is credited only the material RESERVED for it
    in the weighing room (a Stock Reservation Entry created when the drum was moved for that WO), so
    moving a drum for one WO can't flip others to Ready to Weigh off the same stock. The STAGING
    side stays a SHARED pool, drawn down by priority for whatever each WO still needs to move -- so
    two WOs can't both be promised the same un-moved staging stock.

    Per-WO status: ready_weigh (all remaining covered from the weighing room) / ready_dispense
    (covered, but some still in staging) / partial_weighing (mix) / partial_staging (pool short) /
    to_return (weighed out but reserved leftover must be returned to staging before done) / weighed /
    empty. Sorted by planned_start_date. Optional status_filter and free-text search."""
    staging = staging_stage_warehouse()
    weighing = weighing_stage_warehouse()

    wos = frappe.get_all(
        "Work Order",
        filters={
            "docstatus": 1,
            # Both active post-release states: a WO leaves "Released" for "In Process" the moment its
            # first material is weighed to WIP (native status sync), but it's still being dispensed --
            # its remaining materials must stay in the queue. The status filter below drops the
            # terminal states (Completed / Stopped / Closed / Cancelled).
            "workflow_state": ["in", ["Released", "In Process"]],
            "status": ["not in", ["Completed", "Cancelled", "Stopped", "Closed"]],
        },
        fields=[
            "name", "production_item", "item_name", "custom_assigned_batch as batch",
            "qty", "stock_uom", "planned_start_date", "bom_no",
        ],
        order_by="planned_start_date asc, name asc",
    )

    if not wos:
        return []

    # Batch-fetch up front, then allocate in pure Python -- no per-WO queries. (1) all required
    # items in one query, grouped by WO; (2) usable qty per item in the weighing/staging pools in
    # one aggregate query each. The allocation then runs over in-memory dicts (the same priority
    # draw-down as before: weighing first, then staging, depleting the pools across WOs).
    items_by_wo = {}
    for it in frappe.get_all(
        "Work Order Item",
        filters={"parent": ["in", [wo.name for wo in wos]]},
        fields=["parent", "item_code", "item_name", "required_qty", "stock_uom", "transferred_qty"],
        order_by="parent asc, idx asc",
    ):
        items_by_wo.setdefault(it.parent, []).append(it)

    all_item_codes = {it.item_code for rows in items_by_wo.values() for it in rows}
    # Readiness is per-WO and SRE-backed on BOTH sides: each WO is credited only what's RESERVED for
    # it in the weighing room AND in staging (two queries). Unreserved physical staging stock does
    # NOT make a WO ready -- it's tracked separately as a FREE pool to flag RESERVABLE materials.
    from medo_compliance.controller.weighing_reservation import (
        wo_weighing_reserved, wo_staging_reserved,
    )
    wo_names = [wo.name for wo in wos]
    reserved = wo_weighing_reserved(wo_names)                       # {(wo, item): reserved in weighing room}
    stage_reserved = wo_staging_reserved(wo_names)                  # {(wo, item): reserved in staging FOR a WO}
    phys_staging = _usable_qty_by_item(staging, all_item_codes)     # {item: physical usable qty in staging}
    # FREE pool = physical staging minus ALL per-WO staging reservations -- the unreserved remainder.
    # It does not grant readiness; it flags materials a WO could be made ready by RESERVING (Phase 2),
    # drawn by priority so limited free stock is offered to the highest-priority WO first.
    reserved_by_item = {}
    for (w, ic), q in stage_reserved.items():
        reserved_by_item[ic] = reserved_by_item.get(ic, 0.0) + flt(q)
    pool_staging = {
        ic: max(0.0, flt(phys_staging.get(ic, 0.0)) - flt(reserved_by_item.get(ic, 0.0)))
        for ic in all_item_codes
    }

    # Per-material dispensing tolerance (%) for every WO's BOM, batched into one query. A material
    # counts as weighed once its transferred (issued) qty reaches the LOWER tolerance bound -- the
    # weighed qty is within +/- tolerance of target, so it rarely equals required_qty exactly; this
    # keeps the queue in step with complete_weighing (otherwise a fully-dispensed WO would sit in
    # "Ready to Weigh" forever over a sub-gram residual).
    tol_map = {}
    bom_nos = list({wo.bom_no for wo in wos if wo.bom_no})
    if bom_nos:
        for bi in frappe.get_all(
            "BOM Item",
            filters={"parent": ["in", bom_nos], "custom_dispensing_toleranc": [">", 0]},
            fields=["parent", "item_code", "custom_dispensing_toleranc"],
        ):
            tol_map[(bi.parent, bi.item_code)] = flt(bi.custom_dispensing_toleranc)

    def _take(pool, item_code, want):
        """Draw up to `want` of item_code from a pre-fetched pool dict, deduct it, return the take."""
        have = pool.get(item_code, 0.0)
        take = min(want, have) if want > 1e-9 else 0.0
        if take > 1e-9:
            pool[item_code] = have - take
            return take
        return 0.0

    result = []
    for wo in wos:
        items = items_by_wo.get(wo.name, [])
        total = len(items)
        # Leftover still reserved for this WO in the weighing room. After everything is weighed out,
        # this must be returned to staging before the WO counts as done -> the "Return Leftover"
        # stage. (Campaign-shared reservations would be exempt once campaign reservation is wired.)
        wo_reserved_total = sum(flt(reserved.get((wo.name, it.item_code), 0.0)) for it in items)
        # READINESS IS SRE-BACKED. A material counts as "staged"/"in weighing" only if RESERVED for
        # this WO (a staging / weighing SRE). Unreserved physical stock in staging no longer makes a
        # WO ready -- instead, if FREE (unreserved) staging stock can cover the gap the material is
        # RESERVABLE (reserve it to make the WO ready); if there's none, it must be picked from store.
        #   ready_weigh    -> all remaining reserved in the weighing room
        #   ready_dispense -> all remaining reserved in staging (move it to weighing)
        #   reservable     -> not fully reserved, but free staging stock can be reserved to cover it
        #   partial_*      -> a mix; partial_staging also means some material must be picked from store
        n_staged = n_weighing = n_weighed = n_reservable = n_missing = 0
        for it in items:
            # Weighed = issued to within the lower dispensing-tolerance bound (not exactly required).
            tol = flt(tol_map.get((wo.bom_no, it.item_code), 1.0))
            lower_bound = flt(it.required_qty) * (1 - tol / 100.0)
            if flt(it.get("transferred_qty")) + 1e-6 >= lower_bound:
                n_weighed += 1                                  # already weighed to WIP
                continue
            remaining = flt(it.required_qty) - flt(it.get("transferred_qty"))   # still to be weighed
            # required_qty is BOM-scaled full precision (e.g. 2.272727) while the staged/reserved qty is
            # stored at 2-dp stock precision (2.27) -- a gap of up to 0.005. Tolerate that rounding
            # (0.1% or a 5 mg floor) so a sub-unit gap isn't read as "not staged".
            cover_eps = _cover_eps(remaining)
            in_weighing = min(remaining, flt(reserved.get((wo.name, it.item_code), 0.0)))   # weighing-room SRE
            in_staging = min(remaining - in_weighing, flt(stage_reserved.get((wo.name, it.item_code), 0.0)))  # staging SRE
            shortfall = remaining - in_weighing - in_staging   # still unreserved
            if shortfall <= cover_eps:
                if in_staging > _qty_eps():
                    n_staged += 1                               # reserved in staging -> Move to Weighing
                else:
                    n_weighing += 1                             # fully reserved in the weighing room
            elif _take(pool_staging, it.item_code, shortfall) + cover_eps >= shortfall:
                n_reservable += 1                               # free staging stock can be reserved to cover it
            else:
                n_missing += 1                                  # not reserved, no free staging stock -> pick from store
        n_available = total - n_missing
        if not total:
            status = "empty"
        elif n_weighed == total:
            # all weighed out -> NOT done until the reserved leftover is returned to staging
            status = "to_return" if wo_reserved_total > _qty_eps() else "weighed"
        elif (n_staged + n_weighing + n_reservable) == 0 and n_weighed == 0:
            status = "empty"                                    # nothing reserved or reservable -> still in store
        elif n_missing > 0:
            status = "partial_staging"                          # some material must be picked from the store
        elif n_reservable > 0:
            status = "reservable"                               # reserve free staging stock to make it ready
        elif n_staged > 0 and n_weighing > 0:
            status = "partial_weighing"                         # mix: some reserved in staging, some in weighing
        elif n_staged > 0:
            status = "ready_dispense"                           # all reserved in staging, ready to move to weighing
        else:
            status = "ready_weigh"                              # all reserved in the weighing room
        badge = ("ready" if status in ("ready_dispense", "ready_weigh")
                 else ("reservable" if status == "reservable"
                       else ("partial" if status in ("partial_weighing", "partial_staging")
                             else ("return" if status == "to_return"
                                   else ("done" if status == "weighed" else "empty")))))

        result.append({
            "name": wo.name,
            "production_item": wo.production_item,
            "item_name": wo.item_name,
            "batch": wo.batch,
            "qty": flt(wo.qty),
            "uom": wo.stock_uom,
            "planned_start_date": str(wo.planned_start_date or ""),
            "bom_no": wo.bom_no,
            "total": total,
            "staged": n_available,
            "badge": badge,
            "status": status,
        })

    if status_filter in ("ready", "partial", "empty"):
        result = [r for r in result if r["badge"] == status_filter]
    if search:
        s = search.strip().lower()
        result = [r for r in result if s in (r["name"] or "").lower() or s in (r["item_name"] or "").lower()
                  or s in (r["batch"] or "").lower()]
    return result


@frappe.whitelist()
def get_wo_dispensing_detail(work_order):
    """Detail for the queue's right-hand panel: WO header + per-material readiness against the
    Staging warehouse (required vs staged qty, BOM dispensing tolerance, narcotic flag)."""
    from medo_compliance.controller.inventory_status import usable_statuses

    wo = frappe.db.get_value(
        "Work Order", work_order,
        ["name", "production_item", "item_name", "custom_assigned_batch as batch",
         "qty", "stock_uom", "bom_no", "wip_warehouse", "planned_start_date", "status"],
        as_dict=True,
    )
    if not wo:
        return {}

    staging = staging_stage_warehouse()
    weighing = weighing_stage_warehouse()

    tolerance = {}
    if wo.bom_no:
        for bi in frappe.get_all(
            "BOM Item", filters={"parent": wo.bom_no},
            fields=["item_code", "custom_dispensing_toleranc"],
        ):
            if bi.custom_dispensing_toleranc:
                tolerance[bi.item_code] = flt(bi.custom_dispensing_toleranc)

    # This WO's own reservations: in the weighing room (moved for it) and in staging (a returned drum
    # it has kept earmarked). Lets the panel show the WO's real share + offer "Unreserve".
    from medo_compliance.controller.weighing_reservation import (
        wo_weighing_reserved, wo_staging_reserved,
    )
    weigh_resv = wo_weighing_reserved([work_order])
    stage_resv = wo_staging_reserved([work_order])

    # One line per material: a multi-batch split WO has several required rows for the same
    # item (one per planned lot) but the reserved/staged figures are item-level, so separate
    # rows only repeated them. Required qty is summed; the planned lots are listed.
    grouped = {}
    for it in _required_items(work_order):
        g = grouped.get(it.item_code)
        if g is None:
            grouped[it.item_code] = g = frappe._dict(it, required_qty=0.0, planned_batches=[])
        g.required_qty += flt(it.required_qty)
        if it.custom_batch and it.custom_batch not in g.planned_batches:
            g.planned_batches.append(it.custom_batch)
    batches = _wo_material_batches(work_order, staging, weighing)

    materials = []
    staging_reserved_total = 0.0
    for it in grouped.values():
        need = flt(it.required_qty)
        staged_qty = _item_usable_qty(it.item_code, staging, usable_statuses(it.item_code)) if staging else 0.0
        reserved_staging = flt(stage_resv.get((work_order, it.item_code), 0.0))
        reserved_weighing = flt(weigh_resv.get((work_order, it.item_code), 0.0))
        staging_reserved_total += reserved_staging
        cover_eps = _cover_eps(need)   # tolerate the required_qty-vs-ledger-precision gap
        materials.append({
            "item_code": it.item_code,
            "item_name": it.item_name,
            "required_qty": need,
            "uom": it.stock_uom,
            "staged_qty": staged_qty,                # physical usable in staging (for the "reservable" hint)
            "reserved_staging": reserved_staging,    # this WO's earmarked staging stock
            "reserved_weighing": reserved_weighing,  # this WO's reserved-in-weighing-room stock
            "tolerance": tolerance.get(it.item_code, 0.0),
            "planned_batches": it.planned_batches,           # lots planned on the WO (custom_batch)
            "batches": batches.get(it.item_code, []),        # reserved (staging/weighing) + dispensed
            "narcotic": int(frappe.db.get_value("Item", it.item_code, "custom_narcotic") or 0),
            # Covered = this WO has it RESERVED (staging or weighing room), or free stock is available
            # in staging to reserve. Rounding-tolerant so a milligram gap doesn't read as short.
            "ok": bool(need > 0 and (reserved_staging + reserved_weighing + cover_eps >= need
                                     or staged_qty + cover_eps >= need)),
        })

    return {
        "work_order": wo.name,
        "production_item": wo.production_item,
        "item_name": wo.item_name,
        "batch": wo.batch,
        "qty": flt(wo.qty),
        "uom": wo.stock_uom,
        "bom_no": wo.bom_no,
        "wip_warehouse": wo.wip_warehouse,
        "staging_warehouse": staging,
        "weighing_warehouse": weighing,
        "planned_start_date": str(wo.planned_start_date or ""),
        "status": wo.status,
        "materials": materials,
        "staging_reserved_total": staging_reserved_total,
    }


@frappe.whitelist()
def get_staging_batches(work_order):
    """For the Move-to-Weighing picker: the batches THIS Work Order has RESERVED in the Staging
    warehouse (batch_no + reserved qty + expiry), per required material, plus how much still needs to
    move -- `to_move` = required − already weighed − already reserved in the weighing room.

    Driving the picker off the WO's OWN reservations (not shared physical staging) means it never
    offers to move another WO's stock, and a material already fully in the weighing room shows no
    batches (nothing to move) -- fixing the 'Move looks at physical weighing qty' / 'Move offered
    after everything's moved' inconsistencies."""
    from medo_compliance.controller.weighing_reservation import wo_weighing_reserved

    staging = staging_stage_warehouse()
    out = []
    if not staging:
        return out

    # This WO's reserved staging stock, per (item, batch), with expiry.
    rows = frappe.db.sql(
        """
        select sre.item_code, sb.batch_no, b.expiry_date,
               sum(sre.reserved_qty - sre.delivered_qty) qty
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        left join `tabBatch` b on b.name = sb.batch_no
        where sre.voucher_type = 'Work Order' and sre.voucher_no = %s and sre.warehouse = %s
          and sre.docstatus = 1 and sre.status not in ('Delivered', 'Cancelled')
        group by sre.item_code, sb.batch_no, b.expiry_date
        having sum(sre.reserved_qty - sre.delivered_qty) > %s
        order by b.expiry_date asc, sb.batch_no asc
        """,
        (work_order, staging, _qty_eps()), as_dict=True,
    )
    reserved_by_item = {}
    for r in rows:
        reserved_by_item.setdefault(r.item_code, []).append(r)

    weigh_reserved = wo_weighing_reserved([work_order])   # {(wo, item): reserved in the weighing room}
    for it in _required_items(work_order):
        need = flt(it.required_qty)
        in_weighing = flt(weigh_reserved.get((work_order, it.item_code), 0.0))   # this WO already moved
        transferred = flt(it.get("transferred_qty"))                            # this WO already weighed to WIP
        to_move = max(0.0, need - transferred - in_weighing)                     # still to bring into the room
        brows = reserved_by_item.get(it.item_code, [])
        batches = []
        for b in brows:
            containers = frappe.get_all(
                "Label Print Ledger",
                filters={"batch": b.batch_no, "label_type": "Receipt Crate", "status": "Active"},
                fields=["name as lbl", "qty", "sequence", "total_count", "is_rest_container"],
                order_by="sequence asc",
            )
            batches.append({
                "batch_no": b.batch_no, "expiry": str(b.expiry_date or ""),
                "qty": flt(b.qty), "containers": containers,
            })
        reserved_staging = sum(flt(b.qty) for b in brows)
        if to_move <= _cover_eps(need):
            status = "ready"          # all moved to the weighing room / weighed for this WO
        elif reserved_staging > _qty_eps():
            status = "staging"        # reserved in staging -> ready to move
        elif in_weighing > _qty_eps():
            status = "weighing"       # partly in the room, nothing left reserved in staging
        else:
            status = "missing"        # nothing reserved for this WO in staging -> reserve / pick first
        out.append({
            "item_code": it.item_code,
            "item_name": it.item_name,
            "required_qty": need,
            "staged_qty": reserved_staging,     # this WO's reserved-in-staging (movable)
            "weighing_qty": in_weighing,        # this WO's reserved-in-weighing (already moved)
            "to_move": to_move,
            "status": status,
            "batches": batches,
        })
    return out


@frappe.whitelist()
def get_weighing_batches(work_order):
    """Mirror of get_staging_batches for the Return-to-Staging picker: the WO's leftover currently
    RESERVED in the Weighing Room, per material -> batch + returnable qty. The operator returns this
    to staging to finish the WO. Reads the WO's weighing reservations (SREs)."""
    weighing = weighing_stage_warehouse()
    out = []
    if not weighing:
        return out
    rows = frappe.db.sql(
        """
        select sre.item_code, sb.batch_no, sum(sre.reserved_qty - sre.delivered_qty) qty
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        where sre.voucher_type = 'Work Order' and sre.voucher_no = %s and sre.warehouse = %s
          and sre.docstatus = 1 and sre.status not in ('Delivered', 'Cancelled')
        group by sre.item_code, sb.batch_no
        having sum(sre.reserved_qty - sre.delivered_qty) > %s
        order by sre.item_code, sb.batch_no
        """,
        (work_order, weighing, _qty_eps()), as_dict=True,
    )
    req_items = _required_items(work_order)
    names = {it.item_code: it.item_name for it in req_items}
    reqs = {it.item_code: flt(it.required_qty) for it in req_items}
    by_item = {}
    for r in rows:
        by_item.setdefault(r.item_code, []).append(r)
    for item_code, brows in by_item.items():
        batches = [{
            "batch_no": b.batch_no,
            "expiry": str(frappe.db.get_value("Batch", b.batch_no, "expiry_date") or ""),
            "qty": flt(b.qty),
        } for b in brows]
        out.append({
            "item_code": item_code,
            "item_name": names.get(item_code, ""),
            "required_qty": reqs.get(item_code, 0.0),
            "weighing_qty": sum(flt(b.qty) for b in brows),
            "status": "ready",
            "batches": batches,
        })
    return out


@frappe.whitelist()
def open_weighing(work_order):
    """Handoff from the queue into the weighing console. Returns {work_order, job_card, bypass}.

    Anchor selection is decided by the WO itself, not the toggle (client decision: only NEW
    Work Orders bypass; in-flight WOs finish on their Job Cards): a WO with no Job Card --
    created under the Weigh-via-Dispensing-Queue bypass, or simply operation-less -- runs
    Work-Order-anchored; a WO that has Job Cards keeps the legacy console (its weighing Job
    Card is resolved via the configured Weighing Operations)."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    from medo_compliance.weighing_module.api import get_weighing_operations

    cards = frappe.get_all(
        "Job Card",
        filters={"work_order": work_order, "docstatus": ["<", 2]},
        fields=["name", "operation"],
        order_by="creation asc",
    )
    if not cards:
        return {"work_order": work_order, "job_card": None, "bypass": True}

    ops = set(get_weighing_operations() or [])
    job_card = next((c.name for c in cards if not ops or c.operation in ops), cards[0].name)
    return {"work_order": work_order, "job_card": job_card, "bypass": False}


@frappe.whitelist()
def unreserve_staging(work_order=None, item_code=None, batch_no=None):
    """Release a WO's staging reservation IN PLACE (no stock movement): the earmarked drums rejoin
    the shared staging pool, free for other WOs. Optionally scoped to one item / batch; omit both to
    unreserve everything the WO holds in staging. Used by the queue's Unreserve action (e.g. in the
    Ready-to-Dispense state, when the operator no longer needs to hold the stock)."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    if not work_order:
        frappe.throw(frappe._("A Work Order is required to unreserve staging stock."))
    from medo_compliance.controller.weighing_reservation import release_staging_reservation
    released = release_staging_reservation(work_order, item_code=item_code, batch_no=batch_no)
    return {"released": released, "work_order": work_order}


def _pick_staging_batches(doc):
    """Yield (work_order, item_code, batch_no, qty) for each batched row of a Pick-List Material
    Transfer landing in the Staging warehouse. Shared by the reserve (on_submit) and release
    (on_cancel) hooks. Yields nothing when the SE isn't a WO pick-list staging transfer."""
    if (doc.get("purpose") or doc.get("stock_entry_type")) != "Material Transfer" or not doc.get("pick_list"):
        return
    staging = staging_stage_warehouse()
    if not staging:
        return
    work_order = frappe.db.get_value("Pick List", doc.pick_list, "work_order")
    if not work_order:
        return
    for row in doc.get("items") or []:
        if row.get("t_warehouse") != staging:
            continue
        if row.get("batch_no"):
            yield work_order, row.item_code, row.batch_no, flt(row.get("transfer_qty")) or flt(row.get("qty"))
        elif row.get("serial_and_batch_bundle"):
            for sbe in frappe.get_all(
                "Serial and Batch Entry",
                filters={"parent": row.serial_and_batch_bundle},
                fields=["batch_no", "qty"],
            ):
                if sbe.batch_no:
                    yield work_order, row.item_code, sbe.batch_no, abs(flt(sbe.qty))


def reserve_staging_on_pick_transfer(doc, event=None):
    """Stock Entry on_submit (move ①): when a Pick-List Material Transfer lands material in the
    Staging warehouse, reserve each staged batch against the pick list's Work Order. This makes
    freshly-staged stock OWNED by its WO -- the queue's "Ready to Dispense" is SRE-backed, so stock
    that's merely physically present (no reservation) shows as Reservable, not Ready.

    Only WO Pick-List transfers into staging are reserved: moves ②/④ (staging<->weighing) carry no
    pick_list, and the return ④ does its own re-reservation, so neither is double-counted."""
    from medo_compliance.controller.weighing_reservation import reserve_for_staging
    for work_order, item_code, batch_no, qty in _pick_staging_batches(doc):
        reserve_for_staging(work_order, item_code, batch_no, qty)


def release_staging_on_pick_cancel(doc, event=None):
    """Stock Entry on_cancel (move ① reversed): when a Pick-List staging transfer is cancelled the
    stock leaves staging, so draw the staging reservation it created back down by the same qty --
    otherwise the reservation dangles and the WO would look Ready off stock that's no longer there.
    Mirrors reserve_staging_on_pick_transfer; reduce_for_staging is qty-precise and oldest-first, so
    it frees exactly this SE's share even if other picks reserved the same batch."""
    from medo_compliance.controller.weighing_reservation import reduce_for_staging
    for work_order, item_code, batch_no, qty in _pick_staging_batches(doc):
        reduce_for_staging(work_order, item_code, batch_no, qty)


@frappe.whitelist()
def get_staging_inventory():
    """Physical contents of the Staging warehouse for the Staging Stock panel: per item+batch the
    total usable qty, the qty RESERVED (staging SREs against any WO) and the FREE (unreserved) qty,
    FEFO-ordered. Lets operators see what's staged and what's free to reserve to a WO."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    from medo_compliance.controller.inventory_status import usable_statuses

    staging = staging_stage_warehouse()
    if not staging:
        return {"warehouse": None, "rows": []}

    # Physical usable qty per (item, batch): direct-batch + bundle SLEs, grouped to batch level.
    # Per-item usable-status filtering happens in Python (each item has its own usable statuses).
    phys = {}
    for r in frappe.db.sql(
        """
        select item_code, batch_no, inv_status, sum(q) qty from (
            select b.item item_code, sle.batch_no batch_no, sle.inventory_status inv_status, sle.actual_qty q
            from `tabStock Ledger Entry` sle
            join `tabBatch` b on b.name = sle.batch_no
            where sle.warehouse = %s and sle.is_cancelled = 0
              and sle.batch_no is not null and sle.batch_no != ''
            union all
            select b.item item_code, sbe.batch_no, sle.inventory_status inv_status, sbe.qty q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            join `tabBatch` b on b.name = sbe.batch_no
            where sle.warehouse = %s and sle.is_cancelled = 0
              and (sle.batch_no is null or sle.batch_no = '')
        ) t group by item_code, batch_no, inv_status
        """,
        (staging, staging), as_dict=True,
    ):
        if r.inv_status in usable_statuses(r.item_code):
            phys[(r.item_code, r.batch_no)] = phys.get((r.item_code, r.batch_no), 0.0) + flt(r.qty)

    # Reserved per (item, batch) from staging SREs (against any WO).
    reserved = {}
    for r in frappe.db.sql(
        """
        select sre.item_code, sb.batch_no, sum(sre.reserved_qty - sre.delivered_qty) qty
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        where sre.voucher_type = 'Work Order' and sre.warehouse = %s and sre.docstatus = 1
          and sre.status not in ('Delivered', 'Cancelled')
        group by sre.item_code, sb.batch_no
        """,
        (staging,), as_dict=True,
    ):
        reserved[(r.item_code, r.batch_no)] = flt(r.qty)

    out, names = [], {}
    for (item_code, batch_no), total in phys.items():
        if total <= _qty_eps():
            continue
        if item_code not in names:
            names[item_code] = frappe.db.get_value("Item", item_code, "item_name") or item_code
        res = flt(reserved.get((item_code, batch_no), 0.0))
        out.append({
            "item_code": item_code, "item_name": names[item_code], "batch_no": batch_no,
            "expiry": str(frappe.db.get_value("Batch", batch_no, "expiry_date") or "") if batch_no else "",
            "total_qty": flt(total), "reserved_qty": res, "free_qty": max(0.0, flt(total) - res),
        })
    out.sort(key=lambda r: (r["item_code"], r["expiry"] or "9999-99-99"))
    return {"warehouse": staging, "rows": out, "default_return_warehouse": default_return_warehouse()}


def default_return_warehouse():
    """Where free staging leftovers go back to by default: the route stage before Staging
    (the store / materials airlock)."""
    route = get_dispensing_route()
    staging = staging_stage_warehouse()
    idx = next((i for i, s in enumerate(route) if s.get("warehouse") == staging), None)
    return route[idx - 1].get("warehouse") if idx else None


def _staging_reserved_qty(item_code, batch_no):
    staging = staging_stage_warehouse()
    return flt(frappe.db.sql(
        """
        select sum(sb.qty - sb.delivered_qty)
        from `tabStock Reservation Entry` sre
        join `tabSerial and Batch Entry` sb on sb.parent = sre.name
        where sre.voucher_type = 'Work Order' and sre.warehouse = %s and sre.item_code = %s
          and sb.batch_no = %s and sre.docstatus = 1 and sre.status not in ('Delivered', 'Cancelled')
        """,
        (staging, item_code, batch_no),
    )[0][0] or 0)


@frappe.whitelist()
def return_staging_to_store(item_code, batch_no, qty, target_warehouse):
    """FAL feedback #12: send FREE (unreserved) leftover stock from Weighing Staging back to a
    store warehouse picked by the operator. A plain Material Transfer; the inventory status
    travels with the batch (enforce_system_statuses). Stock reserved for a Work Order cannot be
    returned -- unreserve it first."""
    from frappe import _
    from medo_compliance.controller.inventory_status import releasable_qty, usable_statuses

    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "Stock User", "Stock Manager", "System Manager"])
    staging = staging_stage_warehouse()
    if not staging:
        frappe.throw(_("The Dispensing Route has no Staging stage configured."))
    if not target_warehouse or not frappe.db.exists("Warehouse", target_warehouse):
        frappe.throw(_("Select the warehouse to return the stock to."))
    wh = frappe.db.get_value("Warehouse", target_warehouse, ["is_group", "disabled", "company"], as_dict=True)
    blocked = {s.get("warehouse") for s in get_dispensing_route() if s.get("is_weighing_step")
               or s.get("use_wo_wip_warehouse")} | {staging}
    if wh.is_group or wh.disabled or target_warehouse in blocked:
        frappe.throw(_("{0} cannot receive a return from staging. Pick a store warehouse.").format(target_warehouse))
    if wh.company != frappe.db.get_value("Warehouse", staging, "company"):
        frappe.throw(_("{0} belongs to another company.").format(target_warehouse))

    qty = ledger_round(qty)
    free = releasable_qty(batch_no, staging, usable_statuses(item_code)) - _staging_reserved_qty(item_code, batch_no)
    if qty <= 0:
        frappe.throw(_("Quantity to return must be greater than zero."))
    if qty - free > _qty_eps():
        frappe.throw(_("Only {0} of batch {1} is free in {2}; the rest is reserved for a Work Order. "
                       "Unreserve it first or return less.").format(round(max(free, 0), 3), batch_no, staging))
    return _transfer_between_stages(staging, target_warehouse, item_code, batch_no, qty, None)


@frappe.whitelist()
def reserve_staging_for_wo(work_order, item_code=None):
    """Phase 2 one-click: reserve FREE staging stock to `work_order` to cover its still-unreserved
    need, FEFO -- turns a 'Reservable' WO into 'Ready to Dispense' without re-picking. Optional
    item_code scopes to one material. Returns {reserved:[{item_code,batch_no,qty}], shortfall:{item:qty}}."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    staging = staging_stage_warehouse()
    if not (work_order and staging):
        frappe.throw(frappe._("A Work Order and a configured Staging warehouse are required."))
    from medo_compliance.controller.weighing_reservation import (
        reserve_in_warehouse, _batch_available_to_reserve, wo_weighing_reserved, wo_staging_reserved,
    )
    from medo_compliance.controller.pick_list import _fefo_usable_batches

    weigh = wo_weighing_reserved([work_order])
    stage = wo_staging_reserved([work_order])
    reserved_out, shortfalls = [], {}
    for it in _required_items(work_order):
        if item_code and it.item_code != item_code:
            continue
        need = flt(it.required_qty) - flt(it.get("transferred_qty"))
        already = flt(weigh.get((work_order, it.item_code), 0.0)) + flt(stage.get((work_order, it.item_code), 0.0))
        short = need - already
        # Skip when the gap is within the coverage tolerance -- the queue already counts it
        # covered, and a sub-tolerance reservation would just be an unmovable sliver.
        if short <= _cover_eps(need):
            continue
        for batch, _expiry, _phys in _fefo_usable_batches(it.item_code, staging):
            if short <= _cover_eps(need):
                break
            avail = flt(_batch_available_to_reserve(it.item_code, batch, staging))  # free-to-reserve
            take = ledger_floor(min(short, avail))
            if take < _qty_eps():
                continue
            if reserve_in_warehouse(work_order, it.item_code, batch, take, staging):
                reserved_out.append({"item_code": it.item_code, "batch_no": batch, "qty": flt(take)})
                short -= take
        if short > _cover_eps(need):
            shortfalls[it.item_code] = flt(short)
    return {"reserved": reserved_out, "shortfall": shortfalls}


@frappe.whitelist()
def reserve_staging_batch(work_order, item_code, batch_no, qty):
    """Phase 2: reserve a SPECIFIC staging batch+qty to a Work Order (the Staging Stock panel's
    'Reserve to WO' action). Caps at the batch's free-to-reserve qty. Returns {reserved, sre}."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    staging = staging_stage_warehouse()
    if not (work_order and item_code and batch_no and staging):
        frappe.throw(frappe._("Work Order, item, batch and a Staging warehouse are required."))
    from medo_compliance.controller.weighing_reservation import reserve_in_warehouse
    sre = reserve_in_warehouse(work_order, item_code, batch_no, flt(qty), staging)
    return {"reserved": bool(sre), "sre": sre}


@frappe.whitelist()
def wos_needing_item(item_code):
    """Released Work Orders that still need `item_code` (remaining > already-reserved), for the
    Staging Stock 'Reserve to WO' picker. Sorted by planned start. Returns
    [{work_order, item_name, shortfall, planned_start_date}]."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    if not item_code:
        return []
    wos = frappe.get_all(
        "Work Order",
        filters={
            "docstatus": 1,
            # Match get_dispensing_queue: an in-process WO still needs its remaining materials, so it
            # must stay eligible for the Staging Stock "Reserve to WO" picker.
            "workflow_state": ["in", ["Released", "In Process"]],
            "status": ["not in", ["Completed", "Cancelled", "Stopped", "Closed"]],
        },
        fields=["name", "item_name", "planned_start_date"],
        order_by="planned_start_date asc, name asc",
    )
    if not wos:
        return []
    names = [w.name for w in wos]
    from medo_compliance.controller.weighing_reservation import wo_weighing_reserved, wo_staging_reserved
    weigh = wo_weighing_reserved(names)
    stage = wo_staging_reserved(names)
    need_by_wo = {}
    for r in frappe.get_all(
        "Work Order Item",
        filters={"parent": ["in", names], "item_code": item_code},
        fields=["parent", "required_qty", "transferred_qty"],
    ):
        need_by_wo[r.parent] = need_by_wo.get(r.parent, 0.0) + (flt(r.required_qty) - flt(r.transferred_qty))
    wmap = {w.name: w for w in wos}
    out = []
    for wo_name, need in need_by_wo.items():
        already = flt(weigh.get((wo_name, item_code), 0.0)) + flt(stage.get((wo_name, item_code), 0.0))
        short = need - already
        if short > _cover_eps(need):
            w = wmap[wo_name]
            out.append({
                "work_order": wo_name, "item_name": w.item_name,
                "shortfall": flt(short), "planned_start_date": str(w.planned_start_date or ""),
            })
    out.sort(key=lambda r: (r["planned_start_date"] or "9999-99-99", r["work_order"]))
    return out


@frappe.whitelist()
def wo_button_state(work_order):
    """Flags for gating the NATIVE Work Order form buttons to the real dispensing state. ERPNext keys
    Start / Create Pick List / Finish off `transferred_qty` (bumped only at weigh ③) and Create Job
    Card off `operation.status != Completed` (not whether a card exists) -- none reflect pick / stage
    / move. Returns {has_job_card, has_pick_list, all_operations_complete, all_dispensed}."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    bom_no = frappe.db.get_value("Work Order", work_order, "bom_no")

    has_job_card = bool(frappe.db.exists("Job Card", {"work_order": work_order, "docstatus": ["<", 2]}))
    has_pick_list = bool(
        frappe.db.exists("Pick List", {"work_order": work_order, "docstatus": ["<", 2]})
        or frappe.db.exists("Pick List Item", {"work_order": work_order, "docstatus": ["<", 2]})
    )
    ops = frappe.get_all("Work Order Operation", filters={"parent": work_order}, pluck="status")
    all_operations_complete = bool(ops) and all(s == "Completed" for s in ops)

    return {
        "has_job_card": has_job_card,
        "has_pick_list": has_pick_list,
        "all_operations_complete": all_operations_complete,
        "all_dispensed": _wo_all_dispensed(work_order, bom_no),
    }


def _wo_all_dispensed(work_order, bom_no=None):
    """Every required material issued (transferred) up to its LOWER dispensing-tolerance
    bound -- the weighed qty is within +/- tolerance of target, so it rarely equals the
    required qty exactly. Same rule the queue uses to call a material 'weighed'."""
    if bom_no is None:
        bom_no = frappe.db.get_value("Work Order", work_order, "bom_no")
    tol = {}
    if bom_no:
        for bi in frappe.get_all("BOM Item", filters={"parent": bom_no, "custom_dispensing_toleranc": [">", 0]},
                                 fields=["item_code", "custom_dispensing_toleranc"]):
            tol[bi.item_code] = flt(bi.custom_dispensing_toleranc)
    items = frappe.get_all("Work Order Item", filters={"parent": work_order},
                           fields=["item_code", "required_qty", "transferred_qty"])
    return bool(items) and all(
        flt(it.transferred_qty) + 1e-6 >= flt(it.required_qty) * (1 - flt(tol.get(it.item_code, 1.0)) / 100.0)
        for it in items
    )


@frappe.whitelist()
def create_final_manufacture_entry(work_order, produced_qty):
    """The ONE final Manufacture entry per Work Order (client flow: no Job Cards; the
    operator declares the actually produced qty at the end).

    fg_completed_qty is pinned to the WO's full remaining qty so ERPNext's backflush
    ('Material Transferred for Manufacture', batch-wise from the actual dispense entries)
    consumes EVERYTHING dispensed -- raw-material consumption never scales with yield.
    The shortfall vs the declared produced qty is recorded as process loss: the
    finished-good row receives only produced_qty and the WO still completes
    (produced + process_loss >= qty), which also releases its remaining reservations.

    Returns the DRAFT Stock Entry name -- the operator reviews and submits it. To change
    the declared qty on the draft, edit process_loss_qty (ERPNext re-derives the FG row
    qty as fg_completed_qty - process_loss_qty on every validate)."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

    wo = frappe.get_doc("Work Order", work_order)
    if wo.docstatus != 1:
        frappe.throw(_("Work Order {0} is not submitted.").format(work_order))
    if wo.status in ("Completed", "Stopped", "Closed"):
        frappe.throw(_("Work Order {0} is already {1}.").format(work_order, frappe.bold(wo.status)))

    produced_qty = flt(produced_qty)
    remaining = flt(wo.qty) - flt(wo.produced_qty) - flt(wo.get("process_loss_qty"))
    if produced_qty <= 0:
        frappe.throw(_("Produced qty must be greater than zero."))
    if produced_qty - remaining > 1e-6:
        frappe.throw(_("Produced qty {0} exceeds the remaining Work Order quantity {1}. "
                       "Yield above the planned batch size is not supported here.").format(
            produced_qty, flt(remaining)))

    if not _wo_all_dispensed(work_order, wo.bom_no):
        frappe.throw(_("Not every material of {0} has been dispensed within its tolerance yet. "
                       "Finish dispensing at the weighing station first.").format(work_order))

    # Leftover still reserved in the weighing room must go back to staging first (spec:
    # remaining quantities return to the staging area). Completing the WO releases its
    # reservations, which would otherwise strand that stock unreserved in the room.
    from medo_compliance.controller.weighing_reservation import wo_weighing_reserved
    leftover = {k: v for k, v in wo_weighing_reserved([work_order]).items() if flt(v) > _qty_eps()}
    if leftover:
        frappe.throw(_("Material of {0} is still in the weighing room ({1}). "
                       "Return the leftover to staging before finishing.").format(
            work_order, ", ".join(sorted(item for (_wo, item) in leftover))))

    se = frappe.get_doc(make_stock_entry(wo.name, "Manufacture", qty=remaining))
    se.process_loss_qty = flt(remaining) - produced_qty  # declared yield shortfall

    # Align the finished-good rows with the DECLARED qty: make_stock_entry pre-built the FG
    # bundle at the FULL remaining qty, while validate_fg_completed_qty reduces the FG row to
    # produced_qty (fg_completed - process_loss) -- ERPNext then rejects the submit because
    # bundle total != row qty. Single FG batch -> switch the row to plain batch fields (the
    # inward bundle is re-created at submit at the row qty) and drop the stale draft bundle;
    # multiple FG batch chunks -> trim the bundle entries from the end to the declared qty.
    _align_fg_rows_to_declared(se, produced_qty)

    se.insert(ignore_permissions=True)  # draft -- the operator reviews and submits
    return se.name


def _align_fg_rows_to_declared(se, produced_qty):
    """See create_final_manufacture_entry: make the FG row(s)' batch data carry exactly the
    declared produced qty."""
    fg_rows = [r for r in se.items if r.get("is_finished_item")]
    # v16 no longer reduces the FG row by the process loss itself: validate_fg_completed_qty
    # throws unless fg_completed_qty == FG row qty + process_loss_qty, so set the row to the
    # declared qty here (single FG row -- the only shape make_stock_entry builds for a WO).
    if len(fg_rows) == 1:
        fg_rows[0].qty = flt(produced_qty)
        fg_rows[0].transfer_qty = flt(produced_qty) * flt(fg_rows[0].conversion_factor or 1)
    for fg in fg_rows:
        if not fg.get("serial_and_batch_bundle"):
            continue
        bundle_name = fg.serial_and_batch_bundle
        bundle = frappe.get_doc("Serial and Batch Bundle", bundle_name)
        single_batch = len(bundle.entries) == 1 and bundle.entries[0].batch_no
        if single_batch:
            fg.use_serial_batch_fields = 1
            fg.batch_no = bundle.entries[0].batch_no
            fg.serial_and_batch_bundle = None
            if bundle.docstatus == 0:
                bundle.delete(ignore_permissions=True)
        else:
            remaining_fg = flt(produced_qty)
            keep = []
            for e in bundle.entries:
                take = min(flt(e.qty), remaining_fg)
                if take > 1e-9:
                    e.qty = take
                    keep.append(e)
                remaining_fg -= take
            bundle.set("entries", keep)
            bundle.flags.ignore_permissions = True
            bundle.save()


def set_fg_batch_mfg_from_dispense(work_order):
    """Set the WO's finished-good batch manufacturing_date to the FIRST dispense (Material Transfer
    for Manufacture) posting date -- 'manufacturing date = the date dispensing starts' (spec) -- then
    recompute expiry = mfg + item shelf life, and propagate both onto the WO (custom_assigned_batch /
    custom_manufacturing_date / custom_expiry_date, so the fetch-from fields show the right dates).

    Called after each weigh ③; idempotent because it uses the MIN dispense date, so later weighs keep
    the first-dispense date. The batch was created at release with a placeholder (release-day) date --
    this corrects it once dispensing actually starts, even if that's a different day."""
    from frappe.utils import add_days, cint

    batch = frappe.db.get_value(
        "Batch", {"reference_doctype": "Work Order", "reference_name": work_order, "docstatus": ["<", 2]},
        "name", order_by="creation asc",
    )
    if not batch:
        return
    dates = frappe.get_all(
        "Stock Entry",
        filters={"work_order": work_order, "purpose": "Material Transfer for Manufacture", "docstatus": 1},
        pluck="posting_date",
    )
    if not dates:
        return
    mfg = min(dates)
    item = frappe.db.get_value("Batch", batch, "item")
    shelf = cint(frappe.db.get_value("Item", item, "shelf_life_in_days"))
    exp = add_days(mfg, shelf) if shelf else None
    frappe.db.set_value("Batch", batch, {"manufacturing_date": mfg, "expiry_date": exp})
    frappe.db.set_value(
        "Work Order", work_order,
        {"custom_assigned_batch": batch, "custom_manufacturing_date": mfg, "custom_expiry_date": exp},
        update_modified=False,
    )


def _transfer_between_stages(from_warehouse, to_warehouse, item_code, batch_no, qty, scanned_code,
                             on_resolved=None):
    """Shared core for the Staging<->Weighing moves (② move_to_weighing and ④ return_to_staging).

    Input-agnostic — resolves whatever the operator gave (scan / batch / item+batch+qty) into
    (item_code, batch_no, qty), validates it identically against `from_warehouse` (usable status +
    available qty + item↔batch), then posts a plain Material Transfer from_warehouse -> to_warehouse
    carrying the usable inventory-status so Released stays Released."""
    from frappe import _
    from frappe.utils import flt as _flt
    from medo_compliance.controller.label_tracker import resolve_label
    from medo_compliance.controller.inventory_status import (
        dominant_usable_status, releasable_qty, usable_statuses,
    )

    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    if not from_warehouse or not to_warehouse:
        frappe.throw(_("The Dispensing Route has no Staging and/or Weighing stage configured."))

    # 1) Resolve input -> (item_code, batch_no, qty).
    if scanned_code:
        info = resolve_label(scanned_code)
        if not info or info.get("resolved_as") == "unknown":
            frappe.throw(_("Unrecognised scan: {0}").format(scanned_code))
        # A superseded/cancelled label is not the container's current identity.
        if info.get("resolved_as") == "label" and (info.get("status") or "Active") != "Active":
            frappe.throw(_("Label {0} is {1} — it has been replaced or cancelled. Scan the container's current label.").format(
                scanned_code, info.get("status")))
        batch_no = batch_no or info.get("batch")
        item_code = item_code or info.get("item_code")
        if qty in (None, "", 0, "0"):
            qty = info.get("qty")  # container qty from the ledger (blank for a rest container)
    if not batch_no:
        frappe.throw(_("A batch is required to move material."))
    if not item_code:
        item_code = frappe.db.get_value("Batch", batch_no, "item")

    # 2) Qty fallback: the remaining usable qty of this batch in the source warehouse.
    avail = releasable_qty(batch_no, from_warehouse, usable_statuses(item_code))
    if qty in (None, "", 0, "0"):
        qty = avail
    # Round to the ledger-binding precision FIRST (qty_precision.ledger_round): the
    # reservation adjustments (on_resolved) and the posted row must carry the same rounded
    # number or a residue trips the negative-batch check.
    qty = ledger_round(qty)

    # 3) Validate identically regardless of how it was entered.
    if qty <= 0:
        frappe.throw(_("Quantity to move must be greater than zero."))
    if frappe.db.get_value("Batch", batch_no, "item") != item_code:
        frappe.throw(_("Batch {0} does not belong to item {1}.").format(batch_no, item_code))
    if avail + _qty_eps() < qty:
        # Rounding may have nudged qty a fraction past the raw availability -- clamp down to
        # the movable ledger quantity instead of failing a physically-correct move.
        if qty - avail <= _qty_eps() and ledger_floor(avail) >= _qty_eps():
            qty = ledger_floor(avail)
    if avail + _qty_eps() < qty:
        frappe.throw(
            _("Only {0} of batch {1} is available (usable) in {2} — cannot move {3}.").format(
                round(avail, 3), batch_no, from_warehouse, qty
            )
        )

    # 3b) Hook after the input is resolved & validated, BEFORE posting. The return uses this to
    #     release the WO's reservation first: a plain Material Transfer nets out SRE-reserved stock,
    #     so moving still-reserved material would fail the negative-stock check (available = 0).
    if on_resolved:
        on_resolved(item_code, batch_no, qty)

    # 4) Post the transfer, carrying the usable status.
    status = dominant_usable_status(batch_no, from_warehouse, item_code) or "Released"
    se = frappe.new_doc("Stock Entry")
    se.purpose = "Material Transfer"
    se.stock_entry_type = "Material Transfer"
    se.company = frappe.db.get_value("Warehouse", from_warehouse, "company")
    se.append("items", {
        "item_code": item_code, "qty": qty,
        "s_warehouse": from_warehouse, "t_warehouse": to_warehouse,
        "use_serial_batch_fields": 1, "batch_no": batch_no,
        "inventory_status": status, "to_inventory_status": status,
    })
    se.insert(ignore_permissions=True)
    se.submit()
    return {
        "stock_entry": se.name, "item_code": item_code, "batch_no": batch_no, "qty": qty,
        "from_warehouse": from_warehouse, "to_warehouse": to_warehouse, "status": status,
    }


@frappe.whitelist()
def move_to_weighing(work_order=None, item_code=None, batch_no=None, qty=None, scanned_code=None):
    """Move ②: bring a material from the Weighing Staging warehouse into the Weighing Room before
    weighing. Accepts scan / batch / item+batch+qty (see _transfer_between_stages).

    Reserves the MOVED qty in the weighing room against `work_order` so other WOs can't claim it
    from the shared room -- this is what keeps the queue's "Ready to Weigh" per-WO (only the WO the
    material was moved for). If the drum was a returned one the WO had kept RESERVED in staging, its
    staging reservation is drawn down first (so the still-reserved stock is movable), then re-homed
    into the weighing room. See weighing_reservation."""
    # A move takes the WO's WHOLE staged container for this batch into the weighing room (FAL
    # feedback #11, confirmed 29-09-2026): weigh the target there, return the leftover. Moving only
    # the required qty left the room holding exactly the target, so any in-tolerance weigh above
    # target failed with an inventory-dimension negative-stock error. The whole reservation is
    # moved at its ledger-precision floor (the raw 9dp value would be re-rounded later and leave
    # a sliver reserved).
    if work_order and item_code and batch_no:
        from medo_compliance.controller.weighing_reservation import wo_reserved_in_staging
        reserved = wo_reserved_in_staging(work_order, item_code, batch_no)
        if reserved > 0:
            qty = ledger_floor(reserved)

    cb = None
    if work_order:
        from medo_compliance.controller.weighing_reservation import reduce_for_staging
        # Free this WO's staging reservation for the moved qty BEFORE posting -- a plain transfer
        # nets out reserved stock, so still-reserved material would fail the negative-stock check.
        # No-op for fresh-from-store staging stock that was never reserved.
        cb = lambda i, b, q: reduce_for_staging(work_order, i, b, q)  # noqa: E731
    res = _transfer_between_stages(
        staging_stage_warehouse(), weighing_stage_warehouse(), item_code, batch_no, qty, scanned_code,
        on_resolved=cb,
    )
    if work_order and isinstance(res, dict) and res.get("stock_entry"):
        from medo_compliance.controller.weighing_reservation import reserve_for_weighing
        res["reserved"] = reserve_for_weighing(work_order, res["item_code"], res["batch_no"], res["qty"])
    return res


@frappe.whitelist()
def return_to_staging(work_order=None, item_code=None, batch_no=None, qty=None, scanned_code=None):
    """Move ④: return leftover material from the Weighing Room back to Weighing Staging after a
    material is weighed (no label is printed for the return). Same flexible input as move ②.

    Draws down the WO's weighing reservation by the returned qty BEFORE posting the move -- exactly
    like a Delivery Note delivers against a Sales Order's reservation: it bumps the per-batch
    delivered_qty so the reserved stock becomes movable, and the SRE survives with a clean delivered
    audit (no cancellation). Then RE-RESERVES the returned qty in staging against the WO, so the
    drum stays earmarked for this WO in the shared staging area (the operator can later Unreserve it
    to release it back to the pool). Atomic: if the move fails the whole request rolls back."""
    cb = None
    if work_order:
        from medo_compliance.controller.weighing_reservation import reduce_for_weighing
        cb = lambda i, b, q: reduce_for_weighing(work_order, i, b, q)  # noqa: E731
    res = _transfer_between_stages(
        weighing_stage_warehouse(), staging_stage_warehouse(), item_code, batch_no, qty, scanned_code,
        on_resolved=cb,
    )
    if work_order and isinstance(res, dict) and res.get("stock_entry"):
        from medo_compliance.controller.weighing_reservation import reserve_for_staging
        res["reserved"] = reserve_for_staging(work_order, res["item_code"], res["batch_no"], res["qty"])
    return res
