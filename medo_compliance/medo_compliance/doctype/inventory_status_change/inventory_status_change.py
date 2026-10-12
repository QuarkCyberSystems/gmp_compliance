import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, now_datetime
from frappe.utils.nestedset import get_ancestors_of

# child table column -> target Batch Status
STATUS_COLUMNS = {
    "quarantine": "Quarantine",
    "released": "Released",
    "blocked": "Blocked",
    "rejected": "Rejected",
    "conditional_released": "Conditional Released",
}

# statuses that require a remark per FAL workshop minutes 02.10.2024
REMARK_MANDATORY_STATUSES = ("Rejected", "Blocked", "Conditional Released")


class InventoryStatusChange(Document):
    def validate(self):
        self.set_reference_quantities()
        self.set_customer_details()

        for row in self.table_tixd or []:
            moved = 0
            for fieldname, to_status in STATUS_COLUMNS.items():
                qty = flt(row.get(fieldname))
                if qty < 0:
                    frappe.throw(
                        _("Row #{0}: {1} quantity cannot be negative").format(row.idx, to_status)
                    )
                moved += qty

            if moved > flt(row.qty):
                frappe.throw(
                    _(
                        "Row #{0}: total quantity to move ({1}) is higher than the available {2} quantity ({3})"
                    ).format(row.idx, moved, row.current_status, row.qty)
                )

        self.validate_mandatory_remarks()
        self.validate_batch_dates()

    def _changed_batch_dates(self):
        """Dates on this ISC that differ from the batch, as {batch_field: new value}."""
        if not self.batch_no:
            return {}
        changed = {}
        for isc_field, batch_field in (
            ("manufacturing_date", "manufacturing_date"),
            ("expiry_date", "expiry_date"),
            ("retesting_date", "custom_retesting_date"),
        ):
            value = self.get(isc_field)
            if value and str(value) != str(frappe.db.get_value("Batch", self.batch_no, batch_field) or ""):
                changed[batch_field] = value
        return changed

    def validate_batch_dates(self):
        # Only police dates this ISC actually changes: some legacy batches already hold
        # inconsistent dates and must not block unrelated status moves.
        if not self._changed_batch_dates():
            return

        mfg, expiry, retest = (
            getdate(self.manufacturing_date) if self.manufacturing_date else None,
            getdate(self.expiry_date) if self.expiry_date else None,
            getdate(self.retesting_date) if self.retesting_date else None,
        )
        if mfg and expiry and expiry <= mfg:
            frappe.throw(_("Expiry Date must be after the Manufacturing Date"))
        if mfg and retest and retest < mfg:
            frappe.throw(_("Retesting Date cannot be before the Manufacturing Date"))
        if retest and expiry and retest > expiry:
            frappe.throw(_("Retesting Date cannot be after the Expiry Date"))

        if not self.remarks:
            frappe.throw(
                _("Remarks are mandatory when changing the batch's manufacturing, expiry or retesting date"),
                title=_("Remarks Required"),
            )

    def validate_mandatory_remarks(self):
        if self.remarks:
            return

        for row in self.table_tixd or []:
            for fieldname, to_status in STATUS_COLUMNS.items():
                if to_status in REMARK_MANDATORY_STATUSES and flt(row.get(fieldname)) > 0:
                    frappe.throw(
                        _("Remarks are mandatory when changing status to {0} (row #{1})").format(
                            to_status, row.idx
                        ),
                        title=_("Remarks Required"),
                    )

    def set_reference_quantities(self):
        if not self.batch_no:
            return

        batch = frappe.db.get_value(
            "Batch",
            self.batch_no,
            ["item", "reference_doctype", "reference_name"],
            as_dict=True,
        )
        if not batch:
            return

        order_qty = produced_received = 0

        work_order = None
        if batch.reference_doctype == "Work Order":
            work_order = batch.reference_name
        elif batch.reference_doctype == "Stock Entry":
            work_order = frappe.db.get_value("Stock Entry", batch.reference_name, "work_order")

        if work_order:
            order_qty, produced_received = frappe.db.get_value(
                "Work Order", work_order, ["qty", "produced_qty"]
            )
        elif batch.reference_doctype == "Purchase Receipt":
            pr_items = frappe.get_all(
                "Purchase Receipt Item",
                filters={"parent": batch.reference_name, "item_code": batch.item},
                fields=["qty", "purchase_order_item"],
            )
            produced_received = sum(flt(d.qty) for d in pr_items)
            po_items = {d.purchase_order_item for d in pr_items if d.purchase_order_item}
            for po_item in po_items:
                order_qty += flt(frappe.db.get_value("Purchase Order Item", po_item, "qty"))

        self.order_quantity = flt(order_qty)
        self.produced_received_qty = flt(produced_received)

        from erpnext.stock.doctype.batch.batch import get_batch_qty

        self.actual_qty = sum(flt(d.get("qty")) for d in get_batch_qty(batch_no=self.batch_no) or [])

    def set_customer_details(self):
        if not self.batch_no:
            return

        customer = frappe.db.get_value("Batch", self.batch_no, "custom_customer_name")
        if customer:
            self.customer_number = customer
            self.customer_name = frappe.db.get_value("Customer", customer, "customer_name") or customer

    def before_submit(self):
        self.validate_live_balances()
        self.validate_transition_rules()
        self.set_signature_details()
        self.update_batch_dates()

    def _live_balances(self):
        """Current per-(warehouse, status) qty for this batch from the stock ledger.
        Key status is 'Unclassified' for null. This is the authoritative state AT SUBMIT,
        independent of the (possibly stale) grid the form was loaded with."""
        rows = frappe.db.sql(
            """
            select warehouse, coalesce(nullif(status,''),'Unclassified') status, sum(q) qty from (
                select sle.warehouse, sle.inventory_status status, sle.actual_qty q
                from `tabStock Ledger Entry` sle where sle.batch_no=%(b)s and sle.is_cancelled=0
                union all
                select sle.warehouse, sle.inventory_status status, sbe.qty q
                from `tabStock Ledger Entry` sle
                join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
                where sbe.batch_no=%(b)s and sle.is_cancelled=0 and (sle.batch_no is null or sle.batch_no='')
            ) t group by warehouse, status
            """,
            {"b": self.batch_no}, as_dict=True,
        )
        return {(r.warehouse, r.status): flt(r.qty) for r in rows}

    def validate_live_balances(self):
        """Re-validate every row's total move against the LIVE ledger (not the grid snapshot),
        so a form loaded before the stock changed cannot over-move / create phantom negatives."""
        live = self._live_balances()
        moved = {}
        for row in self.table_tixd or []:
            total = sum(flt(row.get(f)) for f in STATUS_COLUMNS)
            if total <= 0:
                continue
            key = (row.warehouse, row.current_status or "Unclassified")
            moved[key] = moved.get(key, 0) + total
        for (warehouse, status), qty in moved.items():
            available = live.get((warehouse, status), 0)
            if qty - available > 0.0001:
                frappe.throw(
                    _(
                        "Inventory has changed since this form was opened. {0} stock of batch {1} in "
                        "{2} now holds {3}, but you are trying to move {4}. Please reopen the batch and retry."
                    ).format(status, frappe.bold(self.batch_no), warehouse, available, qty),
                    title=_("Stale Inventory Status Change"),
                )

    def set_signature_details(self):
        user = frappe.session.user
        self.username = user
        self.full_name = frappe.db.get_value("User", user, "full_name")
        self.job_title = frappe.db.get_value("Employee", {"user_id": user}, "designation")
        self.signature_timestamp = now_datetime()

    def update_batch_dates(self):
        """The dates are fetched from the batch but remain user-editable (FAL
        workshop minutes); a submitted change is written back to the batch.
        The fields use fetch_if_empty so a user's edit survives draft saves;
        picking a batch reloads them via get_batch_details."""
        changed = self._changed_batch_dates()
        if changed:
            batch = frappe.get_doc("Batch", self.batch_no)
            batch.update(changed)
            batch.flags.allow_batch_date_change = True  # the controlled path (guard_batch_dates)
            batch.save(ignore_permissions=True)

    def validate_transition_rules(self):
        item_groups = self.get_item_group_with_ancestors()
        user_roles = set(frappe.get_roles())

        for row in self.table_tixd or []:
            # "Unclassified" (blank) source = first-time classification of legacy stock
            # that predates the dimension; not a governed transition, so skip the matrix.
            if not row.current_status:
                continue
            for fieldname, to_status in STATUS_COLUMNS.items():
                if flt(row.get(fieldname)) <= 0:
                    continue

                rules = frappe.get_all(
                    "Inventory Status Transition Rule",
                    filters={
                        "from_status": row.current_status,
                        "to_status": to_status,
                        "item_group": ["in", item_groups],
                        "active": 1,
                    },
                    pluck="role",
                )

                if not rules:
                    frappe.throw(
                        _(
                            "Row #{0}: status change from {1} to {2} is not permitted for item group {3}. "
                            "See the Inventory Status Transition Rule list for the allowed transitions."
                        ).format(row.idx, row.current_status, to_status, item_groups[0]),
                        title=_("Transition Not Allowed"),
                    )

                if not user_roles.intersection(rules):
                    frappe.throw(
                        _(
                            "Row #{0}: you are not authorized to change status from {1} to {2} "
                            "for item group {3}. This transition requires one of these roles: {4}"
                        ).format(
                            row.idx,
                            row.current_status,
                            to_status,
                            item_groups[0],
                            ", ".join(sorted(set(rules))),
                        ),
                        title=_("Not Authorized"),
                    )

    def get_item_group_with_ancestors(self):
        item_group = frappe.db.get_value("Item", self.item, "item_group")
        if not item_group:
            frappe.throw(_("Item Group could not be determined for item {0}").format(self.item))

        return [item_group] + (get_ancestors_of("Item Group", item_group) or [])

    def on_submit(self):
        # The status change is realised as a movement in the native stock ledger
        # (Inventory Status dimension), not by editing a parallel Batch Status Balance.
        moves = self.create_reclassification_stock_entry()
        # Print a status label per affected container so the physical drums carry their new
        # status (Released/Blocked/...). This is what makes per-container status work without
        # tracking individual containers: the label (with container_inventory_status) becomes
        # the drum's status token, read by the dispensing scan.
        if moves:
            self.print_status_labels(moves)

    def create_reclassification_stock_entry(self):
        """Realise the status change in the native stock ledger via one or more Material
        Transfer Stock Entries (same warehouse, `inventory_status`=from, `to_inventory_status`=to).
        ERPNext's stock ledger does the accounting; validate_negative_stock enforces that you
        cannot release more than exists in the source status."""
        from medo_compliance.controller.inventory_status import emit_reclassification

        moves = []
        for row in self.table_tixd or []:
            if flt(row.qty) <= 0:
                continue
            for fieldname, to_status in STATUS_COLUMNS.items():
                move_qty = flt(row.get(fieldname))
                if move_qty <= 0 or to_status == row.current_status:
                    continue
                # current_status may be blank ("Unclassified") for legacy stock.
                moves.append({"warehouse": row.warehouse, "from_status": row.current_status or None,
                              "to_status": to_status, "qty": move_qty})

        se_names = emit_reclassification(self.batch_no, moves)
        if not se_names:
            return moves
        self.db_set("stock_entry", se_names[0])
        frappe.msgprint(
            _("Inventory status updated via Stock Entry {0}.").format(
                ", ".join(frappe.utils.get_link_to_form("Stock Entry", n) for n in se_names)
            ),
            alert=True,
        )
        return moves

    def _container_size(self):
        """Container size (qty per drum) for this batch, from the Approved Supplier List
        (Supplier Status.custom_container_size) per the Release-of-Batches spec, falling back to
        the qty-per-drum recorded at receipt. Used to derive how many status labels to print,
        and kept in sync with the ISC change report's 'Qty (Containers)' column (same source).
        0 -> one label for the whole qty."""
        from medo_compliance.controller.inventory_status import asl_container_size
        return asl_container_size(self.item, self.batch_no)

    def print_status_labels(self, moves):
        """Print status labels for this change. Moves are aggregated by target status (so one
        change that sets several statuses prints one set per status), and each label carries
        container_inventory_status = the new status -- so a scan at dispensing reads the drum's
        status. Count = qty / container size (derived); falls back to one label if size unknown."""
        import math
        from collections import defaultdict
        from medo_compliance.controller.label_tracker import print_labels

        size = self._container_size()
        qty_by_status = defaultdict(float)
        wh_by_status = {}
        for m in moves:
            status = m.get("to_status")
            qty = flt(m.get("qty"))
            if qty <= 0 or not status:
                continue
            qty_by_status[status] += qty
            wh_by_status.setdefault(status, m.get("warehouse"))

        for status, qty in qty_by_status.items():
            count = max(1, int(math.ceil(qty / size))) if size else 1
            print_labels(
                reference_doctype="Inventory Status Change",
                reference_name=self.name,
                label_type="Batch Release",
                count=count,
                batch=self.batch_no,
                item_code=self.item,
                qty_per=size or qty,
                uom=self.uom,
                container_inventory_status=status,
                mark_rest=0,
                data={
                    "item_name": self.item_description or self.item,
                    "batch": self.batch_no,
                    "status": status,
                    "warehouse": wh_by_status.get(status),
                    "changed_by": frappe.session.user,
                },
            )

    def on_cancel(self):
        if self.get("stock_entry") and frappe.db.exists("Stock Entry", self.stock_entry):
            se = frappe.get_doc("Stock Entry", self.stock_entry)
            if se.docstatus == 1:
                se.flags.from_inventory_status_change = True
                se.cancel()
        # The status labels printed on submit no longer describe the drums -- cancel them so
        # a scan at dispensing rejects them instead of honouring a rolled-back status.
        from medo_compliance.controller.label_tracker import cancel_label_sets
        cancel_label_sets("Inventory Status Change", self.name)


@frappe.whitelist()
def get_batch_details(batch_no):
    """Quantities and customer info shown on the form as soon as a batch is picked."""
    doc = frappe.new_doc("Inventory Status Change")
    doc.batch_no = batch_no
    doc.set_reference_quantities()
    doc.set_customer_details()
    dates = frappe.db.get_value(
        "Batch", batch_no, ["manufacturing_date", "expiry_date", "custom_retesting_date"], as_dict=True
    ) or {}
    return {
        "order_quantity": doc.order_quantity,
        "produced_received_qty": doc.produced_received_qty,
        "actual_qty": doc.actual_qty,
        "customer_name": doc.customer_name,
        "customer_number": doc.customer_number,
        # The date fields are fetch_if_empty (so edits survive saves); reload them
        # explicitly when a different batch is picked.
        "manufacturing_date": dates.get("manufacturing_date"),
        "expiry_date": dates.get("expiry_date"),
        "retesting_date": dates.get("custom_retesting_date"),
    }


@frappe.whitelist()
def get_table(batch_no):
    """Current per-(warehouse, status) balances for the batch, read from the native
    stock ledger (Inventory Status dimension). Resolves both direct-batch SLEs and
    bundle-based SLEs (this site tracks batches via Serial and Batch Bundles). A blank
    status row = not-yet-classified ('Unclassified') legacy stock."""
    if not batch_no:
        return []
    uom = frappe.db.get_value("Item", frappe.db.get_value("Batch", batch_no, "item"), "stock_uom")
    rows = frappe.db.sql(
        """
        select warehouse, status, sum(qty) as qty from (
            select sle.warehouse as warehouse, nullif(sle.inventory_status, '') as status, sle.actual_qty as qty
            from `tabStock Ledger Entry` sle
            where sle.batch_no = %(b)s and sle.is_cancelled = 0
            union all
            select sle.warehouse as warehouse, nullif(sle.inventory_status, '') as status, sbe.qty as qty
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            where sbe.batch_no = %(b)s and sle.is_cancelled = 0 and (sle.batch_no is null or sle.batch_no = '')
        ) t
        group by warehouse, status
        having sum(qty) > 0.0001
        order by warehouse, status
        """,
        {"b": batch_no},
        as_dict=True,
    )
    return [
        {"warehouse": r.warehouse, "current_status": r.status or "", "qty": r.qty, "uom": uom}
        for r in rows
    ]
