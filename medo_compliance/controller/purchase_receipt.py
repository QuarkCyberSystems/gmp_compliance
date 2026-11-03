import frappe
from frappe import _
from frappe.utils import get_link_to_form

CONTAINER_LABEL_TYPE = "Receipt Crate"


@frappe.whitelist()
def container_labels_already_printed(purchase_receipt):
    """True if any received-container lot on this PR already has an Active container-label set
    (so a reprint reason will be needed)."""
    from medo_compliance.controller.label_tracker import _active_labels

    rows = frappe.get_all(
        "Received Container Detail",
        filters={"parent": purchase_receipt},
        fields=["lot_no", "number_of_containers"],
    )
    for row in rows:
        if (row.number_of_containers or 0) >= 1 and _active_labels(
            "Purchase Receipt", purchase_receipt, CONTAINER_LABEL_TYPE, row.lot_no
        ):
            return True
    return False


@frappe.whitelist()
def print_container_labels(purchase_receipt, reprint_reason=None):
    """Print one container label per received container, for every lot on the PR, via the
    Label Tracker gateway (audited; reprint needs a reason). Count per lot = number_of_containers,
    each label carrying the per-container quantity. Returns the created label ids per lot."""
    frappe.only_for(["Stock User", "Stock Manager", "System Manager"])

    from medo_compliance.controller.label_tracker import print_labels, _active_labels, get_label_print_html

    pr = frappe.get_doc("Purchase Receipt", purchase_receipt)
    rows = [r for r in (pr.get("custom_received_containers") or []) if (r.number_of_containers or 0) >= 1]
    if not rows:
        frappe.throw(_("No received containers with a container count on this Purchase Receipt."))

    # Pre-check so we don't print some lots then fail on a later one.
    if not reprint_reason:
        already = [r.lot_no for r in rows if _active_labels("Purchase Receipt", purchase_receipt, CONTAINER_LABEL_TYPE, r.lot_no)]
        if already:
            frappe.throw(
                _("Container labels already printed for lot(s): {0}. Provide a reprint reason to reprint.")
                .format(", ".join(already)),
                title=_("Reprint Reason Required"),
            )

    results = []
    all_labels = []
    # PR item rows by name so each container lot can pull its own line's manufacturer.
    pr_items_by_name = {it.name: it for it in (pr.items or [])}
    for r in rows:
        item_master = frappe.db.get_value(
            "Item", r.received_item_code,
            ["stock_uom", "custom_internal_article_number", "custom_storage_location",
             "custom_storage_conditions"],
            as_dict=True,
        ) or frappe._dict()
        uom = item_master.get("stock_uom")
        batch = frappe.db.get_value(
            "Batch", r.lot_no,
            ["custom_vendor_lot_no", "manufacturing_date", "expiry_date", "custom_manufacturer"],
            as_dict=True,
        ) or frappe._dict() if r.lot_no else frappe._dict()
        pr_item = pr_items_by_name.get(r.pr_item) or frappe._dict()
        manufacturer_name = (
            pr_item.get("custom_manufacturer_name")
            or (frappe.db.get_value("Manufacturer", batch.get("custom_manufacturer"), "full_name")
                if batch.get("custom_manufacturer") else None)
            or batch.get("custom_manufacturer")
        )
        # FAL receiving-label spec (Inventory minutes + Testing 18.03.26 review): FAL LOT No.
        # (QR = the lot), vendor lot, manufacturer name, MNF/EXP (also MM/YY), storage
        # facilities + storage conditions from the item master, old part number.
        snapshot = {
            "item_name": r.received_item_name,
            "item_code": r.received_item_code,
            "lot": r.lot_no,
            "container_quantity": r.container_quantity,
            "uom": uom,
            "supplier": pr.supplier,
            "received_on": str(pr.posting_date),
            "vendor_lot": batch.get("custom_vendor_lot_no"),
            "manufacturer_name": manufacturer_name,
            "manufacturing_date": str(batch.get("manufacturing_date") or ""),
            "expiry_date": str(batch.get("expiry_date") or ""),
            "old_article_number": item_master.get("custom_internal_article_number"),
            "storage_facilities": item_master.get("custom_storage_location"),
            "storage_conditions": item_master.get("custom_storage_conditions"),
        }
        res = print_labels(
            reference_doctype="Purchase Receipt",
            reference_name=purchase_receipt,
            label_type=CONTAINER_LABEL_TYPE,
            count=int(r.number_of_containers),
            batch=r.lot_no,
            item_code=r.received_item_code,
            qty_per=r.container_quantity,
            uom=uom,
            reprint_reason=reprint_reason,
            mark_rest=0,
            data=snapshot,
        )
        results.append({"lot": r.lot_no, "labels": res.get("labels"), "count": res.get("count")})
        all_labels += res.get("labels") or []
    return {"results": results, "labels": all_labels, "print_html": get_label_print_html(all_labels)}


def cancel_container_labels(self, event=None):
	"""Purchase Receipt on_cancel: the received-container labels no longer describe real
	stock -- cancel the sets so a scan at dispensing rejects them."""
	from medo_compliance.controller.label_tracker import cancel_label_sets
	cancel_label_sets("Purchase Receipt", self.name)


def update_psi_bath_count(self, event):
	tab = self.items
	for i in range(0, len(tab)):
		item = frappe.get_doc("Item", tab[i].item_code)

		# Only enforce SSL for GMP items (single source of truth: inventory_status.is_gmp_item)
		from medo_compliance.controller.inventory_status import is_gmp_item
		if not is_gmp_item(tab[i].item_code):
			continue

		# Use SSL from the row if set, otherwise look it up
		ssl_name = tab[i].get("custom_supplier_status")
		if ssl_name:
			psi_doc = frappe.get_doc("Supplier Status", ssl_name)
		else:
			psi = frappe.get_all("Supplier Status", filters={"based_on_value": tab[i].item_code, "party": self.supplier, "disabled": 0}, fields=["name"], limit=1)
			if not psi:
				frappe.throw(_("Please create a Supplier Status for this '{0}' item.").format(tab[i].item_code))
			psi_doc = frappe.get_doc("Supplier Status", psi[0]["name"])

		if psi_doc.custom_estatus_ == "Approved":
			# Only increment batch counter for batch-tracked items
			if item.has_batch_no == 1:
				new_count = psi_doc.custom_batch_counter + 1
				frappe.db.set_value("Supplier Status", psi_doc.name, "custom_batch_counter", new_count)
				if new_count % 10 == 0:
					send_batch_count_notification(psi_doc, new_count)
		else:
			# Non-Approved SSL: allow receipt but receive as Blocked in the stock ledger
			# (Inventory Status dimension is the source of truth).
			tab[i].inventory_status = "Blocked"
			frappe.msgprint(
				msg=_("Supplier Status for {0} is not Approved ({1}). Batch has been set to Blocked.").format(
					tab[i].item_code,
					get_link_to_form("Supplier Status", psi_doc.name)
				),
				title=_("Supplier Status Warning"),
				indicator="orange"
			)


def send_batch_count_notification(psi_doc, new_count):
	notification_message = f"""
				<p>The batch count for item <b>{psi_doc.based_on_value}</b> has reached <b>{new_count}</b>.</p>
				<p>Reference PSI: {psi_doc.name}</p>
			"""

	frappe.get_doc({
		"doctype": "Notification Log",
		"subject": f"Batch Threshold Reached for Item: {psi_doc.based_on_value}",
		"email_content": notification_message,
		"for_user": "Administrator",
		"type": "Alert"
	}).insert(ignore_permissions=True)


def backfill_batch_no_from_bundle(self, event):
	"""Surface the Batch No on each Purchase Receipt Item when the batch was captured
	through a Serial and Batch Bundle.

	In ERPNext's native bundle flow (Stock Settings' use_serial_batch_fields = 0) the
	user picks a Serial and Batch Bundle and ERPNext leaves the row's `batch_no` blank —
	the number lives only inside the bundle, so it never shows on the submitted PR (form
	or print format) and the container/label logic below, which keys off `batch_no`, has
	nothing to work with. Copy the batch back onto the row so all of that behaves the same
	whether the batch came from the field or from a bundle.

	Runs at before_submit, ahead of populate_received_containers. Only single-entry
	bundles are backfilled: `batch_no` is a Link (holds one value) and ERPNext's on_submit
	validate_serial_nos_and_batches_with_bundle requires it to equal the bundle's sole
	entry, so multi-batch bundles are deliberately left untouched.
	"""
	for row in self.items:
		if row.batch_no or not row.get("serial_and_batch_bundle"):
			continue
		entries = frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": row.serial_and_batch_bundle},
			fields=["batch_no"],
		)
		if len(entries) == 1 and entries[0].batch_no:
			row.batch_no = entries[0].batch_no


def populate_received_containers(self, event):
	"""Before submit: auto-populate container rows from PR items with batch_no."""
	existing = {row.pr_item for row in (self.get("custom_received_containers") or [])}
	for item_row in self.items:
		if item_row.name not in existing and item_row.batch_no:
			self.append("custom_received_containers", {
				"pr_item": item_row.name,
				"received_item_code": item_row.item_code,
				"received_item_name": item_row.item_name,
				"lot_no": item_row.batch_no,
			})
	self.flags.ignore_validate_update_after_submit = True


def sync_batches_after_submit(self, event):
	"""On submit: repeat the batch backfill and container population once batches exist.

	ERPNext v16 creates auto-numbered batches (and their Serial and Batch Bundle) inside
	PurchaseReceipt.on_submit -- after the before_submit hooks above have already run -- so on a
	receipt whose batches are auto-created those hooks see no batch and leave both the row's
	batch_no and the received-container table empty. This runs after the core on_submit, picks
	up the new batches, and writes the result straight to the database (the document itself
	is already saved). Idempotent: rows that already have a batch / container are skipped."""
	from types import SimpleNamespace

	for row in self.items:
		before = row.batch_no
		# The bundle is written with db_set during core on_submit; the in-memory row lacks it.
		if not row.get("serial_and_batch_bundle"):
			row.serial_and_batch_bundle = frappe.db.get_value(row.doctype, row.name, "serial_and_batch_bundle")
		backfill_batch_no_from_bundle(SimpleNamespace(items=[row]), event)
		if row.batch_no and row.batch_no != before:
			row.db_set("batch_no", row.batch_no, update_modified=False)

	existing = {r.pr_item for r in (self.get("custom_received_containers") or [])}
	populate_received_containers(self, event)
	for c in self.get("custom_received_containers") or []:
		if c.pr_item not in existing:
			c.db_insert()


def validate_dataloggers(self, event):
	"""Check datalogger count on Purchase Receipt against Supplier's requirement."""
	if not self.supplier:
		return

	supplier_doc = frappe.get_cached_doc("Supplier", self.supplier)

	if supplier_doc.get("custom_dataloggers") != "Dataloggers":
		return

	requirement = supplier_doc.get("custom_datalogger_requirements")
	n = supplier_doc.get("custom_n_per_receiving_lot") or 0

	if not requirement or not n:
		return

	if requirement == "N per Receiving":
		expected = n
	elif requirement == "N per Lot":
		expected = n * len(self.items)
	else:
		return

	received = self.get("custom_no_of_dataloggers_received") or 0

	if received != expected:
		frappe.msgprint(
			msg=_("Number of Dataloggers received ({0}) does not match the number in Supplier Master record. "
				"Expected: {1} ({2}, N={3}).").format(received, expected, requirement, n),
			title=_("Datalogger Warning"),
			indicator="orange"
		)


# reduce_batch_status_balance_qty_during_cancel removed: Batch Status Balance is retired.
# Cancelling a Purchase Receipt reverses the inventory_status dimension in the stock ledger natively.
