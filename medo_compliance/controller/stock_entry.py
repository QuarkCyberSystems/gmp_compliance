import frappe
from frappe import _
from frappe.utils import flt


@frappe.whitelist()
def create_repack_container(name):
	# Permission check for API endpoint
	frappe.only_for(["Stock User", "Stock Manager", "System Manager"])

	# Validate stock entry exists
	if not frappe.db.exists("Stock Entry", name):
		frappe.throw("Stock Entry {0} does not exist".format(name))

	stock_entry = frappe.get_doc("Stock Entry", name)
	tab = stock_entry.items
	item = []
	for i in range(0, len(tab)):
		if (tab[i].get("t_warehouse") and tab[i].get("batch_no")):
			item.append({
				"item_code": tab[i].get("item_code"),
				"qty": tab[i].get("qty"),
				"s_warehouse": tab[i].get("t_warehouse"),
				"uom": tab[i].get("uom"),
				"amount": tab[i].get("amount"),
				"use_serial_batch_fields": 1,
				"batch_no": tab[i].get("batch_no") or "",
				# "serial_and_batch_bundle": tab[i].get("serial_and_batch_bundle") or "",
			})
			item.append({
				"item_code": tab[i].get("item_code"),
				"qty": tab[i].get("qty"),
				"t_warehouse": tab[i].get("t_warehouse"),
				"uom": "Container 25 KG",
				"amount": tab[i].get("amount"),
				"use_serial_batch_fields": 1,
				"batch_no": tab[i].get("batch_no") or "",
				# "serial_and_batch_bundle": tab[i].get("serial_and_batch_bundle") or "",
				"is_finished_item": 1
			})
		
	se_doc = frappe.new_doc("Stock Entry")
	se_doc.update({
		"stock_entry_type": "Repack",
		"work_order": stock_entry.work_order or "",
		"pick_list": stock_entry.pick_list or "",
		"items": item,
	})
	se_doc.save(ignore_permissions=True)
	return se_doc.name


def set_batch_from_wo(self, event):
	"""Prefill the Work Order's PLANNED lots (required_items.custom_batch) onto a
	Material Transfer for Manufacture whose rows don't carry batches yet (the manual
	WO -> Transfer Material path).

	Fill-only -- the plan never overwrites actuals: rows that already carry a batch or a
	serial-and-batch bundle are left untouched. The weighing station stamps the actually
	weighed drum on its dispense entry, the Manufacture entry backflushes batch-wise
	bundles from those dispenses, and returns/repacks copy their source rows; re-keying
	any of those to the plan mis-records batch genealogy. Purposes other than Material
	Transfer for Manufacture (and returns) are skipped for the same reason.

	A split plan (one item across several WO batch rows) is allocated in WO-row order by
	remaining planned qty -- netting off what earlier dispense entries already drew per
	(item, batch) -- and an SE row spanning several planned lots is split into one row
	per lot. Qty beyond the plan stays on a final batch-less row (operator / auto-pick)."""
	if not self.work_order or self.get("is_return"):
		return
	if (self.get("purpose") or self.get("stock_entry_type")) != "Material Transfer for Manufacture":
		return

	planned = frappe.get_all(
		"Work Order Item",
		filters={"parent": self.work_order, "custom_batch": ("is", "set")},
		fields=["item_code", "custom_batch", "required_qty"],
		order_by="idx",
	)
	if not planned:
		return

	drawn = _dispensed_by_batch(self.work_order)
	plans = {}
	for r in planned:
		remaining = flt(r.required_qty) - flt(drawn.get((r.item_code, r.custom_batch), 0.0))
		if remaining > 1e-9:
			plans.setdefault(r.item_code, []).append({"batch": r.custom_batch, "qty": remaining})

	for row in list(self.items):
		if row.get("batch_no") or row.get("serial_and_batch_bundle"):
			continue  # actuals already recorded -- the plan never overwrites them
		if plans.get(row.item_code):
			_allocate_planned_batches(self, row, plans[row.item_code])


def _dispensed_by_batch(work_order):
	"""Qty already issued per (item, batch) on the WO's submitted Material Transfer for
	Manufacture entries (returns netted off), so planned-lot prefills only cover what is
	still open per lot. Read from the entries, not Work Order Item.transferred_qty, which
	carries the whole per-item total on every split row."""
	rows = frappe.db.sql(
		"""
		select sed.item_code, sed.batch_no,
		       sum(if(se.is_return = 1, -sed.qty, sed.qty)) as qty
		from `tabStock Entry` se
		join `tabStock Entry Detail` sed on sed.parent = se.name
		where se.work_order = %s and se.docstatus = 1
		  and se.purpose = 'Material Transfer for Manufacture'
		  and ifnull(sed.batch_no, '') != ''
		group by sed.item_code, sed.batch_no
		""",
		(work_order,),
		as_dict=True,
	)
	return {(r.item_code, r.batch_no): flt(r.qty) for r in rows}


def _allocate_planned_batches(doc, row, item_plans):
	"""Fill `row` from the item's remaining plan, splitting it into one row per planned
	lot when it spans several. Also stamps the usable inventory-status dimension per lot
	(like the pick-list and weighing transfers do), so the staged/Enforce guards pass."""
	from medo_compliance.controller.inventory_status import dominant_usable_status

	remaining = flt(row.qty)
	first = True
	for plan in item_plans:
		take = min(remaining, flt(plan["qty"]))
		if take <= 1e-9:
			continue
		target = row if first else _copy_items_row(doc, row)
		_set_row_qty(target, take)
		target.use_serial_batch_fields = 1
		target.serial_and_batch_bundle = None
		target.batch_no = plan["batch"]
		status = dominant_usable_status(plan["batch"], target.get("s_warehouse"), target.get("item_code"))
		if status:
			target.inventory_status = status
			target.to_inventory_status = status
		plan["qty"] = flt(plan["qty"]) - take
		remaining -= take
		first = False
		if remaining <= 1e-9:
			break
	if remaining > 1e-9 and not first:
		# beyond the plan: keep the rest on its own unplanned (batch-less) row
		leftover = _copy_items_row(doc, row)
		_set_row_qty(leftover, remaining)


def _set_row_qty(row, qty):
	# this hook runs after the controller's validate computed transfer_qty from the
	# original qty, so keep it in sync ourselves
	row.qty = flt(qty)
	row.transfer_qty = flt(qty) * flt(row.conversion_factor or 1)


_ROW_COPY_SKIP = {
	"name", "idx", "owner", "creation", "modified", "modified_by",
	"docstatus", "parent", "parentfield", "parenttype", "doctype",
	"batch_no", "serial_and_batch_bundle", "inventory_status", "to_inventory_status",
}


def _copy_items_row(doc, row):
	return doc.append("items", {k: v for k, v in row.as_dict().items() if k not in _ROW_COPY_SKIP})
					
					
# reduce_batch_status_balance_qty / increase_stock_during_cancel removed: Batch Status Balance
# is retired. Manufacture consumption carries inventory_status=Released on its line (set by
# inventory_status.default_stock_entry_status), so the stock ledger tracks the status drawdown
# natively and reverses it on cancel.
	
			
			

@frappe.whitelist()
def get_batch_rows_for_entry(batch_no, warehouse=None):
	"""Batch-first entry on a Stock Entry (FAL request 15-10-2026): given a batch (and optionally
	the source warehouse), return the item and, per warehouse + inventory status, the qty the
	batch holds there that can be moved -- the form adds one row per (warehouse, status).
	Stock reserved for a Work Order (Stock Reservation Entries) is not offered."""
	from medo_compliance.controller.inventory_status import usable_statuses

	if not batch_no or not frappe.db.exists("Batch", batch_no):
		frappe.throw(_("Batch {0} does not exist").format(batch_no))
	item_code = frappe.db.get_value("Batch", batch_no, "item")
	item = frappe.db.get_value("Item", item_code, ["item_name", "stock_uom"], as_dict=True)

	rows = frappe.db.sql(
		"""
		select warehouse, status, sum(q) qty from (
			select sle.warehouse, ifnull(sle.inventory_status, '') status, sle.actual_qty q
			from `tabStock Ledger Entry` sle
			where sle.batch_no = %(b)s and sle.is_cancelled = 0
			union all
			select sle.warehouse, ifnull(sle.inventory_status, '') status, sbe.qty q
			from `tabStock Ledger Entry` sle
			join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
			where sbe.batch_no = %(b)s and sle.is_cancelled = 0
			  and (sle.batch_no is null or sle.batch_no = '')
		) t {wh} group by warehouse, status having sum(q) > 0.0001
		""".format(wh="where warehouse = %(w)s" if warehouse else ""),
		{"b": batch_no, "w": warehouse}, as_dict=True,
	)

	# Reserved qty per warehouse (reservations sit on usable stock): take it off the usable
	# statuses first so the offered qty can actually be moved.
	reserved = {r.warehouse: flt(r.qty) for r in frappe.db.sql(
		"""
		select sre.warehouse, sum(sb.qty - sb.delivered_qty) qty
		from `tabStock Reservation Entry` sre
		join `tabSerial and Batch Entry` sb on sb.parent = sre.name
		where sb.batch_no = %s and sre.docstatus = 1 and sre.status not in ('Delivered', 'Cancelled')
		group by sre.warehouse
		""", (batch_no,), as_dict=True)}
	order = list(usable_statuses(item_code))
	rows.sort(key=lambda r: (r.warehouse, order.index(r.status) if r.status in order else 99))
	out = []
	for r in rows:
		qty = flt(r.qty)
		res = reserved.get(r.warehouse, 0.0)
		if res > 0 and r.status in order:
			take = min(res, qty)
			qty -= take
			reserved[r.warehouse] = res - take
		if qty > 0.0001:
			out.append({"warehouse": r.warehouse, "status": r.status or None, "qty": qty})

	return {"item_code": item_code, "item_name": item.item_name, "stock_uom": item.stock_uom, "rows": out}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_batches_with_stock(doctype, txt, searchfield, start, page_len, filters):
	"""Search for the Stock Entry 'Add by Batch' field: only batches that hold stock -- in the
	Default Source Warehouse when one is set (filters.warehouse), else anywhere. Shows item, qty
	and expiry. Direct-batch and bundle SLEs both count."""
	warehouse = (filters or {}).get("warehouse")
	params = {"txt": f"%{txt}%", "start": int(start), "page_len": int(page_len), "w": warehouse}
	wh = "and sle.warehouse = %(w)s" if warehouse else ""
	return frappe.db.sql(
		f"""
		select t.batch_no, b.item, concat(round(sum(t.q), 3), ' ', ifnull(i.stock_uom, '')),
		       ifnull(date_format(b.expiry_date, '%%d/%%m/%%Y'), '')
		from (
			select sle.batch_no, sle.actual_qty q from `tabStock Ledger Entry` sle
			where sle.is_cancelled = 0 and ifnull(sle.batch_no, '') != '' {wh}
			union all
			select sbe.batch_no, sbe.qty q from `tabStock Ledger Entry` sle
			join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
			where sle.is_cancelled = 0 and ifnull(sle.batch_no, '') = '' {wh}
		) t
		join `tabBatch` b on b.name = t.batch_no
		left join `tabItem` i on i.name = b.item
		where b.disabled = 0 and (t.batch_no like %(txt)s or b.item like %(txt)s or i.item_name like %(txt)s)
		group by t.batch_no, b.item, i.stock_uom, b.expiry_date
		having sum(t.q) > 0.0001
		order by b.expiry_date is null, b.expiry_date, t.batch_no
		limit %(start)s, %(page_len)s
		""",
		params,
	)
