import frappe


def execute():
	"""Backfill custom_released_user / custom_released_datetime on already-released Work Orders.

	Both fields are new (the Work Order print now carries a "Released" sign-off block like the BOM
	print) and are stamped going forward in CustomWorkOrder.before_submit. For WOs released before
	that, the Version log entry that flipped the doc to docstatus=1 IS the release: its `owner` is
	the user who pressed Release and its `creation` is when. Idempotent: only fills empty values.
	"""
	wos = frappe.get_all(
		"Work Order",
		filters={"docstatus": 1, "custom_released_user": ["is", "not set"]},
		pluck="name",
	)
	if not wos:
		return

	filled = 0
	for name in wos:
		version = _release_version(name)
		if not version:
			continue
		frappe.db.set_value(
			"Work Order",
			name,
			{"custom_released_user": version.owner, "custom_released_datetime": version.creation},
			update_modified=False,
		)
		filled += 1

	frappe.db.commit()
	print(f"backfill_work_order_released_by: filled {filled} of {len(wos)} Work Orders")


def _release_version(work_order):
	"""The Version row for this Work Order's submit (["docstatus",0,1] in its diff), if any."""
	rows = frappe.get_all(
		"Version",
		filters={"ref_doctype": "Work Order", "docname": work_order},
		fields=["owner", "creation", "data"],
		order_by="creation asc",
	)
	for row in rows:
		if '"docstatus",0,1' in (row.data or "").replace(" ", ""):
			return row
	return None
