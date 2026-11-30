"""GMP control checks on top of the end-to-end run (`demo.e2e`). Each check states what the
app must do and reports PASS / FAIL; nothing here is required for the production flow itself.

    bench --site <site> execute medo_compliance.demo.checks.run --kwargs "{'company': 'ZPharma'}"

Covers what the happy path does not touch:
  * supplier qualification gates: a Blocked Supplier Status, and a Manufacturer Chain source
  * GMP guards that must refuse: disallowed status transition, editing a Released BOM
  * password e-signatures by role users (writes Signature Log) and per-role permissions
  * the app's script reports and print formats (BOM Print, Work Order Print, Incoming Inspection)
"""

import frappe
from frappe.utils import add_days, nowdate

from medo_compliance.demo.e2e import _wh, advance, log, release_batch, save_labels
from medo_compliance.demo.masters import DEMO_PASSWORD, SECOND_SUPPLIER, get_department

RESULTS = []
COMPANY = "ZPharma"  # set by run(company=...)


def check(name, fn, expect_error=None):
	"""Run `fn`; with `expect_error`, PASS only if it raises and the message contains that text."""
	frappe.db.savepoint("demo_chk")
	try:
		out = fn()
	except Exception as e:
		frappe.db.rollback(save_point="demo_chk")
		frappe.clear_messages()
		msg = frappe.utils.strip_html(str(e))[:220]
		ok = bool(expect_error) and expect_error.lower() in msg.lower()
		RESULTS.append((name, ok, msg))
		print(f"[{'PASS' if ok else 'FAIL'}] {name}: {'refused - ' if ok else 'error - '}{msg}")
		return None
	if expect_error:
		frappe.db.rollback(save_point="demo_chk")
		RESULTS.append((name, False, "was NOT refused"))
		print(f"[FAIL] {name}: was NOT refused")
		return None
	RESULTS.append((name, True, str(out)[:220]))
	print(f"[PASS] {name}: {str(out)[:220]}")
	return out


def _po(supplier_name, item_code, qty, company=None):
	company = company or COMPANY
	supplier = frappe.db.get_value("Supplier", {"supplier_name": supplier_name})
	po = frappe.get_doc({
		"doctype": "Purchase Order", "company": company, "supplier": supplier,
		"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 7),
		"custom_department": get_department(company),
		"items": [{"item_code": item_code, "qty": qty, "rate": 5, "warehouse": _wh("Stores", company),
		           "schedule_date": add_days(nowdate(), 7)}],
	})
	po.insert(ignore_permissions=True)
	return po


# ---------------------------------------------------------------------------------------------
def qualification():
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	check("PO refused for a Blocked Supplier Status (Mg Stearate / Demo Excipients Trading)",
	      lambda: _po(SECOND_SUPPLIER, "RM-MGST-001", 5).name, expect_error="Supplier Status")

	def chain_source():
		po = advance(_po(SECOND_SUPPLIER, "RM-MCC-001", 20), "Approved")
		pr = make_purchase_receipt(po.name)
		row = pr.items[0]
		row.custom_vendor_lot_no = "VL-CHAIN-MCC-001"
		row.custom_manufacturing_date = add_days(nowdate(), -30)
		row.custom_expiry_date = add_days(nowdate(), 700)
		ssl = frappe.db.get_value("Supplier Status",
		                          {"party": po.supplier, "based_on_value": "RM-MCC-001", "docstatus": 1})
		row.custom_supplier_status = ssl
		pr.insert(ignore_permissions=True)
		pr.submit()
		batch = frappe.db.get_value("Purchase Receipt Item", row.name, "batch_no")
		status = frappe.db.get_value("Stock Ledger Entry", {"voucher_no": pr.name, "is_cancelled": 0}, "inventory_status")
		chain = frappe.db.get_value("Supplier Status", ssl, "custom_manufacturer_chain")
		return (f"{po.name} -> {pr.name}: batch {batch} received as {status}, qualified via chain {chain}, "
		        f"batch counter {frappe.db.get_value('Supplier Status', ssl, 'custom_batch_counter')}")

	check("Purchase from a Manufacturer Chain-qualified source (MCC)", chain_source)


def guards():
	from medo_compliance.medo_compliance.doctype.inventory_status_change.inventory_status_change import get_table

	fg = frappe.db.get_value("Batch", {"item": "FG-PARA-500"}, "name", order_by="creation asc")

	def bad_transition():
		rows = [r for r in get_table(fg) if r["current_status"] == "Released"]
		isc = frappe.get_doc({
			"doctype": "Inventory Status Change", "batch_no": fg, "item": "FG-PARA-500",
			"status": "Conditional Released", "remarks": "demo: should be refused",
			"table_tixd": [dict(r, conditional_released=r["qty"]) for r in rows],
		})
		isc.insert(ignore_permissions=True)
		isc.submit()
		return isc.name

	check(f"Released -> Conditional Released on {fg} refused (no transition rule)", bad_transition,
	      expect_error="not permitted")

	def edit_released_bom():
		bom = frappe.get_doc("BOM", {"item": "FG-PARA-500", "workflow_state": "Released"})
		bom.items[0].qty = 51
		bom.save(ignore_permissions=True)
		return bom.name

	check("Editing a Released BOM refused", edit_released_bom, expect_error="Released")


# ---------------------------------------------------------------------------------------------
def signatures_and_roles():
	"""QC signs and releases a new raw-material lot as themselves; the operator tries a QC action."""
	from medo_compliance.controller.batch import validate_password1

	lot = frappe.db.get_value("Batch", {"custom_vendor_lot_no": "VL-CHAIN-MCC-001"})
	if not lot:
		print("[SKIP] no chain-sourced lot to release")
		return

	def operator_cannot_release():
		frappe.set_user("demo.operator@example.com")
		try:
			return release_batch(lot, remarks="operator attempt - must be refused")
		finally:
			frappe.set_user("Administrator")

	# Before QC releases it, so the lot is still in Quarantine.
	check(f"Weighing operator cannot release Quarantine lot {lot}", operator_cannot_release,
	      expect_error="not authorized")

	def qc_release():
		frappe.set_user("demo.qc@example.com")
		try:
			validate_password1(DEMO_PASSWORD, "Batch", lot, "Release to Released (QC e-signature)")
			isc = release_batch(lot, remarks="QC release by demo.qc (e-signed)")
			owner = frappe.db.get_value("Inventory Status Change", isc, ["owner", "username", "signature_timestamp"])
			return f"{isc} by {owner}"
		finally:
			frappe.set_user("Administrator")

	check(f"QC user e-signs and releases chain-sourced lot {lot}", qc_release)

	def wrong_password():
		frappe.set_user("demo.qc@example.com")
		try:
			return validate_password1("wrong-password", "Batch", lot, "should fail")
		finally:
			frappe.set_user("Administrator")

	check("E-signature with a wrong password refused", wrong_password, expect_error="Incorrect password")

	def narcotic_signature():
		from medo_compliance.weighing_module.api import record_narcotic_signature

		wo = frappe.db.get_value("Work Order", {"production_item": "FG-PARA-500"}, "name", order_by="creation desc")
		frappe.set_user("demo.operator@example.com")
		try:
			return record_narcotic_signature(item_code="RM-PARA-001", work_order=wo, qty=1,
			                                 approver_user="demo.narcotic@example.com", password=DEMO_PASSWORD)
		finally:
			frappe.set_user("Administrator")

	check("Narcotic second-operator e-signature recorded", narcotic_signature)
	log(f"Signature Log rows: {frappe.get_all('Signature Log', fields=['name', 'user', 'dt', 'dn', 'activity'])}")


# ---------------------------------------------------------------------------------------------
def reports():
	from frappe.desk.query_report import run as run_report

	wo = frappe.db.get_value("Work Order", {"production_item": "FG-PARA-500"}, "name", order_by="creation desc")
	fg = frappe.db.get_value("Batch", {"item": "FG-PARA-500"}, "name", order_by="creation desc")
	cases = {
		"Inventory Status Balance": {"company": COMPANY},
		"Inventory Status Change Report": {"from_date": add_days(nowdate(), -30), "to_date": nowdate()},
		"Reduced Testing": {},
		"Work Order Stock Demand": {"company": COMPANY},
		"Weighing Report": {"work_order": wo, "batch_no": fg},
	}
	for name, filters in cases.items():
		def go(name=name, filters=filters):
			r = run_report(name, filters=filters, ignore_prepared_report=True)
			return f"{len(r.get('result') or [])} rows, {len(r.get('columns') or [])} columns"
		check(f"Report: {name}", go)


def print_formats():
	wo = frappe.db.get_value("Work Order", {"production_item": "FG-PARA-500"}, "name", order_by="creation desc")
	bom = frappe.db.get_value("BOM", {"item": "FG-PARA-500", "workflow_state": "Released"})
	pr = frappe.db.get_value("Purchase Receipt", {"docstatus": 1}, "name", order_by="creation asc")
	for fmt, dt, dn in [("BOM Print", "BOM", bom), ("Work Order Print", "Work Order", wo),
	                    ("FAL Incoming Inspection Form (PR)", "Purchase Receipt", pr)]:
		def go(fmt=fmt, dt=dt, dn=dn):
			html = frappe.get_print(dt, dn, print_format=fmt)
			save_labels(f"print_{fmt.split(' (')[0].lower().replace(' ', '_')}", html)
			found = [s for s in ("Ph. Eur.", "USP-NF", "Rack A1", "Rack B2", "Rack B3", "Cage 1") if s in html]
			return f"{dt} {dn}: {len(html)} chars, spec/location shown: {found or 'none'}"
		check(f"Print format: {fmt}", go)


def run(company="ZPharma"):
	global COMPANY
	COMPANY = company
	frappe.set_user("Administrator")
	RESULTS.clear()
	print("== qualification"); qualification()
	print("== guards"); guards()
	print("== e-signatures & roles"); signatures_and_roles()
	print("== reports"); reports()
	print("== print formats"); print_formats()
	frappe.db.commit()
	passed = sum(1 for _n, ok, _m in RESULTS if ok)
	print(f"== {passed}/{len(RESULTS)} checks passed")
	return [(n, "PASS" if ok else "FAIL", m) for n, ok, m in RESULTS]
