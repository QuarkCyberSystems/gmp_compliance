# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt
#
# Work Order override for ERPNext v16.
#
# Subclasses ERPNext's WorkOrder (Frappe v16 rejects overrides that are not subclasses) and
# only overrides the hooks Medo changes. Ported from the v15 full-copy override; the custom
# logic itself is unchanged.

import frappe
from erpnext.controllers.queries import get_batch_no
from erpnext.manufacturing.doctype.work_order.work_order import (
	WorkOrder,
	check_if_scrap_warehouse_mandatory,
	distribute_transfers_over_rows,
	get_row_wise_serial_batch,
)
from erpnext.utilities.transaction_base import validate_uom_is_integer
from frappe import _
from frappe.utils import flt, now, nowdate


def validate_bom_no_active(item, bom_no):
	"""Like erpnext.manufacturing.doctype.bom.bom.validate_bom_no, but accepts an
	*active* BOM regardless of docstatus. BOMs in this site stay at docstatus 0 and
	use the BOM workflow ('Released' state) instead of being submitted."""
	from frappe.utils import cstr

	bom = frappe.get_doc("BOM", bom_no)
	if not bom.is_active:
		frappe.throw(_("BOM {0} must be active").format(bom_no))
	if bom.workflow_state and bom.workflow_state != "Released":
		frappe.throw(_("BOM {0} must be in the Released state").format(bom_no))
	if item:
		rm_item_exists = False
		for d in bom.items:
			if d.item_code.lower() == item.lower():
				rm_item_exists = True
		for d in bom.secondary_items:
			if d.item_code.lower() == item.lower():
				rm_item_exists = True
		if (
			bom.item.lower() == item.lower()
			or bom.item.lower() == cstr(frappe.db.get_value("Item", item, "variant_of")).lower()
		):
			rm_item_exists = True
		if not rm_item_exists:
			frappe.throw(_("BOM {0} does not belong to Item {1}").format(bom_no, item))


class CustomWorkOrder(WorkOrder):
	def validate_incoming_material_demand(self, incoming_qty_by_item):
		# ERPNext v16 (16.61+) rejects a Pick List / Material Request whose qty exceeds the WO's
		# pending requirement. Our required_qty is assay-derived at full precision (44.2386 Kg),
		# while those documents hold ledger precision, so rounding to the nearest quantum can land
		# a fraction above it (44.239) and block dispensing. Allow that rounding -- less than half
		# a ledger quantum, which qty_precision treats as no stock at all; a real over-pick of a
		# full quantum or more is still refused.
		from medo_compliance.controller.qty_precision import qty_eps

		eps = qty_eps()
		super().validate_incoming_material_demand(
			{item: flt(qty) - eps for item, qty in incoming_qty_by_item.items()}
		)

	def validate(self):
		# Mirrors WorkOrder.validate (v16) with two Medo changes:
		#   * BOMs are accepted when active + workflow 'Released' (they stay at docstatus 0);
		#   * required_items are never re-derived from the BOM once present -- the form builds
		#     them (incl. multi-batch splits and assay-adjusted qtys) and the Medo rules below
		#     own the quantities. An empty table is still filled from the BOM as in v16.
		self.validate_production_item()
		if self.bom_no:
			validate_bom_no_active(self.production_item, self.bom_no)

		if not self.subcontracting_inward_order:
			self.validate_sales_order()

		self.set_default_warehouse()
		self.set_operation_warehouses()
		self.validate_warehouse_belongs_to_company()
		self.check_wip_warehouse_skip()
		self.calculate_operating_cost()
		self.validate_qty()
		self.validate_transfer_against()
		self.validate_operations()
		self.status = self.get_status()
		self.validate_workstation_type()
		self.reset_use_multi_level_bom()
		self.set_reserve_stock()
		self.validate_fg_warehouse_for_reservation()
		self.validate_dates()

		if self.source_warehouse:
			self.set_warehouses()

		validate_uom_is_integer(self, "stock_uom", ["required_qty"])

		if not len(self.get("required_items")):
			self.set_required_items()

		self.enable_auto_reserve_stock()
		self.validate_operations_sequence()
		self.validate_subcontracting_inward_order()

		self.apply_medo_required_items_rules()

	def apply_medo_required_items_rules(self):
		if self.bom_no and self.docstatus !=1:
			tab = self.required_items
			bom = frappe.get_doc("BOM", self.bom_no)
			bom_tab = bom.items
   
			# Multi-batch split: BOTH factorizing and non-factorizing materials may now have
			# more than one Required Items row (one per batch/lot). Factorizing rows carry a
			# variable assay-adjusted qty (the item total may change); non-factorizing rows
			# split a FIXED BOM total across lots (their quantities must add up to the BOM qty).
			# We therefore no longer strip extra rows here -- enforce_non_factorizing_required_items
			# validates the split (sum == total) and single-row items stay locked to the total.


			# Surface the BOM's Factorizing flag on each Work Order line: the qty rules differ per
			# row (assay-adjusted vs locked to the BOM total), so the operator has to be able to
			# tell them apart in the Required Items grid. Read-only mirror -- the BOM line stays
			# the source of truth and re-stamps it on every draft save.
			factorizing_codes = {bi.item_code for bi in bom_tab if bi.get("custom_factorizing")}
			for row in tab:
				row.custom_factorizing = 1 if row.item_code in factorizing_codes else 0

			# Update the required quantities
			api_item = []
			ex_item = []
			fetch_batch_fefo(self)
			for i in range(0, len(tab)):
				for j in range(0, len(bom_tab)):
					if (tab[i].get("item_code") == bom_tab[j].get("item_code")):
						if bom_tab[j].get("custom_factorizing") == 1:
							if(tab[i].get("custom_batch")):
								item_doc = frappe.get_doc("Item", tab[i].get("item_code"))
								if item_doc.item_group == "API":
									# Guard: most batches have no assay % set; skip factorizing
									# rather than dividing by zero/None (was crashing every save).
									assay = flt(tab[i].get("custom_assay_percent"))
									orig = flt(tab[i].get("custom_bom_original_qty"))
									if assay and orig:
										tab[i].required_qty = (orig * 100) / assay
										api_item.append(tab[i].required_qty - orig)
								if item_doc.item_group == "Excipient":
									ex_item.append(tab[i].get("item_code"))
		 
			# Compensate the excipient in BOTH directions: assay < 100% raises the API
			# (positive overage, excipient shrinks) and assay > 100% lowers it (negative
			# overage, excipient grows). Using > 0 skipped the over-potent case and left a
			# stale excipient qty, under-filling the batch. != 0 recomputes either way;
			# with no API factorizing rows sum([]) == 0, so the excipient is left untouched.
			if sum(api_item) != 0:
				for i in range(0, len(tab)):
					for j in range(0, len(bom_tab)):
						if (tab[i].get("item_code") == bom_tab[j].get("item_code")):
							if bom_tab[j].get("custom_factorizing") == 1:
								if(tab[i].get("custom_batch")):
									item_doc = frappe.get_doc("Item", tab[i].get("item_code"))
									if item_doc.item_group == "Excipient":
										tab[i].required_qty = flt(tab[i].get("custom_bom_original_qty")) - sum(api_item)

			# Non-factorizing materials: single row locks to the BOM total; a batch split must
			# add up to it (draft only warns on a mismatch -- the hard block is at submit).
			self.enforce_non_factorizing_required_items(bom)

			# Factorizing materials need a batch (so assay-adjusted qty can be computed).
			# On draft save this only warns; the hard block is at submit (see before_submit).
			self.validate_factorizing_batches(at_submit=False)

			# Released-qty check moved to before_submit so drafts can be saved freely.


	def enforce_non_factorizing_required_items(self, bom, at_submit=False):
		"""Spec (Required Items sub-tab): non-factorizing materials may not have their TOTAL
		quantity modified -- but they MAY be split across several batch rows (one lot per row).
		So the rule is on the sum, not each line: the required_qty of an item's rows must add up
		to its BOM-derived total (stored per row in custom_bom_original_qty, identical on every
		split row of the item). A single-row material is locked straight to that total; a split
		material (>1 row) keeps its lines editable but every line needs a batch. Drafts warn;
		Release (submit, at_submit=True) hard-blocks a mismatched sum or a missing batch."""
		from collections import defaultdict

		factorizing = {bi.item_code for bi in bom.items if bi.get("custom_factorizing")}

		by_item = defaultdict(list)
		for row in self.required_items:
			if row.item_code in factorizing:
				continue
			by_item[row.item_code].append(row)

		for item_code, rows in by_item.items():
			# The fixed BOM total for this material -- the same recorded value sits on every
			# split row. Legacy rows that lack it are left untouched (silently changing an
			# existing required_qty on save would be a worse surprise than leaving it).
			total = flt(next((r.get("custom_bom_original_qty") for r in rows
				if flt(r.get("custom_bom_original_qty"))), 0))
			if not total:
				continue

			if len(rows) == 1:
				# Single line: lock straight to the BOM total, reverting any manual edit.
				if flt(rows[0].required_qty) != total:
					rows[0].required_qty = total
				continue

			# Split across lots: the lines must add up to the total, and each needs a batch.
			# The tolerance is input-precision aware (cover_eps): the total can be a raw
			# 9dp assay/BOM value (e.g. 4.909090909) that operator-typed lines at the field's
			# precision can NEVER sum to within 1e-6 -- a hard 1e-6 made such items
			# un-releasable. Physical dispensing happens at the ledger precision anyway.
			from medo_compliance.controller.qty_precision import cover_eps
			allocated = sum(flt(r.required_qty) for r in rows)
			if abs(allocated - total) > cover_eps(total):
				msg = _("Item {0}: the batch split adds up to {1} but the required quantity is {2}. "
					"Adjust the lines so they total {2}.").format(
					frappe.bold(item_code), flt(allocated, 3), flt(total, 3))
				if at_submit:
					frappe.throw(msg, title=_("Batch Split"))
				frappe.msgprint(msg, title=_("Batch Split"), indicator="orange")

			if at_submit and any(not r.get("custom_batch") for r in rows):
				frappe.throw(
					_("Item {0}: every batch-split line must have a batch before releasing.")
					.format(frappe.bold(item_code)),
					title=_("Batch Required"),
				)

		# Warn (do not block) if a non-factorizing material is absent. Blocking the save would
		# break legitimate edits and legacy work orders whose lines differ from the BOM.
		present = {r.item_code for r in self.required_items}
		missing = [
			bi.item_code for bi in bom.items
			if not bi.get("custom_factorizing") and bi.item_code not in present
		]
		if missing:
			frappe.msgprint(
				_("Note: these non-factorizing materials are not in the required items: {0}")
				.format(", ".join(frappe.bold(m) for m in missing)),
				title=_("Required Items"), indicator="orange",
			)

	def validate_factorizing_batches(self, at_submit=False):
		"""Spec (Required Items sub-tab, factorizing rule): a factorizing material must carry
		a batch so its assay-adjusted required_qty can be computed; an API factorizing batch
		must also have an assay %. mandatory_depends_on on the row field is client-only, so
		this is the authoritative server guard. Drafts only warn (batches are picked
		incrementally); Release (submit) hard-blocks both gaps."""
		if not self.bom_no:
			return
		bom = frappe.get_doc("BOM", self.bom_no)
		factorizing = {bi.item_code for bi in bom.items if bi.get("custom_factorizing")}
		if not factorizing:
			return

		no_batch, no_assay = [], []
		for row in self.required_items:
			if row.item_code not in factorizing:
				continue
			if not row.get("custom_batch"):
				no_batch.append(row.item_code)
			elif (frappe.db.get_value("Item", row.item_code, "item_group") == "API"
					and not flt(row.get("custom_assay_percent"))):
				# Assay drives the qty for API rows; without it factorization silently
				# skips and the BOM (un-adjusted) qty would be dispensed.
				no_assay.append(f"{row.item_code} ({row.custom_batch})")

		if at_submit:
			if no_batch:
				frappe.throw(
					_("Select a batch for these factorizing materials before releasing: {0}")
					.format(", ".join(frappe.bold(m) for m in no_batch)),
					title=_("Batch Required"),
				)
			if no_assay:
				frappe.throw(
					_("These batches have no Assay % and cannot be factorized: {0}")
					.format(", ".join(frappe.bold(m) for m in no_assay)),
					title=_("Assay % Required"),
				)
		elif no_batch:
			frappe.msgprint(
				_("Factorizing materials still need a batch (required before release): {0}")
				.format(", ".join(frappe.bold(m) for m in no_batch)),
				title=_("Batch Required"), indicator="orange",
			)

	def update_status(self, status=None):
		status = super().update_status(status)

		# Stopping, Closing or Completing a WO ends its dispensing: release any reservations it still
		# holds (weighing room or earmarked staging) so reserved stock isn't stranded in the Bin --
		# stop_unstop / close_work_order both route through here, and Completed clears any leftover a
		# WO kept reserved in staging. Idempotent: already-delivered/cancelled SREs are skipped.
		if status in ("Stopped", "Closed", "Completed"):
			from medo_compliance.controller.weighing_reservation import release_for_work_order
			release_for_work_order(self.name)

		# Keep the GMP workflow_state in step with the native status once the WO is released
		# (submitted). Draft/Firmed are pre-release manual approvals; from Released on the workflow
		# mirrors production automatically (In Process / Completed / Stopped / Closed). Native
		# "Not Started" maps back to the Released workflow state. Set via db_set (bypasses the
		# workflow transition check) since these advances are engine-driven, not manual approvals.
		if self.docstatus == 1:
			workflow_state = {
				"Not Started": "Released", "In Process": "In Process", "Completed": "Completed",
				"Stopped": "Stopped", "Closed": "Closed",
			}.get(status)
			if workflow_state and self.get("workflow_state") != workflow_state:
				self.db_set("workflow_state", workflow_state)

		return status

	def before_submit(self):
		# Material release is NOT checked here: standard ERPNext submits the Work Order
		# first and issues/releases materials afterwards (Start / Create Pick List, which
		# only appear at docstatus=1). Released-only consumption is enforced when stock
		# actually moves -- the weighing station posts a Material Transfer for Manufacture
		# Stock Entry, guarded by guard_manufacturing_consumption_status.
		# Hard-block release if a factorizing material has no batch (or its API batch has no
		# assay %): the assay-adjusted qty cannot be computed otherwise.
		self.validate_factorizing_batches(at_submit=True)
		# validate()'s custom block is skipped at submit (docstatus==1), so run the split guard
		# here: a non-factorizing material split across lots must total the BOM qty and each of
		# its lines must carry a batch before the Work Order can be released.
		if self.bom_no:
			self.enforce_non_factorizing_required_items(frappe.get_doc("BOM", self.bom_no), at_submit=True)

		super().before_submit()

		# Stamp the release date here, NOT in the form script: the "Release" action
		# (Firmed -> Released) runs server-side through frappe.model.workflow.apply_workflow,
		# which calls doc.submit() directly -- a client-side before_submit never fires, so
		# custom_release_date stayed empty and the Work Order print's "WO Release" was blank.
		# Submitting IS releasing in this workflow (Released is the docstatus=1 entry state).
		# Who released it, and exactly when -- the Work Order print's "Released" block signs off
		# with these (the BOM print does the same with custom_released_user/datetime).
		if not self.custom_release_date:
			self.custom_release_date = nowdate()
		if not self.custom_released_user:
			self.custom_released_user = frappe.session.user
		if not self.custom_released_datetime:
			self.custom_released_datetime = now()

	def validate_released_qty_for_required_items(self):
		for k, row in enumerate(self.required_items):
			required_qty = row.get("required_qty") or 0
			released_qty = row.get("custom_released_qty_from_inventory_status_change") or 0
			if required_qty > released_qty:
				frappe.throw(
					f"Row {k + 1}: Required Qty <b>{required_qty}</b> is higher than Released Qty <b>{released_qty}</b> "
					f"for Item <b>{row.get('item_code')}</b>."
				)

	def create_job_card(self):
		# When weighing is driven from the Dispensing Queue against the Work Order, no Job
		# Cards are created -- the operator weighs, prints labels and finishes without them.
		from medo_compliance.controller.dispensing import bypass_job_cards

		if bypass_job_cards():
			return
		super().create_job_card()

	def on_cancel(self):
		super().on_cancel()

		# Free any weighing-room reservations this WO still holds, so the reserved stock returns to
		# available-to-reserve instead of leaking in the Bin forever (see weighing_reservation).
		from medo_compliance.controller.weighing_reservation import release_for_work_order
		release_for_work_order(self.name)

		# Cancel every label carrying this WO (output + weighing labels) -- a cancelled WO's
		# labels must not remain scannable container identities.
		from medo_compliance.controller.label_tracker import cancel_labels_for_work_order
		cancel_labels_for_work_order(self.name)

	def create_batch_for_finished_good(self, total_qty=None):
		super().create_batch_for_finished_good(total_qty)

		# Link the generated batch onto the WO so the read-only "Assigned Batch" field actually shows
		# it. The Batch's set_customer_name hook also db_sets this, but that write runs during
		# before_submit and is then clobbered by the WO's own submit save -- setting it on `self` here
		# (in memory) makes it persist. custom_manufacturing_date / custom_expiry_date fetch from it.
		first_batch = frappe.db.get_value(
			"Batch",
			{"reference_doctype": self.doctype, "reference_name": self.name},
			"name",
			order_by="creation asc",
		)
		if first_batch:
			self.custom_assigned_batch = first_batch

	def validate_qty(self):
		super().validate_qty()
		self.validate_batch_size_limits()

	def validate_batch_size_limits(self):
		"""Control Qty to Manufacture per the production item's batch-size type.

		Driver = Item Group.custom_batch_size_type:
		  - Fixed: qty is taken from the selected BOM and may not be modified.
		  - Range: qty defaults from the BOM and must stay within the item's Min/Max WO Qty.
		Fallback when the group flag is blank: Min==Max WO Qty => fixed, Min<Max => range."""
		if not self.production_item:
			return

		min_qty, max_qty = frappe.get_cached_value(
			"Item", self.production_item, ["custom_min_wo_qty", "custom_max_wo_qty"]
		)
		min_qty, max_qty = flt(min_qty), flt(max_qty)

		item_group = frappe.get_cached_value("Item", self.production_item, "item_group")
		size_type = item_group and frappe.get_cached_value("Item Group", item_group, "custom_batch_size_type")

		# Fallback to Min/Max inference when the group flag isn't set
		if not size_type:
			if min_qty and max_qty and min_qty == max_qty:
				size_type = "Fixed"
			elif min_qty or max_qty:
				size_type = "Range"

		if size_type == "Fixed":
			bom_qty = flt(frappe.db.get_value("BOM", self.bom_no, "quantity")) if self.bom_no else 0
			if bom_qty and abs(flt(self.qty) - bom_qty) > 0.0000001:
				frappe.throw(
					_("Item {0} has a fixed batch size: Qty to Manufacture must be {1} (from BOM {2}).").format(
						frappe.bold(self.production_item), frappe.bold(bom_qty), self.bom_no
					)
				)
		elif size_type == "Range":
			if min_qty and flt(self.qty) < min_qty:
				frappe.throw(
					_("Qty to Manufacture ({0}) cannot be less than the Min WO Qty {1} for Item {2}.").format(
						flt(self.qty), frappe.bold(min_qty), frappe.bold(self.production_item)
					)
				)
			if max_qty and flt(self.qty) > max_qty:
				frappe.throw(
					_("Qty to Manufacture ({0}) cannot be more than the Max WO Qty {1} for Item {2}.").format(
						flt(self.qty), frappe.bold(max_qty), frappe.bold(self.production_item)
					)
				)

	def validate_transfer_against(self):
		if self.docstatus == 1:
			# Dispensing-Queue bypass: no Job Cards exist to transfer against, so force
			# "Work Order" even when the WO carries (inert) operations -- a "Job Card" value
			# would make update_work_order_qty skip the dispense entries, silently freezing
			# transferred_qty (queue readiness + the finish gate would never see the weighs).
			from medo_compliance.controller.dispensing import bypass_job_cards
			if bypass_job_cards():
				self.transfer_material_against = "Work Order"
		super().validate_transfer_against()

	def update_transferred_qty_for_required_items(self):
		# Mirrors WorkOrder.update_transferred_qty_for_required_items (v16); only the per-row
		# attribution for items split across several batch rows is Medo-specific.
		if self.skip_transfer:
			return

		transferred_by_key = self._material_transfer_qty_by_item_warehouse_and_operation()
		transferred_items = frappe._dict()
		for (item_code, _warehouse, _operation_row_id, _operation), qty in transferred_by_key.items():
			transferred_items[item_code] = flt(transferred_items.get(item_code)) + qty

		row_wise_serial_batch = frappe._dict({})
		if self.reserve_stock:
			row_wise_serial_batch = get_row_wise_serial_batch(self.name)

		transferred_by_row = distribute_transfers_over_rows(self.required_items, transferred_by_key)
		transferred_by_row.update(self._medo_split_transferred_by_row(transferred_items))

		for row in self.required_items:
			transferred_qty = transferred_by_row[row.name]
			row.db_set("transferred_qty", transferred_qty, update_modified=False)
			if self.reserve_stock:
				self.update_qty_in_stock_reservation(row, transferred_qty, row_wise_serial_batch)

		self.recompute_material_transferred_for_manufacturing(transferred_items)

	def _medo_split_transferred_by_row(self, transferred_items):
		"""Multi-batch split (custom): attribute per (item, batch) instead of spreading evenly.
		Dispensed actuals (from the dispense entries, returns netted) go to the row planning
		that batch (capped at its required_qty); the remainder -- batch-less actuals and
		over-plan excess -- fills the rows in order. Row totals always sum to the item total.
		Returns {row.name: qty} only for items that have more than one row."""
		from medo_compliance.controller.stock_entry import _dispensed_by_batch

		rows_by_item = {}
		for row in self.required_items:
			rows_by_item.setdefault(row.item_code, []).append(row)

		by_batch = None  # lazy: only queried when a split item exists
		result = {}
		for item_code, rows in rows_by_item.items():
			if len(rows) == 1:
				continue

			if by_batch is None:
				by_batch = _dispensed_by_batch(self.name)
			pool = flt(transferred_items.get(item_code) or 0.0)
			assigned = {}
			# pass 1: each planned row takes its own batch's actuals, capped at its plan
			for row in rows:
				take = 0.0
				if row.get("custom_batch"):
					take = min(flt(row.required_qty), flt(by_batch.get((item_code, row.custom_batch), 0.0)))
					take = min(take, pool)
				assigned[row.name] = take
				pool -= take
			# pass 2: remainder (batch-less actuals / over-plan excess) fills rows up to plan,
			# any final excess lands on the last row so the row sum equals the item total
			for row in rows:
				if pool <= 1e-9:
					break
				headroom = max(0.0, flt(row.required_qty) - assigned[row.name])
				take = min(headroom, pool)
				assigned[row.name] += take
				pool -= take
			if pool > 1e-9:
				assigned[rows[-1].name] += pool
			for row in rows:
				result[row.name] = flt(assigned[row.name])

		return result


def get_default_released_bom(item, project=None):
	"""Default BOM among the item's active BOMs in the 'Released' workflow state
	(a missing workflow_state counts as Released, matching released_bom_query)."""
	filters = {"item": item, "is_active": 1, "docstatus": ["<", 2]}
	if project:
		filters["project"] = project

	boms = frappe.get_all(
		"BOM",
		filters=filters,
		fields=["name", "workflow_state"],
		order_by="is_default desc, modified desc",
	)
	for bom in boms:
		if not bom.workflow_state or bom.workflow_state == "Released":
			return bom.name
	return None


@frappe.whitelist()
def get_item_details(item, project=None, skip_bom_info=False, throw=True):
	# Mirrors erpnext ... work_order.get_item_details (v16); BOM preselection is Medo-specific.
	frappe.has_permission("Item", "read", doc=item, throw=True)

	res = frappe.db.sql(
		"""
		select stock_uom, description, item_name, allow_alternative_item,
			include_item_in_manufacturing
		from `tabItem`
		where disabled=0
			and (end_of_life is null or end_of_life='0000-00-00' or end_of_life > %s)
			and name=%s
	""",
		(nowdate(), item),
		as_dict=1,
	)

	if not res:
		return {}

	res = res[0]
	if skip_bom_info:
		return res

	# BOMs in this site stay at docstatus 0 and use the BOM workflow; only a BOM in
	# the 'Released' workflow state may be preselected. The default BOM wins; if no
	# default is flagged, fall back to the most recently modified Released BOM.
	res["bom_no"] = get_default_released_bom(item, project)

	if not res["bom_no"]:
		variant_of = frappe.db.get_value("Item", item, "variant_of")

		if variant_of:
			res["bom_no"] = get_default_released_bom(variant_of)

	if not res["bom_no"]:
		if project:
			res = get_item_details(item, throw=throw)
			frappe.msgprint(
				_("Default BOM not found for Item {0} and Project {1}").format(item, project), alert=1
			)
		else:
			msg = _("Default BOM for {0} not found").format(item)
			frappe.msgprint(msg, raise_exception=throw, indicator="yellow", alert=(not throw))

			return res

	bom_data = frappe.db.get_value(
		"BOM",
		res["bom_no"],
		["project", "allow_alternative_item", "transfer_material_against", "item_name"],
		as_dict=1,
	)

	res["project"] = project or bom_data.pop("project")
	res.update(bom_data)
	res.update(check_if_scrap_warehouse_mandatory(res["bom_no"]))

	return res


from datetime import datetime

def fetch_batch_fefo(self):
	tab = self.required_items
	today = datetime.strptime(nowdate(), "%Y-%m-%d").date()

	lt = []
	for i in range(0, len(tab)):
		item_doc = frappe.get_doc("Item", tab[i].get("item_code"))
		if item_doc.has_batch_no == 1:
			if tab[i].get("custom_batch"):
				batch_list = []
				item_code = tab[i].get("item_code")
				warehouse = tab[i].get("source_warehouse")

				filters = {"item_code": item_code, "warehouse": warehouse}
				batches = get_batch_no(None, None, None, None, None, filters)
				for j in batches:
					batch_list.append(j[0])

				valid_batches = frappe.get_all(
					"Batch",
					filters={
						"name": ["in", batch_list],
						"disabled": ["!=", 1],
						"batch_qty": [">", 0]
					},
					fields=["name", "expiry_date"]
				)

				# Filter valid batches with expiry date not in the past
				valid_batches = [
					b for b in valid_batches
					if b.get("expiry_date") and datetime.strptime(str(b.get("expiry_date")), "%Y-%m-%d").date() >= today
				]

				if valid_batches:
					earliest_batch = min(valid_batches, key=lambda x: datetime.strptime(str(x["expiry_date"]), "%Y-%m-%d").date())
					new_batch_no = earliest_batch.get("name")

					if tab[i].get("custom_batch") != new_batch_no:
						frappe.msgprint(
							f"Please select batch <b>{new_batch_no}</b> for item <b>{tab[i].get('item_code')}</b> "
							f"because its expiry date is sooner: <b>{earliest_batch.get('expiry_date')}</b>."
						)

@frappe.whitelist()
def get_released_qty(batch_no, warehouse):
	"""Qty of a batch in a warehouse usable for production, read from the native
	stock ledger. Per spec, production may consume Released OR Conditional Released
	stock, so both dimensions count. Resolves direct-batch and bundle-based SLEs."""
	from medo_compliance.controller.inventory_status import releasable_qty

	if not batch_no or not warehouse:
		return 0
	return releasable_qty(batch_no, warehouse)
			
