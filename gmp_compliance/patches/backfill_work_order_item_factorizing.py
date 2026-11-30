import frappe


def execute():
	"""Stamp Work Order Item.custom_factorizing from the BOM line it came from.

	The flag is new (the Required Items grid now shows which materials are assay-adjusted) and is
	set on every draft save from here on. Existing Work Orders -- especially submitted ones, which
	never re-run validate -- are filled in once from their BOM. Idempotent.
	"""
	rows = frappe.db.sql(
		"""
		select woi.name
		from `tabWork Order Item` woi
		inner join `tabWork Order` wo on wo.name = woi.parent
		inner join `tabBOM Item` bi on bi.parent = wo.bom_no and bi.item_code = woi.item_code
		where bi.custom_factorizing = 1
		  and ifnull(woi.custom_factorizing, 0) = 0
		""",
		pluck=True,
	)
	if not rows:
		return

	for chunk in (rows[i : i + 500] for i in range(0, len(rows), 500)):
		frappe.db.sql(
			"update `tabWork Order Item` set custom_factorizing = 1 where name in %(names)s",
			{"names": tuple(chunk)},
		)

	frappe.db.commit()
	print(f"backfill_work_order_item_factorizing: stamped {len(rows)} Work Order Item rows")
