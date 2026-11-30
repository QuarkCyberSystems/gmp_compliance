"""KPI methods for the GMP Compliance workspace's Custom Number Cards.

Each returns the Number Card "Custom" contract: {value, fieldtype, route, route_options}.
Quantities come from the stock ledger's Inventory Status dimension, resolving both direct-batch
and Serial-and-Batch-Bundle ledger rows (this site tracks batches through bundles).
"""

import frappe
from frappe.utils import add_days, nowdate

_BATCH_BALANCES = """
	select batch, status, sum(qty) as qty from (
		select sle.batch_no as batch, sle.inventory_status as status, sle.actual_qty as qty
		from `tabStock Ledger Entry` sle
		where sle.is_cancelled = 0 and ifnull(sle.batch_no, '') != ''
		union all
		select sbe.batch_no, sle.inventory_status, sbe.qty
		from `tabStock Ledger Entry` sle
		join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
		where sle.is_cancelled = 0 and ifnull(sle.batch_no, '') = ''
	) t
	group by batch, status
	having sum(qty) > 0.0001
"""


def _batches_with_stock(status=None):
	rows = frappe.db.sql(_BATCH_BALANCES, as_dict=True)
	return sorted({r.batch for r in rows if status is None or r.status == status})


@frappe.whitelist()
def batches_awaiting_release(filters=None):
	"""Lots holding Quarantine stock -- received or produced, not yet released by QC/QP."""
	frappe.has_permission("Batch", "read", throw=True)
	batches = _batches_with_stock("Quarantine")
	return {
		"value": len(batches),
		"fieldtype": "Int",
		"route": ["query-report", "Inventory Status Balance"],
		"route_options": {"status": "Quarantine"},
	}


@frappe.whitelist()
def batches_expiring_or_retest_due(filters=None, days=90):
	"""Lots with stock on hand whose expiry or retest date falls within `days` (or has passed)."""
	frappe.has_permission("Batch", "read", throw=True)
	horizon = add_days(nowdate(), int(days))
	in_stock = _batches_with_stock()
	due = []
	if in_stock:
		# Compare in Python: a "<=" filter on an empty date matches (Frappe coalesces NULL to
		# 0001-01-01), which would count every batch without a retest date as due.
		horizon = frappe.utils.getdate(horizon)
		for b in frappe.get_all("Batch", filters={"name": ["in", in_stock]},
		                        fields=["name", "expiry_date", "custom_retesting_date"]):
			dates = [d for d in (b.expiry_date, b.custom_retesting_date) if d]
			if dates and min(dates) <= horizon:
				due.append(b.name)
	return {
		"value": len(due),
		"fieldtype": "Int",
		"route": ["List", "Batch"],
		"route_options": {"name": ["in", due or ["-"]]},
	}
