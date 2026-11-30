"""Phase 2 of the batch-status redesign — inventory-status defaulting + server-side guard.

Status tracking applies to GMP items only (see INVENTORY_STATUS_DIMENSION_PLAN.md). New GMP
stock enters the ledger classified (default Quarantine; Blocked if supplier unapproved), and a
server-side guard requires GMP stock movements to carry a status on the direction-appropriate
field. The guard closes the phantom-stock hole that the client-only `mandatory_depends_on` cannot.

Enforcement is staged via Medo Settings.inventory_status_enforcement (Off / Warn / Enforce,
default Warn) so movements of not-yet-migrated ("Unclassified") stock keep working until the
Phase 5 migration classifies everything.
"""

import frappe
from frappe import _
from frappe.utils import flt

DEFAULT_ENTRY_STATUS = "Quarantine"

# Statuses a batch may carry to be usable in the manufacturing process. Spec
# (Work Orders Master Data workshop + Testing 03.06.26): "Material batches for
# production: we should only allow batches in status Released or Conditional
# Released. No other status should be allowed to be used for the manufacturing
# process." All materials must also be Released in the weighing/dispensing stage.
MANUFACTURING_STATUSES = ("Released", "Conditional Released")

# Stock Entry purposes that represent issuing/consuming materials for production.
MANUFACTURING_PURPOSES = ("Manufacture", "Material Transfer for Manufacture")


def emit_reclassification(batch_no, moves):
    """Realise inventory-status changes in the native stock ledger.

    `moves` is a list of dicts: {warehouse, from_status (None=Unclassified), to_status, qty}.
    Emits ONE flagged Material Transfer Stock Entry PER source status (a single SE must not
    span multiple source statuses, or the per-dimension negative-stock check trips). Returns
    the list of created Stock Entry names.

    IMPORTANT: callers must pre-validate each source has the qty against the LIVE ledger before
    calling this (ISC.validate_live_balances; system_reclassify derives moves from live balances).
    That guarantees no per-source Stock Entry fails mid-sequence, which makes the per-source commit
    below safe — the commit is required because ERPNext's in-transaction bin cache otherwise reports
    a stale balance to the next source's negative-stock check."""
    from collections import defaultdict

    item = frappe.db.get_value("Batch", batch_no, "item")
    if not item:
        return []
    uom = frappe.db.get_value("Item", item, "stock_uom")

    by_source = defaultdict(list)
    for m in moves:
        if flt(m["qty"]) > 0.0001 and m["from_status"] != m["to_status"]:
            by_source[m["from_status"]].append(m)

    se_names = []
    for _src, group in by_source.items():
        rows = [{
            "item_code": item, "qty": flt(m["qty"]),
            "s_warehouse": m["warehouse"], "t_warehouse": m["warehouse"],
            "uom": uom, "conversion_factor": 1, "use_serial_batch_fields": 1, "batch_no": batch_no,
            "inventory_status": m["from_status"] or None, "to_inventory_status": m["to_status"],
        } for m in group]
        company = frappe.db.get_value("Warehouse", rows[0]["s_warehouse"], "company") \
            or frappe.defaults.get_global_default("company")
        se = frappe.new_doc("Stock Entry")
        se.stock_entry_type = "Material Transfer"
        se.purpose = "Material Transfer"
        se.company = company
        se.set("items", rows)
        se.flags.from_inventory_status_change = True
        se.insert(ignore_permissions=True)
        se.submit()
        # Safe because callers pre-validate availability (see docstring): no SE here fails,
        # so this never leaves a partial state; the commit refreshes the bin cache so the
        # next source's negative-stock check sees this movement.
        frappe.db.commit()
        se_names.append(se.name)
    return se_names


def system_reclassify(batch_no, to_status):
    """Move ALL current ledger stock of a batch (any status, incl. Unclassified) to
    `to_status`, per warehouse. Used by the expiry/retest lifecycle scheduler so those moves
    land in the stock ledger (not the retired Batch Status Balance)."""
    bal = frappe.db.sql(
        """
        select warehouse, status, sum(q) qty from (
            select sle.warehouse warehouse, nullif(sle.inventory_status,'') status, sle.actual_qty q
            from `tabStock Ledger Entry` sle where sle.batch_no=%(b)s and sle.is_cancelled=0
            union all
            select sle.warehouse warehouse, nullif(sle.inventory_status,'') status, sbe.qty q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
            where sbe.batch_no=%(b)s and sle.is_cancelled=0 and (sle.batch_no is null or sle.batch_no='')
        ) t group by warehouse, status having sum(q) > 0.0001
        """,
        {"b": batch_no}, as_dict=True,
    )
    moves = [{"warehouse": r.warehouse, "from_status": r.status or None,
              "to_status": to_status, "qty": flt(r.qty)} for r in bal]
    return emit_reclassification(batch_no, moves)


# --- GMP determination: single source of truth ---------------------------
# Configured in Medo Settings.gmp_item_groups; matching is ANCESTOR-AWARE (an item
# is GMP if its item group, or any ancestor item group, is configured). This is the
# one canonical helper — purchase_order / purchase_receipt / item / medo_settings all
# defer to it so GMP scope is defined in exactly one place.

def configured_gmp_item_groups():
    """The item groups explicitly listed in Medo Settings.gmp_item_groups."""
    return {
        r.item_group
        for r in frappe.get_all(
            "BOM Item Group Filter",
            filters={"parenttype": "Medo Settings", "parentfield": "gmp_item_groups"},
            fields=["item_group"],
        )
        if r.item_group
    }


def gmp_item_groups():
    """All GMP item groups = configured groups + every descendant (ancestor-aware)."""
    from frappe.utils.nestedset import get_descendants_of

    expanded = set()
    for group in configured_gmp_item_groups():
        expanded.add(group)
        expanded.update(get_descendants_of("Item Group", group) or [])
    return expanded


def is_gmp_item_group(item_group):
    return bool(item_group) and item_group in gmp_item_groups()


def is_gmp_item(item_code):
    if not item_code:
        return False
    return is_gmp_item_group(frappe.get_cached_value("Item", item_code, "item_group"))


# --- R&D segregation ---------------------------------------------------------------------------
# R&D material must never reach a customer. It is identified three ways (any one suffices): the item
# flag custom_is_rnd, custom_category == "R&D", or an R&D item group. Stock kept in the configured
# R&D warehouse counts too, so even a mis-flagged item drawn from R&D is caught.
RND_ITEM_GROUPS = (
    "R&D", "R&D Finished product", "R&D Semi Finished product",
    "R&D Raw Materials", "R&D packaging materials",
)


def is_rnd_item(item_code):
    """True if the item is R&D (not for sale): custom_is_rnd, custom_category R&D, or an R&D group."""
    if not item_code:
        return False
    it = frappe.get_cached_value(
        "Item", item_code, ["custom_is_rnd", "custom_category", "item_group"], as_dict=True
    )
    if not it:
        return False
    return bool(it.custom_is_rnd) or (it.custom_category or "") == "R&D" \
        or (it.item_group or "") in RND_ITEM_GROUPS


def guard_rnd_shipment(doc, event=None):
    """Block R&D material from customer-facing sales/shipment docs (spec: Items workshop).

    Segregation previously relied on the R&D warehouse convention with NO hard stop, so R&D stock
    could be delivered or invoiced to a customer. This rejects any line whose ITEM is R&D, or whose
    stock is drawn from the R&D warehouse. Wired to Delivery Note / Sales Order / Sales Invoice.

    Always enforced -- a safety segregation rule, independent of the inventory-status rollout toggle
    (Off/Warn/Enforce). For an authorised exception, set doc.flags.allow_rnd_shipment before save."""
    if doc.flags.get("allow_rnd_shipment"):
        return
    rnd_wh = frappe.db.get_single_value("Medo Settings", "r_and_d_warehouse")
    offending = []
    for row in doc.get("items") or []:
        item_code = row.get("item_code")
        item_is_rnd = is_rnd_item(item_code)
        from_rnd_wh = bool(rnd_wh) and row.get("warehouse") == rnd_wh
        if item_is_rnd or from_rnd_wh:
            why = _("R&D item") if item_is_rnd else _("stock from the R&D warehouse")
            offending.append((row.idx, item_code, why))
    if offending:
        lines = "".join(
            _("<li>Row #{0}: {1} — {2}</li>").format(idx, frappe.bold(code), why)
            for idx, code, why in offending
        )
        frappe.throw(
            _("R&D material cannot be shipped or sold to a customer:<ul>{0}</ul>"
              "Remove these lines, or convert the item to Commercial first.").format(lines),
            title=_("R&D Segregation"),
        )


def entry_status(item_code):
    """The status freshly received GMP stock should carry, from the item's
    Item Group `custom_entry_status`, falling back to Quarantine."""
    item_group = frappe.get_cached_value("Item", item_code, "item_group")
    status = item_group and frappe.get_cached_value("Item Group", item_group, "custom_entry_status")
    return status or DEFAULT_ENTRY_STATUS


def enforcement_mode():
    """Off | Warn | Enforce (default Warn)."""
    return frappe.db.get_single_value("Medo Settings", "inventory_status_enforcement") or "Warn"


def _flag(doc, msg):
    mode = enforcement_mode()
    if mode == "Off":
        return
    if mode == "Enforce":
        frappe.throw(msg, title=_("Inventory Status Required"))
    else:  # Warn
        frappe.msgprint(msg, title=_("Inventory Status"), indicator="orange", alert=True)


def guard_stock_doc(doc, event=None):
    """For GMP lines, require the direction-appropriate inventory-status field is set.

    Stock Entry Detail: outgoing leg (s_warehouse) -> `inventory_status`; incoming leg
    (t_warehouse) -> `to_inventory_status`. Purchase Receipt Item / Delivery Note Item
    use the bare `inventory_status`. Behaviour governed by enforcement_mode()."""
    if enforcement_mode() == "Off":
        return
    # ISC-generated reclassification entries legitimately carry a blank from-status
    # when classifying not-yet-migrated ("Unclassified") legacy stock.
    if doc.flags.get("from_inventory_status_change"):
        return

    for row in doc.get("items") or []:
        if not is_gmp_item(row.get("item_code")):
            continue

        missing = []
        if doc.doctype == "Stock Entry":
            if row.get("s_warehouse") and not row.get("inventory_status"):
                missing.append(_("From Inventory Status"))
            if row.get("t_warehouse") and not row.get("to_inventory_status"):
                missing.append(_("To Inventory Status"))
        else:  # Purchase Receipt, Delivery Note, ...
            if not row.get("inventory_status"):
                missing.append(_("Inventory Status"))

        if missing:
            _flag(
                doc,
                _("Row #{0}: GMP item {1} requires {2}.").format(
                    row.idx, frappe.bold(row.get("item_code")), ", ".join(missing)
                ),
            )


def usable_statuses(item_code):
    """Statuses a given item's stock may carry to be used for production. Normally
    Released / Conditional Released; items flagged custom_allow_quarantine_for_production
    (e.g. Paroxetine, which the spec allows to be requested while still in Quarantine)
    may additionally be drawn from Quarantine."""
    statuses = list(MANUFACTURING_STATUSES)
    if item_code and frappe.get_cached_value("Item", item_code, "custom_allow_quarantine_for_production"):
        statuses.append("Quarantine")
    return tuple(statuses)


def releasable_qty(batch_no, warehouse=None, statuses=None, include_unclassified=False):
    """Qty of a batch that is usable for production, read from the native stock ledger.
    `statuses` defaults to MANUFACTURING_STATUSES; pass usable_statuses(item) to include
    the per-item Quarantine exception. With `include_unclassified`, also counts not-yet-migrated
    (NULL/blank-status) legacy stock -- used by the batch pickers during the staged rollout so
    they don't go empty before classification; never loosens the actual consumption guard.
    Resolves direct-batch and bundle-based SLEs. If `warehouse` is None, sums across warehouses."""
    if not batch_no:
        return 0.0
    statuses = tuple(statuses) if statuses else MANUFACTURING_STATUSES
    placeholders = ", ".join(["%s"] * len(statuses))
    status_clause = f"sle.inventory_status in ({placeholders})"
    if include_unclassified:
        status_clause = f"({status_clause} or sle.inventory_status is null or sle.inventory_status = '')"
    wh_clause = "and sle.warehouse = %s" if warehouse else ""
    params = list(statuses) + ([warehouse] if warehouse else [])
    qty = frappe.db.sql(
        f"""
        select sum(q) from (
            select sle.actual_qty as q
            from `tabStock Ledger Entry` sle
            where sle.batch_no = %s and sle.is_cancelled = 0
              and {status_clause} {wh_clause}
            union all
            select sbe.qty as q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            where sbe.batch_no = %s and sle.is_cancelled = 0
              and {status_clause} {wh_clause}
              and (sle.batch_no is null or sle.batch_no = '')
        ) t
        """,
        [batch_no] + params + [batch_no] + params,
    )
    return flt(qty[0][0]) if qty and qty[0][0] else 0.0


def asl_container_size(item_code, batch_no=None):
    """Container size (qty per drum) for an item, from the Approved Supplier List
    (Supplier Status.custom_container_size) -- the authoritative source per the FAL
    Release-of-Batches spec ("Quantity (in containers) (container size from ASL)").

    Resolves the approved Supplier Status for the item, preferring the one whose manufacturer
    matches the batch. Falls back to the qty-per-drum recorded at receipt (Received Container
    Detail) so lots received before an ASL container size was set still resolve. 0 if unknown."""
    if not item_code:
        return 0.0
    candidates = frappe.get_all(
        "Supplier Status",
        filters={"based_on_value": item_code, "custom_estatus_": "Approved", "docstatus": ["!=", 2]},
        fields=["custom_container_size", "custom_manufacturer"],
    )

    def _size(raw):
        # custom_container_size is a free-text Data field -- accept "10", "10.5", "25 KG".
        import re
        m = re.search(r"[-+]?\d*\.?\d+", str(raw or ""))
        return flt(m.group()) if m else 0.0

    def first_size(rows):
        for r in rows:
            s = _size(r.get("custom_container_size"))
            if s > 0:
                return s
        return 0.0

    manufacturer = frappe.db.get_value("Batch", batch_no, "custom_manufacturer") if batch_no else None
    size = first_size([c for c in candidates if c.get("custom_manufacturer") == manufacturer]) if manufacturer else 0.0
    if not size:
        size = first_size(candidates)
    if not size and batch_no:
        # Fallback: the per-drum qty captured at goods receipt.
        size = flt(frappe.db.get_value("Received Container Detail", {"lot_no": batch_no}, "container_quantity"))
    return size


def containers_for_qty(qty, item_code, batch_no=None):
    """Number of containers a quantity occupies = ceil(qty / ASL container size). 0 when the
    container size is unknown (so callers can render a blank rather than a misleading 1)."""
    import math
    size = asl_container_size(item_code, batch_no)
    if size <= 0 or flt(qty) <= 0:
        return 0
    return int(math.ceil(flt(qty) / size))


def dominant_usable_status(batch_no, warehouse, item_code):
    """The usable status (Released / Conditional Released / Quarantine-if-flagged) under which
    a batch currently holds stock in `warehouse`, preferring the order in usable_statuses().
    Used to stamp the correct inventory-status dimension on a dispensing transfer so the
    per-dimension balance check and the manufacturing-status guard both pass. None if empty."""
    for status in usable_statuses(item_code):
        if releasable_qty(batch_no, warehouse, (status,)) > 0.0001:
            return status
    return None


def item_status_qty(item_code, warehouse, status):
    """Ledger balance of `item_code` in `warehouse` under one inventory status. This is
    exactly the bucket the per-dimension negative-stock check nets (per item + warehouse
    + status, across batches), so it decides whether a consumption row can post under
    that status. Bundle SLEs carry the item/warehouse/status on the SLE itself, so no
    bundle join is needed at item level."""
    qty = frappe.db.sql(
        """
        select sum(sle.actual_qty)
        from `tabStock Ledger Entry` sle
        where sle.item_code = %s and sle.warehouse = %s
          and sle.inventory_status = %s and sle.is_cancelled = 0
        """,
        (item_code, warehouse, status),
    )
    return flt(qty[0][0]) if qty and qty[0][0] else 0.0


def consumption_status(row):
    """Status to stamp on a Manufacture consumption leg. A hardcoded 'Released' breaks as
    soon as WIP holds Conditional Released (or Quarantine-exception) stock: the
    per-dimension negative-stock check fails on the Released bucket at submit. Prefer the
    row's own batch's dominant usable status; for bundle rows pick the first usable
    status whose (item, warehouse) bucket covers the row qty, else the largest bucket;
    fallback Released."""
    item_code, warehouse = row.get("item_code"), row.get("s_warehouse")
    if row.get("batch_no"):
        status = dominant_usable_status(row.get("batch_no"), warehouse, item_code)
        if status:
            return status
    need = flt(row.get("qty"))
    best, best_qty = None, 0.0
    for status in usable_statuses(item_code):
        qty = item_status_qty(item_code, warehouse, status)
        if need > 0 and qty + 1e-6 >= need:
            return status
        if qty > best_qty:
            best, best_qty = status, qty
    return best or "Released"


def guard_manufacturing_consumption_status(doc, event=None):
    """GMP raw materials issued/consumed for production must come from Released or
    Conditional Released stock. Applies to Stock Entry purposes 'Manufacture' and
    'Material Transfer for Manufacture' (the issue-to-WIP and consumption legs).

    Plain warehouse-to-warehouse Material Transfers (airlock -> staging -> weighing
    room) are NOT guarded here. Behaviour is staged via enforcement_mode()."""
    if enforcement_mode() == "Off":
        return
    if doc.flags.get("from_inventory_status_change"):
        return
    purpose = doc.get("purpose") or doc.get("stock_entry_type")
    if purpose not in MANUFACTURING_PURPOSES:
        return

    for row in doc.get("items") or []:
        if not row.get("s_warehouse"):
            continue  # only outgoing (issued/consumed) legs
        if row.get("is_finished_item") or row.get("is_scrap_item") or row.get("secondary_item_type"):  # v16: secondary_item_type
            continue
        if not is_gmp_item(row.get("item_code")):
            continue
        status = row.get("inventory_status")
        allowed = usable_statuses(row.get("item_code"))
        if status and status not in allowed:
            _flag(
                doc,
                _("Row #{0}: item {1} cannot be used for production from status {2}. "
                  "Only {3} stock may be consumed for the manufacturing process.").format(
                    row.idx,
                    frappe.bold(row.get("item_code")),
                    frappe.bold(status),
                    " or ".join(allowed),
                ),
            )


# ---------------------------------------------------------------------------
# Defaulting hooks (set the status field for GMP lines when the user/code didn't)
# ---------------------------------------------------------------------------

def default_purchase_receipt_status(doc, event=None):
    """GMP receipt lines default to the item entry status (Quarantine). The
    Blocked-when-supplier-unapproved decision is applied in purchase_receipt.py."""
    for row in doc.get("items") or []:
        if is_gmp_item(row.get("item_code")) and not row.get("inventory_status"):
            row.inventory_status = entry_status(row.item_code)
        if row.get("rejected_qty") and is_gmp_item(row.get("item_code")) and not row.get("rejected_inventory_status"):
            row.rejected_inventory_status = entry_status(row.item_code)


# ---------------------------------------------------------------------------
# Transfers: the status follows the batch (FAL feedback #15)
# ---------------------------------------------------------------------------

def batch_status_balances(batch_no, warehouse):
    """{status: qty} a batch holds in `warehouse`, per inventory status, from the live stock
    ledger (direct-batch and bundle SLEs). Unclassified legacy stock is keyed ''."""
    if not (batch_no and warehouse):
        return {}
    rows = frappe.db.sql(
        """
        select status, sum(q) qty from (
            select ifnull(sle.inventory_status, '') status, sle.actual_qty q
            from `tabStock Ledger Entry` sle
            where sle.batch_no = %(b)s and sle.warehouse = %(w)s and sle.is_cancelled = 0
            union all
            select ifnull(sle.inventory_status, '') status, sbe.qty q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            where sbe.batch_no = %(b)s and sle.warehouse = %(w)s and sle.is_cancelled = 0
              and (sle.batch_no is null or sle.batch_no = '')
        ) t group by status having sum(q) > 0.0001
        """,
        {"b": batch_no, "w": warehouse}, as_dict=True,
    )
    return {r.status: flt(r.qty) for r in rows}


def _row_batches(row):
    """[(batch_no, stock qty)] a Stock Entry row moves: its batch_no, else its bundle's batches."""
    qty = flt(row.get("transfer_qty")) or flt(row.get("qty")) * flt(row.get("conversion_factor") or 1)
    if row.get("batch_no"):
        return [(row.batch_no, qty)]
    bundle = row.get("serial_and_batch_bundle")
    if bundle:
        return [(e.batch_no, abs(flt(e.qty))) for e in frappe.get_all(
            "Serial and Batch Entry", filters={"parent": bundle}, fields=["batch_no", "qty"]) if e.batch_no]
    return []


def _is_transfer_row(row):
    return bool(row.get("s_warehouse") and row.get("t_warehouse"))


@frappe.whitelist()
def get_batch_statuses(batch_no, warehouse):
    """Statuses (with qty) a batch holds in a warehouse -- the Stock Entry row fills its
    status from this and may only choose among these when the batch holds more than one."""
    bal = batch_status_balances(batch_no, warehouse)
    return [{"status": st, "qty": q} for st, q in sorted(bal.items(), key=lambda x: -x[1]) if st]


# ---------------------------------------------------------------------------
# System-decided statuses on every stock document (FAL feedback 24-09 #4 / #15)
# ---------------------------------------------------------------------------
# A user never types an inventory status that the system can derive. Status CHANGES go through
# an Inventory Status Change (QC/QP, e-signature) or the expiry/retest scheduler, whose entries
# carry flags.from_inventory_status_change and are exempt. Everything else is decided here:
#   - outgoing leg (stock leaves a warehouse): the status the batch holds there
#   - transfer: target = source (a move never changes status)
#   - new stock (incoming only): the item's entry status (Quarantine); a MORE restrictive
#     Blocked / Rejected is allowed (e.g. receipt from a non-approved supplier)
#   - Stock Reconciliation: must match what the batch holds in that warehouse

RESTRICTIVE_STATUSES = ("Blocked", "Rejected")

# doctype -> list of legs: (warehouse field, status field, direction, paired target status field)
_STATUS_LEGS = {
    "Stock Entry": [("s_warehouse", "inventory_status", "out", "to_inventory_status"),
                    ("t_warehouse", "to_inventory_status", "in", None)],
    "Purchase Receipt": [("from_warehouse", "from_inventory_status", "out", "inventory_status"),
                         ("warehouse", "inventory_status", "in", None),
                         ("rejected_warehouse", "rejected_inventory_status", "in", None)],
    "Purchase Invoice": [("from_warehouse", "from_inventory_status", "out", "inventory_status"),
                         ("warehouse", "inventory_status", "in", None),
                         ("rejected_warehouse", "rejected_inventory_status", "in", None)],
    "Delivery Note": [("warehouse", "inventory_status", "out", "to_inventory_status"),
                      ("target_warehouse", "to_inventory_status", "in", None)],
    "Sales Invoice": [("warehouse", "inventory_status", "out", "to_inventory_status"),
                      ("target_warehouse", "to_inventory_status", "in", None)],
}


def _changes_stock(doc):
    if doc.doctype in ("Purchase Invoice", "Sales Invoice"):
        return bool(doc.get("update_stock"))
    return True


def _resolve_out_status(row, warehouse, current):
    """Source status for stock leaving `warehouse`: the one status the row's batch(es) hold
    there; if several, a held current choice, else a usable status covering the qty, else the
    largest. None when no batch can be read (the native item-level check still applies)."""
    batches = _row_batches(row)
    if not batches:
        return None
    held = None
    for batch_no, _q in batches:
        st = {k for k in batch_status_balances(batch_no, warehouse) if k}
        held = st if held is None else (held & st)
    if not held:
        return None
    if len(held) == 1:
        return next(iter(held))
    if current in held:
        return current
    batch_no, qty = batches[0]
    bal = batch_status_balances(batch_no, warehouse)
    for st in usable_statuses(row.get("item_code")):
        if st in held and bal.get(st, 0) + 1e-6 >= qty:
            return st
    return max(held, key=lambda st: bal.get(st, 0))


def _allowed_incoming(item_code):
    return (entry_status(item_code),) + RESTRICTIVE_STATUSES


def enforce_system_statuses(doc, event=None):
    """Set the system-decided inventory status on every GMP stock row (see block comment).
    Overwrites user-typed values that contradict the ledger and says so; the matching guard
    (guard_status_integrity) then checks the result."""
    if doc.flags.get("from_inventory_status_change") or not _changes_stock(doc):
        return
    if doc.doctype == "Stock Reconciliation":
        return _enforce_reconciliation_status(doc)
    legs = _STATUS_LEGS.get(doc.doctype)
    if not legs:
        return
    corrected = []
    for row in doc.get("items") or []:
        item = row.get("item_code")
        if not is_gmp_item(item):
            continue
        has_out = any(d == "out" and row.get(w) for w, _f, d, _p in legs)
        for wh_field, st_field, direction, pair in legs:
            if not row.get(wh_field):
                continue
            # skip legs that don't apply to this row/leg combination
            if direction == "in" and has_out and doc.doctype != "Stock Entry":
                continue
            before = row.get(st_field)
            if direction == "out":
                status = _resolve_out_status(row, row.get(wh_field), before)
                if status:
                    row.set(st_field, status)
                if pair and row.get(_pair_warehouse(doc.doctype, pair)):
                    row.set(pair, row.get(st_field))
            elif not has_out:   # new stock arriving
                if before not in _allowed_incoming(item):
                    row.set(st_field, entry_status(item))
            if row.get(st_field) != before and before:
                corrected.append(_("Row #{0} {1}: {2} -> {3}").format(
                    row.idx, row.get("item_code"), before, row.get(st_field)))
    if corrected:
        frappe.msgprint(
            _("Inventory status is set by the system (stock moves never change status; use an "
              "Inventory Status Change). Corrected:<br>{0}").format("<br>".join(corrected)),
            title=_("Inventory Status Corrected"), indicator="orange", alert=True,
        )


def _pair_warehouse(doctype, pair_field):
    """Warehouse field of the target leg paired with an outgoing leg."""
    for wh_field, st_field, direction, _p in _STATUS_LEGS.get(doctype, []):
        if st_field == pair_field and direction == "in":
            return wh_field
    return None


def _enforce_reconciliation_status(doc):
    for row in doc.get("items") or []:
        if not (is_gmp_item(row.get("item_code")) and row.get("warehouse") and row.get("batch_no")):
            continue
        held = [k for k in batch_status_balances(row.batch_no, row.warehouse) if k]
        if not held:
            if row.get("inventory_status") not in _allowed_incoming(row.item_code):
                row.inventory_status = entry_status(row.item_code)
        elif row.get("inventory_status") not in held:
            if len(held) == 1:
                row.inventory_status = held[0]
            else:
                frappe.throw(_(
                    "Row #{0}: batch {1} holds several statuses in {2} ({3}). Reconcile each "
                    "status on its own row with one of those statuses."
                ).format(row.idx, frappe.bold(row.batch_no), row.warehouse, ", ".join(held)))


def guard_status_integrity(doc, event=None):
    """Server-side backstop for enforce_system_statuses on every stock document:
    - a transfer keeps its status (target = source);
    - new stock arrives only as the entry status or a more restrictive one;
    - a batch leaving a warehouse must hold the qty under the row's status there (per batch;
      the native dimension check nets per item ACROSS batches). Multi-batch bundle rows on
      production/issue legs keep the native item-level check only."""
    if doc.flags.get("from_inventory_status_change") or not _changes_stock(doc):
        return
    if enforcement_mode() == "Off":
        return
    legs = _STATUS_LEGS.get(doc.doctype)
    if not legs:
        return
    moved = {}
    for row in doc.get("items") or []:
        item = row.get("item_code")
        if not is_gmp_item(item):
            continue
        outs = [(w, f, p) for w, f, d, p in legs if d == "out" and row.get(w)]
        for wh_field, st_field, pair in outs:
            src = row.get(st_field) or ""
            pair_wh = _pair_warehouse(doc.doctype, pair) if pair else None
            if pair_wh and row.get(pair_wh) and (row.get(pair) or "") != src:
                _flag(doc, _(
                    "Row #{0}: a transfer cannot change the inventory status ({1} to {2}) of item {3}. "
                    "Use an Inventory Status Change to change a batch's status."
                ).format(row.idx, frappe.bold(src or _("blank")), frappe.bold(row.get(pair) or _("blank")),
                         frappe.bold(item)))
            batches = _row_batches(row)
            is_transfer = bool(pair_wh and row.get(pair_wh))
            if not src or not batches or (len(batches) > 1 and not is_transfer):
                continue
            for batch_no, qty in batches:
                key = (batch_no, row.get(wh_field), src)
                moved[key] = moved.get(key, 0.0) + qty
        if not outs:
            for wh_field, st_field, direction, _p in legs:
                if direction == "in" and row.get(wh_field) and row.get(st_field) \
                        and row.get(st_field) not in _allowed_incoming(item):
                    _flag(doc, _(
                        "Row #{0}: new stock of {1} can only be received as {2}, not {3}. "
                        "Release it afterwards with an Inventory Status Change."
                    ).format(row.idx, frappe.bold(item), " / ".join(_allowed_incoming(item)),
                             frappe.bold(row.get(st_field))))
    for (batch_no, warehouse, status), qty in moved.items():
        held = batch_status_balances(batch_no, warehouse)
        if qty - held.get(status, 0.0) > 0.0001:
            _flag(doc, _(
                "Batch {0} holds only {1} under status {2} in {3}, but {4} is being moved. "
                "It holds: {5}."
            ).format(frappe.bold(batch_no), flt(held.get(status, 0.0), 3), frappe.bold(status),
                     warehouse, flt(qty, 3),
                     ", ".join("{0} {1}".format(flt(q, 3), st or _("Unclassified"))
                               for st, q in held.items()) or _("nothing")))


def default_stock_entry_status(doc, event=None):
    """Classify GMP Stock Entry lines:
    - incoming legs (t_warehouse): default `to_inventory_status` = Quarantine (received/produced)
    - Manufacture consumption (raw material, s_warehouse only): default `inventory_status`
      to the usable status the stock actually sits under in WIP (see consumption_status)
    Transfers and every other leg are then decided by enforce_system_statuses."""
    if doc.flags.get("from_inventory_status_change"):
        return  # ISC sets statuses explicitly on its reclassification lines
    is_manufacture = doc.get("purpose") == "Manufacture" or doc.get("stock_entry_type") == "Manufacture"
    for row in doc.get("items") or []:
        if not is_gmp_item(row.get("item_code")):
            continue
        incoming = bool(row.get("t_warehouse"))
        outgoing = bool(row.get("s_warehouse"))

        if incoming and not outgoing and not row.get("to_inventory_status"):
            row.to_inventory_status = entry_status(row.item_code)
        # Manufacture consumes usable (Released / Conditional Released / flagged-Quarantine) stock
        if is_manufacture and outgoing and not incoming and not row.get("is_finished_item") \
                and not row.get("inventory_status"):
            row.inventory_status = consumption_status(row)
