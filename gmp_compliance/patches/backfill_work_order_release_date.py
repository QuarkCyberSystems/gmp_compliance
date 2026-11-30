import frappe


def execute():
	"""Backfill Work Order custom_release_date ("WO Release" on the Work Order print).

	The field was only ever set by the form script's before_submit, but releasing a WO goes
	through the workflow action (apply_workflow -> doc.submit() on the server), which never runs
	form scripts -- so every already-released Work Order has it empty. CustomWorkOrder.before_submit
	now stamps it; this fills in the history.

	Source of truth is the Version log entry that flipped the doc to docstatus=1 (the Release
	transition). WOs released before Version tracking / with no such entry fall back to their
	first submitted-side Version entry, then to `modified`. Idempotent: only touches empty values.
	"""
	wos = frappe.get_all(
		"Work Order",
		filters={"docstatus": 1, "custom_release_date": ["is", "not set"]},
		pluck="name",
	)
	if not wos:
		return

	filled = 0
	for name in wos:
		release_dt = _release_datetime(name)
		if not release_dt:
			continue
		frappe.db.set_value(
			"Work Order", name, "custom_release_date", release_dt.date(), update_modified=False
		)
		filled += 1

	frappe.db.commit()
	print(f"backfill_work_order_release_date: filled {filled} of {len(wos)} Work Orders")


def _release_datetime(work_order):
	"""When this Work Order was released, best-effort, newest source first."""
	rows = frappe.get_all(
		"Version",
		filters={"ref_doctype": "Work Order", "docname": work_order},
		fields=["creation", "data"],
		order_by="creation asc",
	)
	for row in rows:
		# The submit itself: ["docstatus", 0, 1] inside the diff's "changed" list.
		if '"docstatus",0,1' in (row.data or "").replace(" ", ""):
			return row.creation

	from frappe.utils import get_datetime

	modified = frappe.db.get_value("Work Order", work_order, "modified")
	return get_datetime(modified) if modified else None
