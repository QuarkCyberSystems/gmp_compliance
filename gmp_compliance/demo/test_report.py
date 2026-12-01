"""Functional test report: real entries for every GMP Compliance function, written to an HTML file.

    bench --site <test-site> execute gmp_compliance.demo.test_report.run --kwargs "{'company': '<Company>'}"

Every step makes an actual entry in the system, as the user who would do it (Administrator, QC,
QP or the weighing operator), and records:
  * the input it gave,
  * what is expected,
  * the output, READ BACK FROM THE DATABASE after the action (stock ledger, document fields,
    signature log...), not what the code under test returned,
  * PASS / FAIL, the documents created (with links) and, for labels and print formats, the
    rendered output.
Negative steps try something the system must refuse; they pass only if it is refused with the
expected message, and their entries are rolled back. Anything that is not refused is a FAIL and is
listed under Findings. Nothing in the report is written by hand.

Use a TEST site: the run creates purchase orders, batches, stock entries, work orders, etc.
"""

import html
import json
import os
import subprocess
import time
import traceback

import frappe
from frappe.model.workflow import apply_workflow, get_transitions
from frappe.utils import add_days, flt, now_datetime, nowdate

from gmp_compliance.demo import e2e
from gmp_compliance.demo import masters as M

QC, QP, OPERATOR = "demo.qc@example.com", "demo.qp@example.com", "demo.operator@example.com"
STEPS = []
CTX = {}


class Skip(Exception):
	pass


# ---------------------------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------------------------
def need(*keys):
	missing = [k for k in keys if k not in CTX]
	if missing:
		raise Skip(f"depends on an earlier step that did not complete ({', '.join(missing)})")


def step(section, title, inputs, expected, fn, user="Administrator", expect_error=None):
	"""Run one step and record it.

	fn() returns a dict: output (dict, read back from the DB), docs [(doctype, name)],
	checks [(description, bool)], evidence [(title, html)]. A positive step is committed;
	a negative step (expect_error) is always rolled back."""
	rec = {"section": section, "title": title, "user": user, "inputs": inputs, "expected": expected,
	       "started": str(now_datetime()), "output": None, "docs": [], "checks": [], "evidence": [],
	       "result": None, "error": None}
	frappe.db.savepoint("report_step")
	frappe.set_user(user)
	t0 = time.time()
	try:
		res = fn() or {}
		if expect_error:
			frappe.db.rollback(save_point="report_step")
			rec["result"] = "FAIL"
			rec["error"] = "The system did NOT refuse this. Entry rolled back by the test."
			rec["output"] = res.get("output")
		else:
			rec.update({k: res.get(k, rec[k]) for k in ("output", "docs", "checks", "evidence")})
			rec["result"] = "PASS" if all(ok for _d, ok in rec["checks"]) else "FAIL"
			frappe.db.commit()
	except Skip as e:
		frappe.db.rollback(save_point="report_step")
		rec["result"], rec["error"] = "SKIP", str(e)
	except Exception as e:
		frappe.db.rollback(save_point="report_step")
		msg = frappe.utils.strip_html(str(e)).strip()
		if expect_error and expect_error.lower() in msg.lower():
			rec["result"] = "PASS"
			rec["output"] = {"refused with": msg}
		else:
			rec["result"] = "FAIL"
			rec["error"] = msg or repr(e)
			rec["trace"] = traceback.format_exc()[-2500:]
	finally:
		frappe.clear_messages()
		frappe.set_user("Administrator")
	rec["seconds"] = round(time.time() - t0, 2)
	STEPS.append(rec)
	print(f"[{rec['result']}] {section} | {title}" + (f" -- {rec['error'][:150]}" if rec["error"] else ""))
	return rec


# ---------------------------------------------------------------------------------------------
# Read-back helpers (straight from the stock ledger / tables)
# ---------------------------------------------------------------------------------------------
def ledger(batch):
	"""{warehouse: {status: qty}} the batch holds now, from the stock ledger."""
	rows = frappe.db.sql(
		"""
		select warehouse, ifnull(status, '') status, sum(q) qty from (
			select sle.warehouse, sle.inventory_status status, sle.actual_qty q
			from `tabStock Ledger Entry` sle where sle.batch_no=%(b)s and sle.is_cancelled=0
			union all
			select sle.warehouse, sle.inventory_status status, sbe.qty q
			from `tabStock Ledger Entry` sle
			join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
			where sbe.batch_no=%(b)s and sle.is_cancelled=0 and ifnull(sle.batch_no,'')=''
		) t group by warehouse, status having abs(sum(q)) > 0.0001
		""",
		{"b": batch}, as_dict=True,
	)
	out = {}
	for r in rows:
		out.setdefault(r.warehouse, {})[r.status or "(none)"] = flt(r.qty, 4)
	return out


def status_total(batch, status):
	return flt(sum(s.get(status, 0) for s in ledger(batch).values()), 4)


def wh(name):
	return e2e._wh(name, CTX["company"])


def walk_workflow(doc, target):
	"""Apply forward workflow actions until `target`, recording each transition."""
	trail = []
	for _ in range(10):
		if doc.get("workflow_state") == target:
			return doc, trail
		actions = [t.action for t in get_transitions(doc) if t.action not in e2e.SKIP_ACTIONS]
		if not actions:
			raise Exception(f"{doc.doctype} {doc.name}: no forward action from {doc.workflow_state}")
		before = doc.workflow_state
		doc = apply_workflow(doc, actions[0])
		trail.append({"from": before, "action": actions[0], "to": doc.workflow_state, "by": frappe.session.user})
	raise Exception(f"{doc.doctype} {doc.name} did not reach {target}")


def material_receipt(item, qty, batch_id, status="Quarantine"):
	"""Receive a separate lot straight into Stores (used by the batch-lifecycle steps)."""
	batch = frappe.get_doc({"doctype": "Batch", "item": item, "batch_id": batch_id,
	                        "manufacturing_date": add_days(nowdate(), -30),
	                        "expiry_date": add_days(nowdate(), 700)}).insert(ignore_permissions=True)
	se = frappe.get_doc({
		"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": CTX["company"],
		"items": [{"item_code": item, "qty": qty, "t_warehouse": wh("Stores"), "basic_rate": 5,
		           "use_serial_batch_fields": 1, "batch_no": batch.name, "inventory_status": status}],
	})
	se.insert(ignore_permissions=True)
	se.submit()
	return batch.name, se.name


def isc(batch, item, moves, remarks=None, status=None):
	"""Submit an Inventory Status Change moving `moves` {target_field: qty|'all'} out of Quarantine."""
	from gmp_compliance.gmp_compliance.doctype.inventory_status_change.inventory_status_change import get_table

	rows = [r for r in get_table(batch) if r["current_status"] == "Quarantine"]
	if not rows:
		raise Exception(f"batch {batch} has no Quarantine stock")
	table = [dict(r, **{k: (r["qty"] if v == "all" else v) for k, v in moves.items()}) for r in rows]
	doc = frappe.get_doc({"doctype": "Inventory Status Change", "batch_no": batch, "item": item,
	                      "status": status or "Released", "remarks": remarks, "table_tixd": table})
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name


def label_html(names):
	from gmp_compliance.controller.label_tracker import get_label_print_html

	if not names:
		return None
	out = get_label_print_html(json.dumps(names))
	return out if isinstance(out, str) else (out or {}).get("print_html")


def new_po(supplier_name, item_code, qty):
	po = frappe.get_doc({
		"doctype": "Purchase Order", "company": CTX["company"],
		"supplier": frappe.db.get_value("Supplier", {"supplier_name": supplier_name}),
		"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 7),
		"custom_department": M.get_department(CTX["company"]),
		"items": [{"item_code": item_code, "qty": qty, "rate": 5, "warehouse": wh("Stores"),
		           "schedule_date": add_days(nowdate(), 7)}]})
	po.insert(ignore_permissions=True)
	return po


# ---------------------------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------------------------
def s_setup(company):
	S = "1. Setup and master data"

	def masters():
		out = M.setup(company)
		items = []
		for code in [r[0] for r in M.RAW_MATERIALS] + [M.FG_ITEM[0]]:
			i = frappe.db.get_value("Item", code, ["item_group", "has_batch_no", "create_new_batch",
			                                       "batch_number_series", "custom_min_wo_qty", "custom_max_wo_qty"], as_dict=True)
			items.append(dict(item=code, **i))
		ssl = frappe.get_all("Supplier Status", fields=["name", "party", "based_on_value as item", "custom_estatus_ as status",
		                                               "disabled", "custom_valid_to as valid_to"], order_by="name")
		users = {u: [r for r in sorted(frappe.get_roles(u)) if r not in ("All", "Guest", "Desk User")] for u in (QC, QP, OPERATOR)}
		main = frappe.db.get_value("Supplier", {"supplier_name": M.SUPPLIER})
		main_ok = {s.item for s in ssl if s.party == main and s.status == "Approved" and not s.disabled}
		blocked = [s for s in ssl if s.item == "RM-MGST-001" and s.status == "Blocked"]
		return {"output": {"warehouses": out["warehouses"], "manufacturer": out["manufacturer"],
		                   "manufacturer chain": out["chain"], "items": items, "supplier statuses": ssl, "users and roles": users},
		        "docs": [("Manufacturer", out["manufacturer"]), ("Manufacturer Chain", out["chain"])],
		        "checks": [("raw materials are batch-tracked", all(i["has_batch_no"] for i in items[:3])),
		                   ("main supplier Approved for all 3 raw materials", main_ok >= {r[0] for r in M.RAW_MATERIALS}),
		                   ("second supplier Blocked for Magnesium Stearate", bool(blocked))]}

	step(S, "Create demo master data (items, supplier statuses, manufacturer chain, warehouses, users)",
	     {"company": company, "supplier": M.SUPPLIER, "second supplier": M.SECOND_SUPPLIER,
	      "raw materials": [r[:3] for r in M.RAW_MATERIALS], "finished item": M.FG_ITEM[:3]},
	     "Masters exist; raw materials batch-tracked; supplier qualification set up", masters)

	def settings():
		perm = {r: bool(frappe.db.exists("Custom DocPerm", {"parent": "Batch", "role": r, "read": 1})
		                or frappe.db.exists("DocPerm", {"parent": "Batch", "role": r, "read": 1})) for r in ("QC", "QP")}
		shipped = {r: bool(frappe.db.exists("DocPerm", {"parent": "Batch", "role": r, "read": 1})) for r in ("QC", "QP")}
		out = {
			"Stock Settings > Activate Serial / Batch No": frappe.db.get_single_value("Stock Settings", "enable_serial_and_batch_no_for_item"),
			"Inventory status enforcement (Medo Settings)": frappe.db.get_single_value("Medo Settings", "inventory_status_enforcement"),
			"active workflows": frappe.get_all("Workflow", filters={"is_active": 1}, pluck="document_type"),
			"inventory status transition rules": frappe.db.count("Inventory Status Transition Rule"),
			"label types": frappe.get_all("Label Type", pluck="name"),
			"QC / QP can read Batch on this site": perm,
			"... of which shipped by the app (not added by the demo setup)": shipped,
		}
		return {"output": out, "checks": [
			("batch switch on", out["Stock Settings > Activate Serial / Batch No"] == 1),
			("enforcement is Enforce", out["Inventory status enforcement (Medo Settings)"] == "Enforce"),
			("PO, BOM, WO and Supplier Status workflows active",
			 {"Purchase Order", "BOM", "Work Order", "Supplier Status"} <= set(out["active workflows"])),
			("transition rules loaded", out["inventory status transition rules"] > 0),
			("QC and QP can read Batch without manual setup (app ships the permission)", all(shipped.values()))]}

	step(S, "Check the configuration the GMP controls depend on", {}, "Batch tracking on, enforcement on, workflows active, "
	     "QC/QP permissions present", settings)


def s_qualification():
	S = "2. Supplier qualification"

	step(S, "Purchase Order for an item whose Supplier Status is Blocked",
	     {"supplier": M.SECOND_SUPPLIER, "item": "RM-MGST-001", "qty": 5},
	     "Refused: no Approved Supplier Status", lambda: new_po(M.SECOND_SUPPLIER, "RM-MGST-001", 5) and {},
	     expect_error="Supplier Status")

	def chain_purchase():
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		po, trail = walk_workflow(new_po(M.SECOND_SUPPLIER, "RM-MCC-001", 20), "Approved")
		pr = make_purchase_receipt(po.name)
		row = pr.items[0]
		row.custom_vendor_lot_no = f"VL-CHAIN-{frappe.generate_hash(length=5).upper()}"
		row.custom_manufacturing_date = add_days(nowdate(), -30)
		row.custom_expiry_date = add_days(nowdate(), 700)
		ssl = frappe.db.get_value("Supplier Status", {"party": po.supplier, "based_on_value": "RM-MCC-001", "docstatus": 1})
		row.custom_supplier_status = ssl
		pr.insert(ignore_permissions=True)
		pr.submit()
		r = frappe.db.get_value("Purchase Receipt Item", row.name, ["batch_no", "serial_and_batch_bundle"], as_dict=True)
		batch = r.batch_no or frappe.db.get_value("Serial and Batch Entry", {"parent": r.serial_and_batch_bundle}, "batch_no")
		CTX["chain_ssl"] = ssl
		return {"output": {"purchase order": po.name, "approval trail": trail, "purchase receipt": pr.name, "batch": batch,
		                   "supplier status used": ssl,
		                   "qualified via manufacturer chain": frappe.db.get_value("Supplier Status", ssl, "custom_manufacturer_chain"),
		                   "stock ledger now": ledger(batch)},
		        "docs": [("Purchase Order", po.name), ("Purchase Receipt", pr.name), ("Batch", batch)],
		        "checks": [("received into Quarantine", status_total(batch, "Quarantine") == 20)]}

	step(S, "Purchase from a source qualified through a Manufacturer Chain",
	     {"supplier": M.SECOND_SUPPLIER, "item": "RM-MCC-001", "qty": 20},
	     "PO approved, goods received into Quarantine", chain_purchase)


def s_purchase():
	S = "3. Purchasing and goods receipt"
	supplier = frappe.db.get_value("Supplier", {"supplier_name": M.SUPPLIER})
	lines = [{"item_code": c, "qty": e2e.PURCHASE_QTY[c], "rate": e2e.PURCHASE_RATE[c]} for c, *_ in M.RAW_MATERIALS]

	def create_po():
		po = frappe.get_doc({
			"doctype": "Purchase Order", "company": CTX["company"], "supplier": supplier,
			"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 7),
			"custom_department": M.get_department(CTX["company"]),
			"items": [dict(l, warehouse=wh("Stores"), schedule_date=add_days(nowdate(), 7)) for l in lines]})
		po.insert(ignore_permissions=True)
		CTX["po"] = po.name
		saved = frappe.db.get_value("Purchase Order", po.name, ["workflow_state", "docstatus", "grand_total", "currency"], as_dict=True)
		return {"output": dict(name=po.name, **saved), "docs": [("Purchase Order", po.name)],
		        "checks": [("saved as Draft", saved.workflow_state == "Draft" and saved.docstatus == 0)]}

	step(S, "Create Purchase Order", {"supplier": M.SUPPLIER, "lines": lines}, "Purchase Order saved in Draft", create_po)

	def approve_po():
		need("po")
		doc, trail = walk_workflow(frappe.get_doc("Purchase Order", CTX["po"]), "Approved")
		saved = frappe.db.get_value("Purchase Order", doc.name, ["workflow_state", "docstatus"], as_dict=True)
		return {"output": {"approval trail": trail, "final": saved}, "docs": [("Purchase Order", doc.name)],
		        "checks": [("Approved and submitted", saved.workflow_state == "Approved" and saved.docstatus == 1),
		                   ("went through the approval steps", len(trail) >= 3)]}

	step(S, "Purchase Order approval workflow", {"purchase order": "(from previous step)"},
	     "Draft -> approval steps -> Approved", approve_po)

	def receipt():
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		need("po")
		pr = make_purchase_receipt(CTX["po"])
		for i, row in enumerate(pr.items, start=1):
			row.custom_vendor_lot_no = f"VL-{row.item_code}-{frappe.generate_hash(length=4).upper()}"
			row.custom_manufacturing_date = add_days(nowdate(), -60)
			row.custom_expiry_date = add_days(nowdate(), 700)
			row.custom_supplier_status = frappe.db.get_value(
				"Supplier Status", {"party": supplier, "based_on_value": row.item_code, "docstatus": 1})
			if frappe.get_cached_value("Item", row.item_code, "item_group") == "API":
				row.custom_assay_percent = e2e.API_ASSAY
		pr.insert(ignore_permissions=True)
		pr.submit()
		pr.reload()
		batches, out, checks = {}, {}, []
		for r in pr.items:
			b = r.batch_no or frappe.db.get_value("Serial and Batch Entry", {"parent": r.serial_and_batch_bundle}, "batch_no")
			batches[r.item_code] = b
			bd = frappe.db.get_value("Batch", b, ["manufacturing_date", "expiry_date", "custom_assay_percentage"], as_dict=True)
			out[r.item_code] = {"batch": b, "vendor lot entered": r.custom_vendor_lot_no, "batch record": bd, "stock ledger": ledger(b)}
			checks.append((f"{r.item_code}: {r.qty} received into Quarantine", status_total(b, "Quarantine") == flt(r.qty)))
		checks.append(("API batch carries the assay entered at receipt",
		               flt(frappe.db.get_value("Batch", batches["RM-PARA-001"], "custom_assay_percentage")) == e2e.API_ASSAY))
		CTX.update(pr=pr.name, batches=batches)
		return {"output": {"purchase receipt": pr.name, "per item": out}, "docs": [("Purchase Receipt", pr.name)]
		        + [("Batch", b) for b in batches.values()], "checks": checks}

	step(S, "Goods receipt (Purchase Receipt) creates batches in Quarantine",
	     {"lines": "as ordered; vendor lot, manufacturing date (today-60), expiry (today+700)", "API assay %": e2e.API_ASSAY},
	     "One batch per line, all stock in Quarantine, assay stored on the API batch", receipt)

	def crate_labels():
		from gmp_compliance.controller.purchase_receipt import print_container_labels

		need("pr")
		pr = frappe.get_doc("Purchase Receipt", CTX["pr"])
		counts = {}
		for c in pr.custom_received_containers:
			row = next(r for r in pr.items if r.name == c.pr_item)
			n = int(-(-flt(row.stock_qty) // e2e.CONTAINER_KG))
			c.db_set({"number_of_containers": n, "container_quantity": flt(row.stock_qty) / n, "total_of_line": flt(row.stock_qty)})
			counts[row.item_code] = n
		res = print_container_labels(pr.name)
		names = res.get("labels") or []
		return {"output": {"containers entered": counts, "labels created": names,
		                   "labels in Label Print Ledger for this receipt": frappe.db.count("Label Print Ledger", {"name": ["in", names]}) if names else 0},
		        "evidence": [("Receipt crate labels", res.get("print_html"))],
		        "checks": [("one label per container", len(names) == sum(counts.values()))]}

	step(S, "Receipt crate labels (one per 25 Kg container)", {"container size Kg": e2e.CONTAINER_KG},
	     "One label per container, recorded in the Label Print Ledger", crate_labels)


def s_qc_release():
	S = "4. QC release (Inventory Status Change)"

	def api():
		need("batches")
		return CTX["batches"]["RM-PARA-001"]

	step(S, "Weighing operator tries to release a Quarantine batch", {"batch": "API lot", "user": OPERATOR},
	     "Refused: not authorized", lambda: e2e.release_batch(api(), remarks="operator attempt") and {},
	     user=OPERATOR, expect_error="not authorized")

	def wrong_password():
		from gmp_compliance.controller.batch import validate_password1
		validate_password1("wrong-password", "Batch", api(), "Release")

	step(S, "QC e-signature with a wrong password", {"password": "wrong-password"}, "Refused: incorrect password",
	     wrong_password, user=QC, expect_error="Incorrect password")

	step(S, "Move to Blocked without remarks", {"batch": "API lot", "blocked qty": 5, "remarks": None},
	     "Refused: remarks mandatory for Blocked",
	     lambda: isc(api(), "RM-PARA-001", {"blocked": 5}, status="Blocked") and {}, user=QC, expect_error="Remarks are mandatory")

	step(S, "Release more than the Quarantine quantity", {"batch": "API lot (60 Kg)", "released qty": 65},
	     "Refused: quantity higher than available",
	     lambda: isc(api(), "RM-PARA-001", {"released": 65}) and {}, user=QC, expect_error="higher than the available")

	step(S, "Quarantine -> Rejected for an API (no transition rule)", {"batch": "API lot", "rejected qty": 5},
	     "Refused: transition not permitted",
	     lambda: isc(api(), "RM-PARA-001", {"rejected": 5}, remarks="test", status="Rejected") and {}, user=QC,
	     expect_error="not permitted")

	for code in [r[0] for r in M.RAW_MATERIALS]:
		def release(code=code):
			from gmp_compliance.controller.batch import validate_password1

			need("batches")
			b = CTX["batches"][code]
			before = ledger(b)
			validate_password1(M.DEMO_PASSWORD, "Batch", b, "Release to Released (QC e-signature)")
			name = e2e.release_batch(b, remarks="QC release - all tests passed")
			doc = frappe.db.get_value("Inventory Status Change", name, ["docstatus", "status", "owner", "username",
			                                                             "signature_timestamp", "stock_entry"], as_dict=True)
			sig = frappe.get_all("Signature Log", filters={"dn": b, "user": QC}, fields=["name", "activity", "datetime_tthx"])
			qty = e2e.PURCHASE_QTY[code]
			return {"output": {"before": before, "after": ledger(b), "inventory status change": doc, "signature log": sig},
			        "docs": [("Inventory Status Change", name), ("Batch", b)],
			        "checks": [("all stock now Released", status_total(b, "Released") == qty and status_total(b, "Quarantine") == 0),
			                   ("e-signature logged for QC", bool(sig)), ("change submitted by QC", doc.docstatus == 1 and doc.owner == QC)]}

		step(S, f"QC e-signs and releases {code}", {"user": QC, "password": "(correct)", "target": "Released"},
		     "Quarantine -> Released in the stock ledger, signature logged", release, user=QC)


def s_batch_controls():
	S = "5. Batch controls and lifecycle"

	def edit_expiry():
		need("batches")
		b = frappe.get_doc("Batch", CTX["batches"]["RM-PARA-001"])
		b.expiry_date = add_days(nowdate(), 30)
		b.save()

	step(S, "Edit a batch expiry date directly on the Batch form", {"new expiry": "today + 30"},
	     "Refused: dates change only through an Inventory Status Change", edit_expiry, expect_error="cannot be edited here")

	def expiry():
		from gmp_compliance.controller.batch import batch_status_change, doc_active_and_deactive

		b, se = material_receipt("RM-MCC-001", 10, f"RPT-EXP-{frappe.generate_hash(length=5).upper()}")
		before = ledger(b)
		frappe.db.set_value("Batch", b, "expiry_date", add_days(nowdate(), -1), update_modified=False)
		batch_status_change()
		doc_active_and_deactive()
		rec = frappe.db.get_value("Batch", b, ["custom_remark", "disabled", "expiry_date"], as_dict=True)
		return {"output": {"received with": se, "before": before, "after": ledger(b), "batch record": rec},
		        "docs": [("Batch", b), ("Stock Entry", se)],
		        "checks": [("expired stock moved to Rejected", status_total(b, "Rejected") == 10),
		                   ("remark 'Expired' added", "Expired" in (rec.custom_remark or "")),
		                   ("fully Rejected batch disabled", rec.disabled == 1)]}

	step(S, "Daily scheduler: expired batch -> Rejected, then disabled",
	     {"lot": "new 10 Kg RM-MCC-001 lot in Quarantine", "expiry date": "set to yesterday (simulates the date passing)"},
	     "Stock moves to Rejected, remark 'Expired', batch disabled", expiry)

	def retest():
		from gmp_compliance.controller.batch import batch_status_change

		b, se = material_receipt("RM-MCC-001", 10, f"RPT-RET-{frappe.generate_hash(length=5).upper()}")
		frappe.set_user(QC)
		isc(b, "RM-MCC-001", {"released": "all"}, remarks="released for the retest scenario")
		frappe.set_user("Administrator")
		released = ledger(b)
		frappe.db.set_value("Batch", b, "custom_retesting_date", add_days(nowdate(), -1), update_modified=False)
		batch_status_change()
		CTX["quarantine_lot"] = b
		return {"output": {"after QC release": released, "after scheduler": ledger(b)}, "docs": [("Batch", b)],
		        "checks": [("retest-due stock back in Quarantine",
		                    status_total(b, "Quarantine") == 10 and status_total(b, "Released") == 0)]}

	step(S, "Daily scheduler: retest date passed -> back to Quarantine",
	     {"lot": "new 10 Kg RM-MCC-001 lot, released by QC", "retest date": "set to yesterday"},
	     "Released stock moves back to Quarantine", retest)


def s_bom():
	S = "6. Bill of Materials"
	lines = [{"item": c, "qty": q, "factorizing": f, "tolerance %": 1} for c, q, f in e2e.BOM_LINES]

	def create():
		previous = frappe.db.get_value("BOM", {"item": M.FG_ITEM[0], "is_default": 1})
		doc = frappe.get_doc({
			"doctype": "BOM", "item": M.FG_ITEM[0], "company": CTX["company"], "quantity": M.BATCH_SIZE_KG,
			"rm_cost_as_per": "Valuation Rate", "with_operations": 0,
			"items": [{"item_code": c, "qty": q, "custom_factorizing": f, "custom_dispensing_toleranc": 1,
			           "custom_sequence_no": i} for i, (c, q, f) in enumerate(e2e.BOM_LINES, start=1)]})
		doc.insert(ignore_permissions=True)
		doc, trail = walk_workflow(doc, "Released")
		saved = frappe.db.get_value("BOM", doc.name, ["workflow_state", "is_active", "is_default", "docstatus"], as_dict=True)
		defaults = frappe.get_all("BOM", filters={"item": M.FG_ITEM[0], "is_default": 1}, pluck="name")
		CTX["bom"] = doc.name
		return {"output": {"bom": doc.name, "previous default BOM": previous, "approval trail": trail, "final": saved,
		                   "default BOMs for the item now": defaults,
		                   "Item default BOM": frappe.db.get_value("Item", M.FG_ITEM[0], "default_bom")},
		        "docs": [("BOM", doc.name)],
		        "checks": [("Released, active and default", saved.workflow_state == "Released" and saved.is_active and saved.is_default),
		                   ("passed RA and QP review", {"Pending RA Review", "Pending QP Review"} <= {t["to"] for t in trail}),
		                   ("only one default BOM for the item", defaults == [doc.name])]}

	step(S, "Create a BOM (new version) and take it through RA / QP review",
	     {"item": M.FG_ITEM[0], "batch size Kg": M.BATCH_SIZE_KG, "lines": lines},
	     "Draft -> Pending RA Review -> Pending QP Review -> Released; becomes the only default BOM", create)

	def edit_released():
		need("bom")
		bom = frappe.get_doc("BOM", CTX["bom"])
		bom.items[0].qty = 51
		bom.save(ignore_permissions=True)

	step(S, "Edit a Released BOM", {"change": "first line qty 50 -> 51"}, "Refused", edit_released, expect_error="Released")

	def wo_on_draft_bom():
		need("bom")
		draft = frappe.copy_doc(frappe.get_doc("BOM", CTX["bom"]))
		draft.is_default = 0
		draft.workflow_state = "Draft"  # the copy must start its own approval, not inherit "Released"
		draft.quantity = 2 * M.BATCH_SIZE_KG  # one BOM per item and batch size, so the copy needs its own size
		for row in draft.items:
			row.qty = row.qty * 2
		draft.insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Work Order", "production_item": M.FG_ITEM[0], "bom_no": draft.name,
		                "qty": draft.quantity, "company": CTX["company"], "wip_warehouse": wh("Work In Progress"),
		                "fg_warehouse": wh("Finished Goods")}).insert(ignore_permissions=True)

	step(S, "Work Order on a BOM that is not Released", {"bom": "a new Draft copy with a 200 Kg batch size", "WO qty": 200}, "Refused: BOM must be Released",
	     wo_on_draft_bom, expect_error="Released state")


def s_work_order():
	S = "7. Work Order"

	def fixed_size():
		need("bom")
		frappe.get_doc({"doctype": "Work Order", "production_item": M.FG_ITEM[0], "bom_no": CTX["bom"], "qty": 80,
		                "company": CTX["company"], "wip_warehouse": wh("Work In Progress"),
		                "fg_warehouse": wh("Finished Goods")}).insert(ignore_permissions=True)

	step(S, "Work Order quantity different from the fixed batch size", {"qty": 80, "fixed batch size": M.BATCH_SIZE_KG},
	     "Refused: fixed batch size", fixed_size, expect_error="fixed batch size")

	def quarantine_issue():
		need("quarantine_lot", "bom")
		wo = frappe.get_doc({"doctype": "Work Order", "production_item": M.FG_ITEM[0], "bom_no": CTX["bom"],
		                     "qty": M.BATCH_SIZE_KG, "company": CTX["company"], "source_warehouse": wh("Stores"),
		                     "wip_warehouse": wh("Work In Progress"), "fg_warehouse": wh("Finished Goods")})
		wo.insert(ignore_permissions=True)
		wo.flags.ignore_validate = True
		wo.submit()
		se = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Transfer for Manufacture",
		                     "purpose": "Material Transfer for Manufacture", "work_order": wo.name, "company": CTX["company"],
		                     "items": [{"item_code": "RM-MCC-001", "qty": 1, "s_warehouse": wh("Stores"),
		                                "t_warehouse": wh("Work In Progress"), "use_serial_batch_fields": 1,
		                                "batch_no": CTX["quarantine_lot"], "inventory_status": "Quarantine"}]})
		se.insert(ignore_permissions=True)
		se.submit()

	step(S, "Issue Quarantine stock to production", {"lot": "retest lot (now Quarantine)", "qty Kg": 1,
	     "purpose": "Material Transfer for Manufacture"},
	     "Refused: only Released / Conditional Released stock may be used", quarantine_issue,
	     expect_error="cannot be used for production")

	def create_wo():
		need("bom", "batches")
		name = e2e.work_order(CTX["bom"], CTX["batches"], CTX["company"])
		wo = frappe.get_doc("Work Order", name)
		bom_qty = {r.item_code: r.qty for r in frappe.get_doc("BOM", CTX["bom"]).items}
		rows = [{"item": r.item_code, "lot": r.custom_batch, "assay %": r.custom_assay_percent, "factorizing": r.custom_factorizing,
		         "BOM qty": bom_qty[r.item_code], "required qty": r.required_qty} for r in wo.required_items]
		CTX["wo"] = name
		req = {r["item"]: r["required qty"] for r in rows}
		return {"output": {"work order": name, "workflow state": wo.workflow_state, "docstatus": wo.docstatus,
		                   "FG batch assigned": wo.custom_assigned_batch,
		                   "released at / by": [str(wo.custom_release_date), wo.custom_released_user], "required items": rows},
		        "docs": [("Work Order", name)],
		        "checks": [("Released and submitted", wo.workflow_state == "Released" and wo.docstatus == 1),
		                   ("API raised for 98.5 % assay", req["RM-PARA-001"] > bom_qty["RM-PARA-001"]),
		                   ("filler (MCC) lowered by the same amount", req["RM-MCC-001"] < bom_qty["RM-MCC-001"]),
		                   ("total quantity unchanged", flt(sum(req.values()), 6) == flt(sum(bom_qty.values()), 6)),
		                   ("FG batch number assigned on release", bool(wo.custom_assigned_batch))]}

	step(S, "Create Work Order, pick lots, release (assay adjustment)",
	     {"qty Kg": M.BATCH_SIZE_KG, "lots": "the 3 lots released in section 4", "API assay %": e2e.API_ASSAY},
	     "Draft -> Firmed -> Released; API qty raised and MCC lowered to compensate the assay", create_wo)

	def demand():
		from frappe.desk.query_report import run as run_report

		need("wo")
		status = frappe.db.get_value("Work Order", CTX["wo"], "status")
		f = {"company": CTX["company"], "hide_covered": 0}
		r = run_report("Work Order Stock Demand", filters=f, ignore_prepared_report=True)
		result = [x for x in (r.get("result") or []) if isinstance(x, dict)]
		mine, inside = [], False  # tree report: the WO row (indent 0) is followed by its component rows (indent 1)
		for x in result:
			if x.get("indent", 0) == 0:
				inside = x.get("work_order") == CTX["wo"]
			if inside:
				mine.append(x)
		return {"output": {"filters": f, "work order": CTX["wo"], "its status": status, "rows for it": mine},
		        "checks": [("Work Order is Not Started", status == "Not Started"),
		                   ("lists one row per component of the Work Order",
		                    {x.get("item") for x in mine if x.get("indent")} == {c for c, *_ in e2e.BOM_LINES})]}

	step(S, "Report: Work Order Stock Demand (before the Work Order starts)",
	     {"report": "Work Order Stock Demand", "work order": "the one released in the previous step"},
	     "Lists the Work Order's components with released / pipeline / shortfall quantities", demand)



def s_dispensing():
	S = "8. Dispensing and weighing"

	def pick_and_stage():
		from erpnext.manufacturing.doctype.work_order.work_order import create_pick_list
		from gmp_compliance.controller.pick_list import create_stock_entry

		need("wo")
		wo = frappe.get_doc("Work Order", CTX["wo"])
		pl = create_pick_list(wo.name, for_qty=wo.qty)
		pl.insert(ignore_permissions=True)
		pl.submit()
		se = frappe.get_doc(create_stock_entry(json.dumps(pl.as_dict(), default=str)))
		se.insert(ignore_permissions=True)
		se.submit()
		picked = [{"item": l.item_code, "lot": l.batch_no, "qty": l.qty} for l in frappe.get_doc("Pick List", pl.name).locations]
		staged = {p["lot"]: ledger(p["lot"]).get(wh("Weighing Staging")) for p in picked}
		CTX["pick_list"] = pl.name
		return {"output": {"pick list": pl.name, "picked": picked, "staging transfer": se.name,
		                   "lots in Weighing Staging (ledger)": staged},
		        "docs": [("Pick List", pl.name), ("Stock Entry", se.name)],
		        "checks": [("picked exactly the planned lots", all(p["lot"] == CTX["batches"][p["item"]] for p in picked)),
		                   ("stock in staging is still Released", all((v or {}).get("Released") for v in staged.values()))]}

	step(S, "Pick List and transfer to Weighing Staging", {"work order": "(from section 7)"},
	     "The planned Released lots are picked; status follows the batch into staging", pick_and_stage)

	def over_tolerance():
		from gmp_compliance.controller.dispensing import move_to_weighing
		from gmp_compliance.weighing_module.api import save_weighed_item

		need("pick_list")
		row = next(r for r in frappe.get_doc("Work Order", CTX["wo"]).required_items if r.item_code == "RM-MGST-001")
		move_to_weighing(work_order=CTX["wo"], item_code=row.item_code, batch_no=row.custom_batch)
		target = flt(row.required_qty, 3)
		res = save_weighed_item(work_order=CTX["wo"], item_code=row.item_code, batch_no=row.custom_batch,
		                        weighted_qty=flt(target * 1.10, 3), tolerance_status="failed")
		issued = frappe.db.get_value("Stock Entry Detail", {"parent": res.get("stock_entry"), "item_code": row.item_code}, "qty")
		return {"output": {"target": target, "weighed": flt(target * 1.10, 3), "server result": res,
		                   "qty issued to WIP (read back)": issued}}

	step(S, "Weigh 10 % above target (tolerance 1 %) with the screen reporting 'failed'",
	     {"item": "RM-MGST-001", "target Kg": 5.0, "weighed Kg": 5.5, "tolerance_status sent": "failed"},
	     "Refused by the server: weight outside dispensing tolerance", over_tolerance, user=OPERATOR, expect_error="toleran")

	def weigh_all():
		from gmp_compliance.controller.dispensing import move_to_weighing, return_to_staging
		from gmp_compliance.weighing_module.api import complete_weighing, print_wo_weighing_labels, save_weighed_item

		need("pick_list")
		wo = frappe.get_doc("Work Order", CTX["wo"])
		rows, checks = [], []
		for r in wo.required_items:
			target = flt(r.required_qty, 3)
			moved = move_to_weighing(work_order=wo.name, item_code=r.item_code, batch_no=r.custom_batch)
			weighed = flt(target - e2e.UNDER_WEIGH, 3)
			res = save_weighed_item(work_order=wo.name, item_code=r.item_code, batch_no=r.custom_batch, weighted_qty=weighed)
			left = flt(flt(moved.get("qty")) - weighed, 3)
			back = return_to_staging(work_order=wo.name, item_code=r.item_code, batch_no=r.custom_batch, qty=left) if left > 0 else {}
			sed = frappe.db.get_value("Stock Entry Detail", {"parent": res["stock_entry"], "item_code": r.item_code},
			                          ["qty", "s_warehouse", "t_warehouse", "inventory_status"], as_dict=True)
			rows.append({"item": r.item_code, "lot": r.custom_batch, "target": target, "moved to weighing room": moved.get("qty"),
			             "weighed": weighed, "issued to WIP (read back)": sed, "returned to staging": left,
			             "entries": [moved.get("stock_entry"), res["stock_entry"], back.get("stock_entry")]})
			checks.append((f"{r.item_code}: issued = weighed ({weighed})", flt(sed.qty, 3) == weighed))
			checks.append((f"{r.item_code}: issued from Released stock", sed.inventory_status == "Released"))
		print_wo_weighing_labels(wo.name)
		names = frappe.get_all("Label Print Ledger", filters={"label_type": "Weighing", "work_order": wo.name}, pluck="name", order_by="name")
		done = complete_weighing(work_order=wo.name)
		CTX["weighed"] = True
		return {"output": {"per material": rows, "weighing labels": names, "complete_weighing": done},
		        "docs": [("Stock Entry", e) for r in rows for e in r["entries"] if e],
		        "evidence": [("Weighing labels", label_html(names))],
		        "checks": checks + [("weighing labels printed", bool(names)),
		                            ("weighing completed", bool((done or {}).get("success")))]}

	step(S, "Weigh every material within tolerance, return leftovers, print labels",
	     {"weighed": "target - 0.01 Kg per material (inside 1 %)"},
	     "Each weighing issues exactly the weighed qty to WIP from Released stock; leftovers go back to staging",
	     weigh_all, user=OPERATOR)


def s_manufacture():
	S = "9. Manufacture and finished goods"

	def manufacture():
		from gmp_compliance.controller.dispensing import create_final_manufacture_entry
		from gmp_compliance.controller.work_order import print_wo_labels

		need("weighed")
		se = frappe.get_doc("Stock Entry", create_final_manufacture_entry(CTX["wo"], e2e.PRODUCED_KG))
		se.submit()
		rows = frappe.get_all("Stock Entry Detail", filters={"parent": se.name},
		                      fields=["item_code", "qty", "s_warehouse", "t_warehouse", "inventory_status", "to_inventory_status",
		                              "is_finished_item", "batch_no", "serial_and_batch_bundle"], order_by="idx")
		fg = next(r for r in rows if r.is_finished_item)
		fg_batch = fg.batch_no or frappe.db.get_value("Serial and Batch Entry", {"parent": fg.serial_and_batch_bundle}, "batch_no")
		wo = frappe.db.get_value("Work Order", CTX["wo"], ["status", "produced_qty", "process_loss_qty", "qty"], as_dict=True)
		labels, evidence = {}, []
		for label_type, count, stage in [("Intermediate", 4, "Granulate"), ("Sample", 2, None), ("Shipping", 4, None)]:
			out = print_wo_labels(CTX["wo"], label_type, count, production_stage=stage)
			labels[label_type] = frappe.get_all("Label Print Ledger", filters={"reference_doctype": "Work Order",
			                     "reference_name": CTX["wo"], "label_type": label_type, "status": "Active"}, pluck="name")
			evidence.append((f"{label_type} labels", out if isinstance(out, str) else (out or {}).get("print_html")))
		CTX.update(fg_batch=fg_batch, produced=flt(wo.produced_qty))
		return {"output": {"manufacture entry": se.name,
		                   "rows (read back)": [{k: v for k, v in r.items() if k != "serial_and_batch_bundle"} for r in rows],
		                   "FG batch": fg_batch, "FG batch ledger": ledger(fg_batch), "work order": wo, "labels": labels},
		        "docs": [("Stock Entry", se.name), ("Batch", fg_batch), ("Work Order", CTX["wo"])], "evidence": evidence,
		        "checks": [("consumed stock was Released", all(r.inventory_status == "Released" for r in rows if r.s_warehouse)),
		                   ("FG lands in Quarantine", status_total(fg_batch, "Quarantine") == flt(wo.produced_qty)),
		                   ("Work Order Completed", wo.status == "Completed"),
		                   ("produced + process loss = WO qty", flt(wo.produced_qty) + flt(wo.process_loss_qty) == flt(wo.qty)),
		                   ("labels printed (4 intermediate, 2 sample, 4 shipping)",
		                    [len(labels[k]) for k in ("Intermediate", "Sample", "Shipping")] == [4, 2, 4])]}

	step(S, "Final manufacture entry and Work Order labels", {"produced Kg": e2e.PRODUCED_KG, "planned Kg": M.BATCH_SIZE_KG},
	     "Weighed materials consumed; FG batch in Quarantine; 0.5 Kg process loss; WO Completed", manufacture)

	step(S, "QC tries to release the finished-goods batch (QP only)", {"user": QC}, "Refused: not authorized",
	     lambda: need("fg_batch") or e2e.release_batch(CTX["fg_batch"], remarks="QC attempt") and {},
	     user=QC, expect_error="not authorized")

	def qp_release():
		from gmp_compliance.controller.batch import validate_password1

		need("fg_batch")
		validate_password1(M.DEMO_PASSWORD, "Batch", CTX["fg_batch"], "QP batch release (e-signature)")
		name = e2e.release_batch(CTX["fg_batch"], remarks="QP batch release")
		return {"output": {"inventory status change": name, "FG batch ledger": ledger(CTX["fg_batch"]),
		                   "signature log": frappe.get_all("Signature Log", filters={"dn": CTX["fg_batch"], "user": QP},
		                                                   fields=["name", "activity", "datetime_tthx"])},
		        "docs": [("Inventory Status Change", name)],
		        "checks": [("all FG Released", status_total(CTX["fg_batch"], "Released") == CTX["produced"])]}

	step(S, "QP e-signs and releases the finished goods", {"user": QP}, "Quarantine -> Released", qp_release, user=QP)

	def conditional():
		from gmp_compliance.gmp_compliance.doctype.inventory_status_change.inventory_status_change import get_table

		need("fg_batch")
		rows = [r for r in get_table(CTX["fg_batch"]) if r["current_status"] == "Released"]
		doc = frappe.get_doc({"doctype": "Inventory Status Change", "batch_no": CTX["fg_batch"], "item": M.FG_ITEM[0],
		                      "status": "Conditional Released", "remarks": "test",
		                      "table_tixd": [dict(r, conditional_released=r["qty"]) for r in rows]})
		doc.insert(ignore_permissions=True)
		doc.submit()

	step(S, "Released -> Conditional Released on finished goods (no rule)", {"user": QP}, "Refused: not permitted",
	     conditional, user=QP, expect_error="not permitted")


def s_signatures_and_schedulers():
	S = "10. E-signatures, notifications and scheduled jobs"

	def narcotic():
		from gmp_compliance.weighing_module.api import record_narcotic_signature

		need("wo")
		before = frappe.db.count("Signature Log", {"user": "demo.narcotic@example.com"})
		out = record_narcotic_signature(item_code="RM-PARA-001", work_order=CTX["wo"], qty=1,
		                                approver_user="demo.narcotic@example.com", password=M.DEMO_PASSWORD)
		logs = frappe.get_all("Signature Log", filters={"user": "demo.narcotic@example.com"},
		                      fields=["name", "dt", "dn", "activity"], order_by="creation desc", limit=1)
		return {"output": {"result": out, "latest signature log": logs},
		        "checks": [("second-operator signature logged",
		                    frappe.db.count("Signature Log", {"user": "demo.narcotic@example.com"}) == before + 1)]}

	step(S, "Narcotic material: second-operator e-signature", {"approver": "demo.narcotic@example.com", "item": "RM-PARA-001"},
	     "Signature recorded for the approver", narcotic, user=OPERATOR)

	def wrong_narcotic():
		from gmp_compliance.weighing_module.api import record_narcotic_signature

		need("wo")
		record_narcotic_signature(item_code="RM-PARA-001", work_order=CTX["wo"], qty=1,
		                          approver_user="demo.narcotic@example.com", password="wrong")

	step(S, "Narcotic second-operator signature with a wrong password", {"password": "wrong"}, "Refused",
	     wrong_narcotic, user=OPERATOR, expect_error="password")

	def supplier_expiry():
		from gmp_compliance.controller.supplier_specific_item import status_expired

		need("chain_ssl")
		ssl = CTX["chain_ssl"]
		frappe.db.set_value("Supplier Status", ssl, "custom_valid_to", add_days(nowdate(), -1), update_modified=False)
		res = status_expired()
		rec = frappe.db.get_value("Supplier Status", ssl, ["custom_estatus_", "disabled", "docstatus", "custom_blocking_reason"], as_dict=True)
		refused = None
		frappe.db.savepoint("po_after_expiry")
		try:
			new_po(M.SECOND_SUPPLIER, "RM-MCC-001", 5)
		except Exception as e:
			refused = frappe.utils.strip_html(str(e))
		frappe.db.rollback(save_point="po_after_expiry")
		frappe.clear_messages()
		return {"output": {"supplier status": ssl, "scheduler result": res, "after": rec, "new PO for that source": refused or "ACCEPTED"},
		        "checks": [("status set to Expired and disabled", rec.custom_estatus_ == "Expired" and rec.disabled == 1),
		                   ("new purchase from that source refused", bool(refused))]}

	step(S, "Daily scheduler: Supplier Status validity passed -> Expired",
	     {"supplier status": "chain-qualified MCC source (section 2)", "valid to": "set to yesterday"},
	     "Status Expired + disabled; a new PO from that source is refused", supplier_expiry)

	def min_stock():
		from gmp_compliance.controller.item import min_qty_notification

		frappe.db.set_value("Item", "RM-MGST-001", "custom_min_wo_qty", 1000)
		before = frappe.db.count("Notification Log", {"subject": "Projected Minimum Stock Alert", "email_content": ["like", "%RM-MGST-001%"]})
		min_qty_notification()
		logs = frappe.get_all("Notification Log", filters={"subject": "Projected Minimum Stock Alert",
		                      "email_content": ["like", "%RM-MGST-001%"]}, fields=["for_user", "email_content"],
		                      order_by="creation desc", limit=2)
		after = frappe.db.count("Notification Log", {"subject": "Projected Minimum Stock Alert", "email_content": ["like", "%RM-MGST-001%"]})
		return {"output": {"alerts for RM-MGST-001 before": before, "after": after, "latest": logs},
		        "checks": [("new alert created", after > before)]}

	step(S, "Daily scheduler: projected minimum-stock alert", {"item": "RM-MGST-001", "minimum Kg": 1000},
	     "Notification created for Logistics", min_stock)

	def manufacturer_docs():
		from gmp_compliance.controller.manufacturer import send_manufacturer_document_notifications

		before = frappe.db.count("Email Queue")
		send_manufacturer_document_notifications()
		return {"output": {"email queue before": before, "after": frappe.db.count("Email Queue"),
		                   "supplier documents on manufacturers": frappe.db.count("Supplier Document")},
		        "checks": [("runs without error", True)]}

	step(S, "Daily scheduler: manufacturer document expiry notifications", {}, "Runs; mails documents expiring in 6 months",
	     manufacturer_docs)


def s_reports_and_prints():
	S = "11. Reports and print formats"
	from frappe.desk.query_report import run as run_report

	cases = {
		"Inventory Status Balance": lambda: {"company": CTX["company"]},
		"Inventory Status Change Report": lambda: {"from_date": add_days(nowdate(), -30), "to_date": nowdate()},
		"Reduced Testing": lambda: {},
		"Weighing Report": lambda: {"work_order": CTX.get("wo"), "batch_no": CTX.get("fg_batch")},
	}
	for name, filters in cases.items():
		def go(name=name, filters=filters):
			f = filters()
			r = run_report(name, filters=f, ignore_prepared_report=True)
			result = r.get("result") or []
			cols = [c.get("label") if isinstance(c, dict) else str(c).split(":")[0] for c in (r.get("columns") or [])]
			return {"output": {"filters": f, "rows": len(result), "columns": cols, "first rows": result[:3]},
			        "checks": [("report runs", True)] + ([("has rows", len(result) > 0)] if name != "Reduced Testing" else [])}
		step(S, f"Report: {name}", {"report": name}, "Runs and returns this run's data", go)

	targets = {"Purchase Receipt": "pr", "Work Order": "wo", "BOM": "bom"}
	for pf in frappe.get_all("Print Format", filters={"module": "GMP Compliance"}, fields=["name", "doc_type"], order_by="name"):
		def render(pf=pf):
			if pf.doc_type == "Label Print Ledger":
				names = frappe.get_all("Label Print Ledger", filters={"print_format": pf.name}, pluck="name",
				                       order_by="creation desc", limit=4)
				if not names:
					raise Skip("no label of this type printed")
				out, target = label_html(names), f"{len(names)} labels"
			else:
				name = CTX.get(targets.get(pf.doc_type, "")) or frappe.db.get_value(pf.doc_type, {"docstatus": ["<", 2]}, "name")
				if not name:
					raise Skip(f"no {pf.doc_type} to print")
				out, target = frappe.get_print(pf.doc_type, name, pf.name), f"{pf.doc_type} {name}"
			bad = [s for s in ("Traceback", "is undefined", "Error in print format") if s in (out or "")]
			return {"output": {"rendered for": target, "size (chars)": len(out or ""), "template errors": bad or "none"},
			        "evidence": [(pf.name, out)], "checks": [("renders without template errors", bool(out) and not bad)]}
		step(S, f"Print format: {pf.name}", {"doctype": pf.doc_type}, "Renders with this run's data", render)


# ---------------------------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------------------------
def _git(*args):
	try:
		return subprocess.check_output(["git", *args], cwd=frappe.get_app_path("gmp_compliance", ".."),
		                               text=True, stderr=subprocess.DEVNULL).strip()
	except Exception:
		return "?"


def _pre(value):
	if value in (None, "", {}, []):
		return "<span class=muted>none</span>"
	text = value if isinstance(value, str) else json.dumps(value, indent=2, default=str, ensure_ascii=False)
	return f"<pre>{html.escape(text)}</pre>"


def write_html(path, meta):
	counts = {k: sum(1 for s in STEPS if s["result"] == k) for k in ("PASS", "FAIL", "SKIP")}
	sections = list(dict.fromkeys(s["section"] for s in STEPS))
	base = meta.pop("url").rstrip("/")
	css = """
	:root{--bg:#fff;--fg:#1d2433;--muted:#667085;--line:#e4e7ec;--card:#f8f9fb;--pass:#067647;--passbg:#ecfdf3;
	--fail:#b42318;--failbg:#fef3f2;--skip:#93370d;--skipbg:#fffaeb}
	@media (prefers-color-scheme:dark){:root{--bg:#111418;--fg:#e6e8eb;--muted:#98a2b3;--line:#2a2f37;--card:#181c22;
	--pass:#47cd89;--passbg:#0b2a1b;--fail:#f97066;--failbg:#2d1311;--skip:#fdb022;--skipbg:#2b2109}}
	body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
	main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}h1{font-size:24px;margin:0 0 4px}h2{font-size:18px;margin:32px 0 8px}
	.muted{color:var(--muted)}.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px;margin:16px 0}
	.meta div{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 10px}
	.meta b{display:block;font-size:12px;color:var(--muted);font-weight:500}
	.totals{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}.pill{padding:2px 10px;border-radius:999px;font-weight:600;font-size:13px;white-space:nowrap}
	.PASS{color:var(--pass);background:var(--passbg)}.FAIL{color:var(--fail);background:var(--failbg)}.SKIP{color:var(--skip);background:var(--skipbg)}
	table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
	th{font-size:12px;color:var(--muted);font-weight:500}.step{border:1px solid var(--line);border-radius:10px;margin:10px 0;background:var(--card)}
	.step>summary{cursor:pointer;padding:10px 12px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
	.step .body{padding:0 12px 12px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:720px){.grid{grid-template-columns:1fr}}
	pre{white-space:pre-wrap;word-break:break-word;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px;
	margin:4px 0;font-size:12px;max-height:420px;overflow:auto}
	h4{margin:10px 0 2px;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
	iframe{width:100%;height:440px;border:1px solid var(--line);border-radius:6px;background:#fff}a{color:inherit}
	.err{color:var(--fail)}ul.checks{margin:4px 0;padding-left:18px;list-style:none}ul.checks li{background:none}
	"""
	out = ["<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
	       f"<title>GMP Compliance Test Report</title><style>{css}</style></head><body><main>",
	       "<h1>GMP Compliance: functional test report</h1>",
	       "<p class=muted>Every step below made real entries in the system, as the user shown. Outputs are read back from the "
	       "database after each action. Negative steps try something the system must refuse; their entries are rolled back. "
	       "Generated by <code>gmp_compliance.demo.test_report</code>; nothing in this report was written by hand.</p>",
	       "<div class=meta>" + "".join(f"<div><b>{html.escape(k)}</b>{html.escape(str(v))}</div>" for k, v in meta.items()) + "</div>",
	       "<div class=totals>" + "".join(f"<span class='pill {k}'>{counts[k]} {k}</span>" for k in counts)
	       + f"<span class=pill>{len(STEPS)} steps</span></div>"]

	fails = [s for s in STEPS if s["result"] == "FAIL"]
	out.append("<h2>Findings</h2>")
	if fails:
		out.append("<table><tr><th>Step</th><th>What happened</th></tr>" + "".join(
			f"<tr><td>{html.escape(s['section'])}<br><b>{html.escape(s['title'])}</b></td><td class=err>"
			f"{html.escape(s['error'] or 'Check failed: ' + '; '.join(d for d, ok in s['checks'] if not ok))}</td></tr>"
			for s in fails) + "</table>")
	else:
		out.append("<p>No failures.</p>")
	skips = [s for s in STEPS if s["result"] == "SKIP"]
	if skips:
		out.append("<p class=muted>Skipped: " + "; ".join(html.escape(f"{s['title']} ({s['error']})") for s in skips) + "</p>")

	out.append("<h2>Summary</h2><table><tr><th>Section</th><th>Pass</th><th>Fail</th><th>Skip</th></tr>")
	for i, sec in enumerate(sections):
		ss = [s for s in STEPS if s["section"] == sec]
		out.append(f"<tr><td><a href='#s{i}'>{html.escape(sec)}</a></td>"
		           + "".join(f"<td>{sum(1 for s in ss if s['result'] == k)}</td>" for k in ("PASS", "FAIL", "SKIP")) + "</tr>")
	out.append("</table>")

	for i, sec in enumerate(sections):
		out.append(f"<h2 id='s{i}'>{html.escape(sec)}</h2>")
		for s in [s for s in STEPS if s["section"] == sec]:
			docs = ", ".join(f"<a href='{base}/desk/{dt.lower().replace(' ', '-')}/{html.escape(str(dn))}'>"
			                 f"{html.escape(dt)} {html.escape(str(dn))}</a>" for dt, dn in s["docs"] if dn)
			checks = "".join(f"<li class={'PASS' if ok else 'FAIL'}>{'✓' if ok else '✗'} {html.escape(d)}</li>" for d, ok in s["checks"])
			evidence = "".join(f"<details><summary>{html.escape(t)}</summary><iframe sandbox srcdoc=\"{html.escape(h)}\"></iframe></details>"
			                   for t, h in s["evidence"] if h)
			out.append(
				f"<details class=step{' open' if s['result'] == 'FAIL' else ''}><summary><span class='pill {s['result']}'>{s['result']}</span>"
				f"<b>{html.escape(s['title'])}</b><span class=muted>as {html.escape(s['user'])} · {s['started'][:19]} · {s['seconds']}s</span>"
				f"</summary><div class=body><div class=grid><div><h4>Input</h4>{_pre(s['inputs'])}<h4>Expected</h4>"
				f"<p>{html.escape(s['expected'])}</p></div><div><h4>Output (read back)</h4>{_pre(s['output'])}"
				+ (f"<h4>Checks</h4><ul class=checks>{checks}</ul>" if checks else "")
				+ (f"<h4>Error</h4><p class=err>{html.escape(s['error'])}</p>" if s["error"] else "")
				+ (f"<details><summary>Traceback</summary>{_pre(s.get('trace'))}</details>" if s.get("trace") else "")
				+ (f"<h4>Documents</h4><p>{docs}</p>" if docs else "")
				+ f"</div></div>{evidence}</div></details>")
	out.append("<h2>Re-run</h2><pre>bench --site &lt;test-site&gt; execute gmp_compliance.demo.test_report.run "
	           "--kwargs \"{'company': '&lt;Company&gt;'}\"</pre></main></body></html>")
	with open(path, "w") as f:
		f.write("".join(out))


# ---------------------------------------------------------------------------------------------
def run(company=None, path=None):
	"""Run every section and write the HTML report. Returns the report path and the totals."""
	STEPS.clear()
	CTX.clear()
	frappe.set_user("Administrator")
	company = company or frappe.defaults.get_global_default("company")
	CTX["company"] = company
	started = now_datetime()
	for section in (lambda: s_setup(company), s_qualification, s_purchase, s_qc_release, s_batch_controls, s_bom,
	                s_work_order, s_dispensing, s_manufacture, s_signatures_and_schedulers, s_reports_and_prints):
		section()
	versions = {a: frappe.get_attr(f"{a}.__version__") for a in ("frappe", "erpnext", "gmp_compliance")}
	meta = {
		"Site": frappe.local.site, "Company": company, "Started": str(started)[:19], "Finished": str(now_datetime())[:19],
		"Frappe / ERPNext": f"{versions['frappe']} / {versions['erpnext']}",
		"gmp_compliance commit": f"{_git('rev-parse', '--short', 'HEAD')} ({_git('rev-parse', '--abbrev-ref', 'HEAD')})",
		"Uncommitted changes in the app": "yes" if _git("status", "--porcelain") else "no",
		"url": frappe.local.conf.get("host_name") or f"http://localhost:{frappe.local.conf.get('webserver_port', 8000)}",
	}
	path = path or frappe.get_site_path("public", "files", f"gmp_test_report_{nowdate()}.html")
	write_html(path, meta)
	counts = {k: sum(1 for s in STEPS if s["result"] == k) for k in ("PASS", "FAIL", "SKIP")}
	print(f"\nReport: {os.path.abspath(path)}\n{counts}")
	return {"report": os.path.abspath(path), **counts}
