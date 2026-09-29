# Copyright (c) 2025, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Work Order Stock Demand — work-order-wise material-shortage report.

Redesign (2026-06-26):
  * **Work-order-wise** grouped tree: one parent row per Work Order, one child row per
    component (raw / packaging material). The old report aggregated demand by item across
    all WOs, hiding which order was short.
  * **Respects inventory batch status.** "Available" counts ONLY manufacturing-consumable
    stock — Released + Conditional Released (MANUFACTURING_STATUSES) — read from the native
    Stock Ledger `inventory_status` dimension. Quarantine is shown as a separate "in QC"
    pipeline; Rejected/Blocked are never available.
  * **Excludes the dispensing-flow warehouses** configured in Medo Settings
    (Staging / Weighing / WIP, via pick_list_excluded_warehouses). Stock already moved there
    is committed to an in-process WO and must not be offered to a Not-Started WO.
  * **Scope = Not Started WOs only.** In-Process WOs have already transferred their material
    to Staging, so they no longer represent open raw-material demand.
  * **Outstanding demand** = required_qty - transferred_qty (not gross required).
  * **Cross-WO contention** is resolved by allocating the usable pool to WOs in priority
    order (planned start date, then creation), so a later WO sees only what earlier WOs leave.
"""

import frappe
from frappe import _
from frappe.utils import flt
from frappe.utils.nestedset import get_descendants_of

from medo_compliance.controller.inventory_status import MANUFACTURING_STATUSES

PIPELINE_STATUSES = ("Quarantine",)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns = get_columns()
	data = get_data(filters)
	return columns, data


def get_columns():
	return [
		{"label": _("Work Order"), "fieldname": "work_order", "fieldtype": "Link",
		 "options": "Work Order", "width": 200},
		{"label": _("Component"), "fieldname": "item", "fieldtype": "Link",
		 "options": "Item", "width": 170},
		{"label": _("Component Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 220},
		{"label": _("Produces"), "fieldname": "production_item", "fieldtype": "Link",
		 "options": "Item", "width": 140},
		{"label": _("Make Qty"), "fieldname": "wo_qty", "fieldtype": "Float", "width": 90},
		{"label": _("Planned Start"), "fieldname": "planned_start_date", "fieldtype": "Date", "width": 110},
		{"label": _("Required"), "fieldname": "required_qty", "fieldtype": "Float", "width": 95},
		{"label": _("Outstanding"), "fieldname": "outstanding_qty", "fieldtype": "Float", "width": 105},
		{"label": _("Released (Total)"), "fieldname": "available_released", "fieldtype": "Float", "width": 120},
		{"label": _("Allocated"), "fieldname": "allocated_qty", "fieldtype": "Float", "width": 100},
		{"label": _("In QC (Pipeline)"), "fieldname": "pipeline_qty", "fieldtype": "Float", "width": 120},
		{"label": _("Shortfall"), "fieldname": "shortfall_qty", "fieldtype": "Float", "width": 100},
		{"label": _("Coverage"), "fieldname": "coverage", "fieldtype": "Data", "width": 90},
	]


def get_data(filters):
	hide_covered = int(filters.get("hide_covered", 1))
	# Display filter only — allocation still runs over ALL Not-Started WOs (below) so a single
	# selected WO sees the pool net of the higher-priority WOs ahead of it, not the full pool.
	only_wo = filters.get("work_order")

	work_orders = _get_work_orders(filters)
	if not work_orders:
		return []

	item_codes = {woi["item"] for wo in work_orders for woi in wo["components"]}
	released, quarantine = _available_by_item(item_codes, filters.get("company"))

	# Allocate the usable (and then the QC-pipeline) pool across WOs in priority order.
	# work_orders is already sorted by planned start date, then creation.
	released_pool = dict(released)
	pipeline_pool = dict(quarantine)

	data = []
	for wo in work_orders:
		# Every WO drains the pools (preserving priority order); `emit` decides display only.
		emit = (not only_wo) or wo["name"] == only_wo
		child_rows = []
		wo_shortfall = 0.0
		short_count = 0

		for woi in wo["components"]:
			item = woi["item"]
			outstanding = max(flt(woi["required_qty"]) - flt(woi["transferred_qty"]), 0.0)

			avail = flt(released_pool.get(item, 0.0))
			allocated = min(outstanding, avail)
			released_pool[item] = avail - allocated

			remaining = outstanding - allocated
			pool_q = flt(pipeline_pool.get(item, 0.0))
			pipeline = min(remaining, pool_q)
			pipeline_pool[item] = pool_q - pipeline

			shortfall = remaining - pipeline

			if allocated >= outstanding - 0.0001:
				coverage = "OK"
			elif shortfall <= 0.0001:
				coverage = "In QC"
			else:
				coverage = "Short"

			if coverage != "OK":
				short_count += 1
			wo_shortfall += shortfall

			if not emit or (hide_covered and coverage == "OK"):
				continue

			child_rows.append({
				"indent": 1,
				"item": item,
				"item_name": woi["item_name"],
				"required_qty": flt(woi["required_qty"]),
				"outstanding_qty": outstanding,
				"available_released": flt(released.get(item, 0.0)),
				"allocated_qty": allocated,
				"pipeline_qty": pipeline,
				"shortfall_qty": shortfall,
				"coverage": coverage,
			})

		# Skip WOs filtered out for display, or fully-covered WOs when hiding covered rows.
		if not emit or (hide_covered and not child_rows):
			continue

		data.append({
			"indent": 0,
			"work_order": wo["name"],
			"production_item": wo["production_item"],
			"wo_qty": flt(wo["wo_qty"]),
			"planned_start_date": wo["planned_start_date"],
			"shortfall_qty": wo_shortfall if wo_shortfall > 0.0001 else None,
			"coverage": _("{0} short").format(short_count) if short_count else "OK",
		})
		data.extend(child_rows)

	return data


def _get_work_orders(filters):
	"""Submitted Not-Started WOs (with their components), ordered by allocation priority."""
	conditions = ["wo.docstatus = 1", "wo.status = 'Not Started'"]
	params = {}
	if filters.get("company"):
		conditions.append("wo.company = %(company)s")
		params["company"] = filters.get("company")

	rows = frappe.db.sql("""
		SELECT
			wo.name, wo.production_item, wo.qty AS wo_qty,
			wo.planned_start_date, wo.creation,
			woi.item_code AS item, woi.item_name,
			woi.required_qty, woi.transferred_qty
		FROM `tabWork Order` wo
		JOIN `tabWork Order Item` woi ON woi.parent = wo.name
		WHERE {conditions}
		ORDER BY (wo.planned_start_date IS NULL), wo.planned_start_date, wo.creation, wo.name
	""".format(conditions=" AND ".join(conditions)), params, as_dict=True)

	work_orders = []
	by_name = {}
	for r in rows:
		wo = by_name.get(r.name)
		if not wo:
			wo = {
				"name": r.name,
				"production_item": r.production_item,
				"wo_qty": r.wo_qty,
				"planned_start_date": r.planned_start_date,
				"components": [],
			}
			by_name[r.name] = wo
			work_orders.append(wo)
		wo["components"].append({
			"item": r.item,
			"item_name": r.item_name,
			"required_qty": r.required_qty,
			"transferred_qty": r.transferred_qty,
		})
	return work_orders


def _available_by_item(item_codes, company=None):
	"""Per-item available stock split into (released, quarantine), read from the SLE
	inventory-status dimension, EXCLUDING the dispensing-flow warehouses configured in
	Medo Settings (stock there is already committed to in-process WOs)."""
	if not item_codes:
		return {}, {}

	statuses = tuple(MANUFACTURING_STATUSES) + PIPELINE_STATUSES
	params = {
		"item_codes": tuple(item_codes),
		"statuses": statuses,
	}
	conditions = [
		"is_cancelled = 0",
		"inventory_status IN %(statuses)s",
		"item_code IN %(item_codes)s",
	]
	if company:
		conditions.append("company = %(company)s")
		params["company"] = company

	excluded = _excluded_warehouses()
	if excluded:
		conditions.append("warehouse NOT IN %(excluded)s")
		params["excluded"] = tuple(excluded)

	rows = frappe.db.sql("""
		SELECT item_code, inventory_status, SUM(actual_qty) AS qty
		FROM `tabStock Ledger Entry`
		WHERE {conditions}
		GROUP BY item_code, inventory_status
	""".format(conditions=" AND ".join(conditions)), params, as_dict=True)

	released, quarantine = {}, {}
	for r in rows:
		bucket = released if r.inventory_status in MANUFACTURING_STATUSES else quarantine
		bucket[r.item_code] = bucket.get(r.item_code, 0.0) + flt(r.qty)
	return released, quarantine


def _excluded_warehouses():
	"""Leaf warehouses to exclude from availability: the Medo-Settings dispensing-flow
	warehouses (Staging / Weighing / WIP), expanded so a configured group warehouse also
	excludes its descendants (SLEs live on leaf warehouses)."""
	from medo_compliance.controller.pick_list import get_pick_excluded_warehouses

	configured = get_pick_excluded_warehouses()
	leaves = set()
	for wh in configured:
		leaves.add(wh)
		if frappe.db.get_value("Warehouse", wh, "is_group"):
			leaves.update(get_descendants_of("Warehouse", wh))
	return leaves
