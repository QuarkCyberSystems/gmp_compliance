import json
from collections import OrderedDict

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from erpnext.stock.doctype.pick_list.pick_list import PickList

from medo_compliance.controller.inventory_status import (
	dominant_usable_status,
	releasable_qty,
	usable_statuses,
)


class MedoPickList(PickList):
	"""Pick List with GMP batch selection enforced.

	ERPNext's set_item_locations resolves batches via get_auto_batch_nos, which is inventory-status
	blind and ordered by Stock Settings (FIFO). On its own it can therefore pick Quarantine / Blocked
	stock and ignores FEFO. We let ERPNext resolve warehouses + quantities as usual, then re-assign
	each batched line to Released / Conditional Released lots in FEFO order (earliest expiry first).

	Only the auto-pick path is touched: when 'Pick Manually' is on, ERPNext skips set_item_locations
	entirely, so manual lot choices are preserved untouched."""

	def set_item_locations(self, save=False):
		super().set_item_locations(save=False)
		enforce_released_fefo(self)
		if save:
			self.save()


def _fefo_usable_batches(item_code, warehouse):
	"""Batches of `item_code` holding usable stock in `warehouse`, ordered FEFO (earliest
	expiry first). Usable = Released / Conditional Released, plus Quarantine for items
	flagged custom_allow_quarantine_for_production (e.g. Paroxetine). Returns a list of
	(batch_name, expiry_date, qty)."""
	statuses = usable_statuses(item_code)
	ph = ", ".join(["%s"] * len(statuses))
	return frappe.db.sql(
		f"""
		select b.name, b.expiry_date, sum(t.q) qty
		from `tabBatch` b
		join (
			select sle.batch_no batch_no, sle.actual_qty q
			from `tabStock Ledger Entry` sle
			where sle.warehouse = %s and sle.is_cancelled = 0
			  and sle.inventory_status in ({ph})
			  and sle.batch_no is not null and sle.batch_no != ''
			union all
			select sbe.batch_no, sbe.qty
			from `tabStock Ledger Entry` sle
			join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
			where sle.warehouse = %s and sle.is_cancelled = 0
			  and sle.inventory_status in ({ph})
			  and (sle.batch_no is null or sle.batch_no = '')
		) t on t.batch_no = b.name
		where b.item = %s and b.disabled = 0
		  and (b.expiry_date is null or b.expiry_date >= %s)
		group by b.name, b.expiry_date
		having sum(t.q) > 0.0001
		order by b.expiry_date asc, b.name asc
		""",
		[warehouse] + list(statuses) + [warehouse] + list(statuses) + [item_code, nowdate()],
	)


def enforce_released_fefo(pick_list):
	"""Re-assign the resolved Pick List lines to Released / Conditional Released lots: the batch PRESET
	on the WO required item (custom_batch) when it's usable, then the remaining usable lots FEFO.

	Runs after ERPNext's status-blind auto-pick. For each batched (item, warehouse) group it takes the
	total stock qty ERPNext resolved and re-allocates it across the item's usable batches in that
	warehouse -- the WO's preset batch first (if usable), then earliest-expiry first
	(_fefo_usable_batches). Non-batched lines are left as-is; if an item has no usable stock at all,
	its original lines are kept so ERPNext still flags the shortfall."""
	if pick_list.get("pick_manually") or not pick_list.get("locations"):
		return

	# Batch presets on the Work Order required items: per item an ORDERED list of planned lots
	# [(batch, planned_qty)]. A multi-batch split plans SEVERAL lots per item, each with its
	# slice of the fixed total (multi-batch step 2) -- every planned lot is honoured in row
	# order, capped at its planned slice, before FEFO fills any remainder.
	wos = {pick_list.work_order} if pick_list.get("work_order") else set()
	wos |= {loc.work_order for loc in pick_list.get("locations") if loc.get("work_order")}
	preset_lots_for = {}
	if wos:
		for it in frappe.get_all(
			"Work Order Item", filters={"parent": ["in", list(wos)]},
			fields=["item_code", "custom_batch", "required_qty"], order_by="parent, idx",
		):
			if it.custom_batch:
				preset_lots_for.setdefault(it.item_code, []).append((it.custom_batch, flt(it.required_qty)))

	groups = OrderedDict()
	for loc in pick_list.get("locations"):
		groups.setdefault((loc.item_code, loc.warehouse), []).append(loc)

	rebuilt = []
	for (item_code, warehouse), rows in groups.items():
		if not item_code or not warehouse or not frappe.get_cached_value("Item", item_code, "has_batch_no"):
			rebuilt.extend(r.as_dict() for r in rows)
			continue

		needed = sum(flt(r.stock_qty) for r in rows)
		usable = _fefo_usable_batches(item_code, warehouse)  # [(batch, expiry, qty)] FEFO-ordered

		# Honour EVERY planned lot first (in WO-row order, each capped at its planned slice),
		# then FEFO for any remainder. A planned lot that isn't usable (Quarantine / expired /
		# no stock) is skipped with a warning and its slice falls through to FEFO.
		# `needed` is ERPNext's ledger-rounded pick qty while planned slices are the raw (up to
		# 9dp, assay-derived) required_qty, so they can differ by less than one ledger quantum.
		# Such a sub-quantum remainder must not become its own FEFO line (it rounds to 0 and the
		# Pick List is rejected with "Qty is mandatory"): it stays with the planned lot.
		from medo_compliance.controller.qty_precision import qty_eps

		eps = qty_eps()
		usable_left = {t[0]: flt(t[2]) for t in usable}
		allocation = []
		remaining = needed
		for preset, planned_qty in preset_lots_for.get(item_code, []):
			if remaining <= eps:
				break
			avail = flt(usable_left.get(preset, 0.0))
			if avail <= 0:
				frappe.msgprint(
					_("Planned batch {0} for item {1} has no usable (Released) stock in {2} — picking FEFO instead.")
					.format(frappe.bold(preset), frappe.bold(item_code), warehouse),
					title=_("Pick List"), indicator="orange", alert=True,
				)
				continue
			take = min(remaining, avail, planned_qty if planned_qty > 0 else remaining)
			if 0 < remaining - take <= eps and avail >= remaining:
				take = remaining  # absorb the sub-quantum rounding remainder (see above)
			if take > 0:
				allocation.append((preset, take))
				usable_left[preset] = avail - take
				remaining -= take
		for batch, _expiry, _available in usable:
			if remaining <= eps:
				break
			left = flt(usable_left.get(batch, 0.0))
			take = min(remaining, left)
			if take > 0:
				allocation.append((batch, take))
				usable_left[batch] = left - take
				remaining -= take

		# A lot can appear twice (planned slice + FEFO top-up) -- merge to one line per batch,
		# preserving the planned order.
		merged = OrderedDict()
		for batch, qty in allocation:
			merged[batch] = merged.get(batch, 0.0) + qty
		allocation = list(merged.items())

		if not allocation:
			rebuilt.extend(r.as_dict() for r in rows)  # no usable stock -> leave shortfall visible
			continue

		template = rows[0].as_dict()
		conversion_factor = flt(template.get("conversion_factor")) or 1
		for batch, qty in allocation:
			line = dict(template)
			for drop in ("name", "idx", "creation", "modified", "owner", "modified_by"):
				line.pop(drop, None)
			line["batch_no"] = batch
			line["serial_no"] = None
			line["stock_qty"] = qty
			line["qty"] = qty / conversion_factor
			line["picked_qty"] = 0
			line["use_serial_batch_fields"] = 1
			rebuilt.append(line)

	pick_list.set("locations", [])
	for line in rebuilt:
		pick_list.append("locations", line)


def fetch_batch_fefo(self, event=None):
	"""Pick List batch assignment (spec: Work Orders workshop, step f):
	- keep the lot the operator suggested on the Work Order if it still holds usable stock
	  in the warehouse (the user may pick any Released lot, not only the FEFO-earliest);
	- for rows with no lot, auto-suggest the FEFO usable batch;
	- usable = Released / Conditional Released, plus Quarantine for flagged materials
	  (e.g. Paroxetine, requested while still in Quarantine)."""
	for row in self.locations:
		item_code = row.get("item_code")
		warehouse = row.get("warehouse")
		if not item_code or not warehouse:
			continue
		if not frappe.db.get_value("Item", item_code, "has_batch_no"):
			continue

		chosen = row.get("batch_no")
		if chosen:
			# Honour the operator's choice as long as it is usable.
			if releasable_qty(chosen, warehouse, usable_statuses(item_code)) > 0.0001:
				continue
			fefo = _fefo_usable_batches(item_code, warehouse)
			suggestion = fefo[0][0] if fefo else None
			frappe.msgprint(
				_("Batch {0} for item {1} has no usable (Released) stock in {2}.{3}").format(
					frappe.bold(chosen), frappe.bold(item_code), warehouse,
					_(" Suggested FEFO batch: {0}.").format(frappe.bold(suggestion)) if suggestion else "",
				),
				title=_("Pick List"), indicator="orange",
			)
		else:
			# No lot suggested -> system suggests the FEFO usable batch.
			fefo = _fefo_usable_batches(item_code, warehouse)
			if fefo:
				row.batch_no = fefo[0][0]


def get_pick_excluded_warehouses():
	"""Warehouses configured in Medo Settings that the Pick List must not pick from — the
	dispensing-flow warehouses (Staging / Weighing / WIP). Config-driven, never hardcoded."""
	settings = frappe.get_cached_doc("Medo Settings")
	return [r.warehouse for r in (settings.get("pick_list_excluded_warehouses") or []) if r.warehouse]


def apply_warehouse_exclusions(doc=None, event=None):
	"""Keep the Pick List location search out of the configured excluded warehouses.

	ERPNext's location finders already drop 'rejected' warehouses (get_rejected_warehouses, honoured
	by the batched/serial item queries). We seed that request-scoped set with the Medo-configured
	exclusions, so set_item_locations (which runs later, in before_save) re-allocates stock ONLY from
	the allowed warehouses (raw-material storage / airlock) instead of grabbing it from Staging / WIP.

	Hooked on before_validate so the set is in place before locations are resolved. No effect when the
	list is empty, or when the Pick List has 'Consider Rejected Warehouses' enabled (explicit override)."""
	excluded = get_pick_excluded_warehouses()
	if not excluded:
		return
	rejected = frappe.get_all("Warehouse", filters={"is_rejected_warehouse": 1}, pluck="name")
	frappe.local.rejected_warehouses = list(set(rejected) | set(excluded))


@frappe.whitelist()
def create_stock_entry(pick_list):
	"""Override of erpnext...pick_list.create_stock_entry (wired via override_whitelisted_methods).

	Dispensing move ①: for a Work Order pick list, send the picked materials to the **Staging**
	warehouse (the dispensing route stage before weighing) as a plain *Material Transfer*, instead
	of ERPNext's default *Material Transfer for Manufacture* -> WIP. Going to WIP would skip Staging
	(so a WO could never go "Green" in the Dispensing Queue) and would bump the WO's transferred_qty
	prematurely -- only the weighing consume (move ③) should do that.

	The picked source warehouse (airlock) and FEFO/Released lot assignment are preserved; we only
	retarget the destination and explicitly carry the inventory-status dimension (Released stays
	Released into Staging), because default_stock_entry_status deliberately leaves transfers blank.

	Non-WO pick lists, or sites with no Staging stage configured, fall through to standard behaviour."""
	from medo_compliance.controller.dispensing import staging_stage_warehouse
	from erpnext.stock.doctype.pick_list.pick_list import create_stock_entry as _erpnext_create_stock_entry

	se = _erpnext_create_stock_entry(pick_list)
	if not isinstance(se, dict):
		return se  # ERPNext returned a msgprint (SE already exists) -> pass through

	pl = frappe.get_doc(json.loads(pick_list))
	staging = staging_stage_warehouse()
	if not pl.get("work_order") or not staging:
		return se

	se["purpose"] = "Material Transfer"
	se["stock_entry_type"] = "Material Transfer"
	se["to_warehouse"] = staging
	# Strip the manufacture-specific fields so this is a clean location transfer that stays off the
	# transferred_qty path. The Work Order link is KEPT for traceability (FAL request 15-10-2026):
	# on a plain Material Transfer ERPNext keeps it but every WO qty/date roll-up -- and ours --
	# counts only Material Transfer for Manufacture / Manufacture entries, so it changes no WO qty.
	se["work_order"] = pl.get("work_order")
	for field in ("from_bom", "bom_no", "fg_completed_qty",
		"use_multi_level_bom", "inspection_required"):
		se[field] = None

	for item in se.get("items", []):
		item["t_warehouse"] = staging
		item["is_finished_item"] = 0
		if item.get("batch_no"):
			status = dominant_usable_status(
				item["batch_no"], item.get("s_warehouse"), item.get("item_code")
			) or "Released"
			item["use_serial_batch_fields"] = 1
			item["serial_and_batch_bundle"] = None
			item["inventory_status"] = status
			item["to_inventory_status"] = status

	return se
