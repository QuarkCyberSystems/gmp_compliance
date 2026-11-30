"""End-to-end GMP production run on the test masters from `demo.masters`.

    bench --site <site> execute medo_compliance.demo.e2e.run --kwargs "{'company': 'ZPharma'}"

Each stage is a separate function so a failing step can be fixed and re-run on its own; `run`
chains them and prints every document created. Runs as Administrator (who holds every role),
following the same workflow actions and app APIs a user would trigger from the desk.

Flow:
    1. purchase        PO through the Purchase Order Approval workflow -> PR -> Receipt Crate labels
    2. release_rm      Inventory Status Change Quarantine -> Released per raw-material batch
    3. bom             BOM through Draft -> Pending RA Review -> Pending QP Review -> Released
    4. work_order      WO with batch/assay on required items, Draft -> Firmed -> Released
    5. dispense        Stores -> Weighing Staging -> Weighing Room -> weigh -> Weighing labels
    6. manufacture     final Manufacture entry; FG batch lands in Quarantine; WO labels
    7. release_fg      Inventory Status Change on the FG batch Quarantine -> Released
"""

import frappe
from frappe.model.workflow import apply_workflow, get_transitions
from frappe.utils import add_days, flt, nowdate

from medo_compliance.demo.masters import FG_ITEM, RAW_MATERIALS, SUPPLIER, get_department

PURCHASE_QTY = {"RM-PARA-001": 60, "RM-MCC-001": 60, "RM-MGST-001": 10}
PURCHASE_RATE = {"RM-PARA-001": 25, "RM-MCC-001": 4, "RM-MGST-001": 9}
API_ASSAY = 98.5  # % -> the API is under-potent, so the WO asks for more API and less MCC
CONTAINER_KG = 25

SKIP_ACTIONS = {"Reject", "Rejected", "Send Back", "Block", "Inactive", "Request Update"}


def log(msg):
	print(f"  - {msg}")


def advance(doc, target_state, max_steps=10):
	"""Apply forward workflow actions until `doc` reaches `target_state`."""
	for _ in range(max_steps):
		if doc.get("workflow_state") == target_state:
			return doc
		actions = [t.action for t in get_transitions(doc) if t.action not in SKIP_ACTIONS]
		if not actions:
			frappe.throw(f"{doc.doctype} {doc.name}: no forward action from {doc.workflow_state}")
		doc = apply_workflow(doc, actions[0])
		log(f"{doc.doctype} {doc.name}: {actions[0]} -> {doc.workflow_state}")
	frappe.throw(f"{doc.doctype} {doc.name} did not reach {target_state}")


def save_labels(name, html):
	"""Write rendered label HTML to the site's public files so it can be opened in a browser."""
	import os

	if not html:
		return
	folder = frappe.get_site_path("public", "files", "e2e_labels")
	os.makedirs(folder, exist_ok=True)
	with open(os.path.join(folder, f"{name}.html"), "w") as f:
		f.write(html.replace('onload="window.print()"', ""))
	log(f"label preview: /files/e2e_labels/{name}.html")


def _wh(name, company):
	return f"{name} - {frappe.get_cached_value('Company', company, 'abbr')}"


# ---------------------------------------------------------------------------------------------
# 1. Purchase
# ---------------------------------------------------------------------------------------------
def purchase(company="ZPharma"):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	from medo_compliance.controller.purchase_receipt import print_container_labels

	supplier = frappe.db.get_value("Supplier", {"supplier_name": SUPPLIER})
	stores = _wh("Stores", company)
	po = frappe.get_doc({
		"doctype": "Purchase Order", "company": company, "supplier": supplier,
		"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 7),
		"custom_department": get_department(company),
		"items": [
			{"item_code": code, "qty": PURCHASE_QTY[code], "rate": PURCHASE_RATE[code],
			 "warehouse": stores, "schedule_date": add_days(nowdate(), 7)}
			for code, *_ in RAW_MATERIALS
		],
	})
	po.insert(ignore_permissions=True)
	log(f"Purchase Order {po.name} (total {po.grand_total} {po.currency})")
	po = advance(po, "Approved")

	pr = make_purchase_receipt(po.name)
	pr.posting_date = nowdate()
	for i, row in enumerate(pr.items, start=1):
		row.custom_vendor_lot_no = f"VL-{row.item_code}-{i:03d}"
		row.custom_manufacturing_date = add_days(nowdate(), -60)
		row.custom_expiry_date = add_days(nowdate(), 700)
		row.custom_supplier_status = frappe.db.get_value(
			"Supplier Status", {"party": supplier, "based_on_value": row.item_code, "docstatus": 1}
		)
		if frappe.get_cached_value("Item", row.item_code, "item_group") == "API":
			row.custom_assay_percent = API_ASSAY
	pr.insert(ignore_permissions=True)
	pr.submit()
	log(f"Purchase Receipt {pr.name} submitted")

	# Received containers: one detail row per lot (populated on submit); script the counts the
	# store keeper would type in, then print one Receipt Crate label per container.
	pr.reload()
	for c in pr.custom_received_containers:
		row = next(r for r in pr.items if r.name == c.pr_item)
		n = int(-(-flt(row.stock_qty) // CONTAINER_KG))  # ceil
		c.db_set({"number_of_containers": n, "container_quantity": flt(row.stock_qty) / n,
		          "total_of_line": flt(row.stock_qty)})
	labels = print_container_labels(pr.name)
	save_labels("01_receipt_crate", labels.get("print_html"))
	log(f"Receipt Crate labels: {labels['labels']}")

	batches = {
		r.item_code: r.batch_no or frappe.db.get_value(
			"Serial and Batch Entry", {"parent": r.serial_and_batch_bundle}, "batch_no")
		for r in pr.items
	}
	for code, b in batches.items():
		status = frappe.db.get_value(
			"Stock Ledger Entry", {"voucher_no": pr.name, "item_code": code, "is_cancelled": 0}, "inventory_status")
		log(f"{code}: batch {b}, assay {frappe.db.get_value('Batch', b, 'custom_assay_percentage')}, status {status}")
	frappe.db.commit()
	return {"purchase_order": po.name, "purchase_receipt": pr.name, "batches": batches}


# ---------------------------------------------------------------------------------------------
# 2 / 7. QC release (Inventory Status Change)
# ---------------------------------------------------------------------------------------------
def release_batch(batch_no, target="Released", remarks="QC release - all tests passed (demo)"):
	"""Move every Quarantine balance of `batch_no` to `target` through an Inventory Status Change."""
	from medo_compliance.controller.label_tracker import get_label_print_html
	from medo_compliance.medo_compliance.doctype.inventory_status_change.inventory_status_change import (
		get_table,
	)

	field = target.lower().replace(" ", "_")
	rows = [r for r in get_table(batch_no) if r["current_status"] == "Quarantine"]
	if not rows:
		frappe.throw(f"Batch {batch_no} has no Quarantine stock to release")
	isc = frappe.get_doc({
		"doctype": "Inventory Status Change", "batch_no": batch_no,
		"item": frappe.db.get_value("Batch", batch_no, "item"), "status": target,
		"transaction_date": frappe.utils.now_datetime(), "remarks": remarks,
		"table_tixd": [dict(r, **{field: r["qty"]}) for r in rows],
	})
	isc.insert(ignore_permissions=True)
	isc.submit()
	labels = frappe.get_all(
		"Label Print Ledger", filters={"reference_doctype": isc.doctype, "reference_name": isc.name},
		pluck="name", order_by="name",
	)
	log(f"{isc.name}: {batch_no} {sum(r['qty'] for r in rows)} -> {target}, "
	    f"stock entry {isc.stock_entry}, Batch Release labels {labels}")
	if labels:
		save_labels(f"batch_release_{batch_no}", get_label_print_html(labels))
	return isc.name


BOM_LINES = [
	# item, qty per 100 kg, factorizing
	("RM-PARA-001", 50, 1),
	("RM-MCC-001", 45, 1),
	("RM-MGST-001", 5, 0),
]


# ---------------------------------------------------------------------------------------------
# 3. BOM
# ---------------------------------------------------------------------------------------------
def bom(company="ZPharma"):
	from medo_compliance.demo.masters import BATCH_SIZE_KG

	existing = frappe.db.get_value("BOM", {"item": FG_ITEM[0], "workflow_state": "Released", "is_active": 1})
	if existing:
		log(f"BOM {existing} already Released")
		return existing
	doc = frappe.get_doc({
		"doctype": "BOM", "item": FG_ITEM[0], "company": company, "quantity": BATCH_SIZE_KG,
		"rm_cost_as_per": "Valuation Rate", "with_operations": 0,
		"items": [
			{"item_code": code, "qty": qty, "custom_factorizing": fact, "custom_dispensing_toleranc": 1,
			 "custom_sequence_no": i}
			for i, (code, qty, fact) in enumerate(BOM_LINES, start=1)
		],
	})
	doc.insert(ignore_permissions=True)
	log(f"BOM {doc.name} created ({doc.workflow_state})")
	doc = advance(doc, "Released")
	doc.reload()
	log(f"BOM {doc.name}: is_active={doc.is_active}, is_default={doc.is_default}, docstatus={doc.docstatus}, "
	    f"Item.default_bom={frappe.db.get_value('Item', FG_ITEM[0], 'default_bom')}")
	frappe.db.commit()
	return doc.name


# ---------------------------------------------------------------------------------------------
# 4. Work Order
# ---------------------------------------------------------------------------------------------
def work_order(bom_no, batches, company="ZPharma"):
	from medo_compliance.demo.masters import BATCH_SIZE_KG

	wo = frappe.get_doc({
		"doctype": "Work Order", "production_item": FG_ITEM[0], "bom_no": bom_no, "qty": BATCH_SIZE_KG,
		"company": company, "source_warehouse": _wh("Stores", company),
		"wip_warehouse": _wh("Work In Progress", company), "fg_warehouse": _wh("Finished Goods", company),
		"planned_start_date": frappe.utils.now_datetime(), "skip_transfer": 0,
	})
	wo.insert(ignore_permissions=True)
	log(f"Work Order {wo.name} created with {len(wo.required_items)} required items ({wo.workflow_state})")

	# What public/work_order.js does in the form: remember the BOM quantity, pick the lot.
	for row in wo.required_items:
		row.custom_bom_original_qty = row.required_qty
		row.custom_batch = batches[row.item_code]
		row.custom_assay_percent = frappe.db.get_value("Batch", row.custom_batch, "custom_assay_percentage")
		row.source_warehouse = _wh("Stores", company)
	wo.save(ignore_permissions=True)
	for row in wo.required_items:
		log(f"  {row.item_code} batch {row.custom_batch}: BOM {row.custom_bom_original_qty} -> "
		    f"required {flt(row.required_qty, 3)} (factorizing={row.custom_factorizing}, assay={row.custom_assay_percent})")

	wo = advance(wo, "Released")
	wo.reload()
	log(f"Work Order {wo.name}: docstatus={wo.docstatus}, status={wo.status}, FG batch {wo.custom_assigned_batch}, "
	    f"released {wo.custom_release_date} by {wo.custom_released_user}")
	frappe.db.commit()
	return wo.name


# ---------------------------------------------------------------------------------------------
# 5. Dispensing & weighing
# ---------------------------------------------------------------------------------------------
UNDER_WEIGH = 0.01  # kg weighed below target per material (inside the 1% tolerance) -> leftover


def dispense(wo_name):
	import json

	from erpnext.manufacturing.doctype.work_order.work_order import create_pick_list

	from medo_compliance.controller.dispensing import move_to_weighing, return_to_staging
	from medo_compliance.controller.label_tracker import get_label_print_html
	from medo_compliance.controller.pick_list import create_stock_entry
	from medo_compliance.weighing_module.api import (
		complete_weighing,
		print_wo_weighing_labels,
		save_weighed_item,
	)

	wo = frappe.get_doc("Work Order", wo_name)

	# Move 1: Pick List -> Material Transfer Stores -> Weighing Staging (reserved for the WO).
	pl = create_pick_list(wo.name, for_qty=wo.qty)
	pl.insert(ignore_permissions=True)
	pl.submit()
	log(f"Pick List {pl.name}: " + ", ".join(f"{l.item_code} {l.batch_no} {flt(l.qty, 3)}" for l in pl.locations))
	se = frappe.get_doc(create_stock_entry(json.dumps(pl.as_dict(), default=str)))
	se.insert(ignore_permissions=True)
	se.submit()
	log(f"Stock Entry {se.name} ({se.purpose}) -> {se.items[0].t_warehouse}")

	weigh_entries = []
	for row in wo.required_items:
		item, batch, target = row.item_code, row.custom_batch, flt(row.required_qty, 3)
		# Move 2: staging -> weighing room
		moved = move_to_weighing(work_order=wo.name, item_code=item, batch_no=batch)
		log(f"{item}: moved {moved.get('qty')} to Weighing Room ({moved.get('stock_entry')})")
		# Move 3: weigh -> Material Transfer for Manufacture into WIP
		weighed = flt(target - UNDER_WEIGH, 3)
		res = save_weighed_item(work_order=wo.name, item_code=item, batch_no=batch, weighted_qty=weighed)
		weigh_entries.append(res["stock_entry"])
		log(f"{item}: weighed {weighed} of {target} -> {res['stock_entry']}, transferred {res['transferred_qty']}")
		# Move 4: leftover back to staging
		left = flt(flt(moved.get("qty")) - weighed, 3)
		if left > 0:
			back = return_to_staging(work_order=wo.name, item_code=item, batch_no=batch, qty=left)
			log(f"{item}: returned {left} to staging ({back.get('stock_entry')})")

	labels = print_wo_weighing_labels(wo.name)
	names = labels.get("labels") if isinstance(labels, dict) else None
	names = names or frappe.get_all("Label Print Ledger", filters={"label_type": "Weighing", "work_order": wo.name},
	                                pluck="name", order_by="name")
	log(f"Weighing labels: {names}")
	save_labels("05_weighing", get_label_print_html(names) if names else None)

	log(f"complete_weighing: {complete_weighing(work_order=wo.name)}")
	frappe.db.commit()
	return {"pick_list": pl.name, "staging_entry": se.name, "weigh_entries": weigh_entries}


# ---------------------------------------------------------------------------------------------
# 6. Manufacture + WO labels
# ---------------------------------------------------------------------------------------------
PRODUCED_KG = 99.5  # declared yield; the 0.5 kg shortfall is booked as process loss


def manufacture(wo_name):
	from medo_compliance.controller.dispensing import create_final_manufacture_entry
	from medo_compliance.controller.work_order import print_wo_labels

	se = frappe.get_doc("Stock Entry", create_final_manufacture_entry(wo_name, PRODUCED_KG))
	se.submit()
	fg = next(r for r in se.items if r.is_finished_item)
	fg_batch = fg.batch_no or frappe.db.get_value(
		"Serial and Batch Entry", {"parent": fg.serial_and_batch_bundle}, "batch_no")
	log(f"Manufacture {se.name}: consumed " + ", ".join(
		f"{r.item_code} {flt(r.qty, 3)} ({r.inventory_status})" for r in se.items if r.s_warehouse))
	log(f"  produced {fg.item_code} {fg.qty} {fg.uom} batch {fg_batch} -> {fg.t_warehouse} "
	    f"as {fg.to_inventory_status}; process loss {se.process_loss_qty}")
	wo = frappe.get_doc("Work Order", wo_name)
	log(f"Work Order {wo.name}: status={wo.status}, workflow_state={wo.workflow_state}, "
	    f"produced={wo.produced_qty}, process_loss={wo.process_loss_qty}")

	for label_type, count, stage in [("Intermediate", 4, "Granulate"), ("Sample", 2, None), ("Shipping", 4, None)]:
		html = print_wo_labels(wo_name, label_type, count, production_stage=stage)
		names = frappe.get_all("Label Print Ledger", filters={
			"reference_doctype": "Work Order", "reference_name": wo_name, "label_type": label_type,
			"status": "Active"}, pluck="name", order_by="name")
		log(f"{label_type} labels: {names}")
		save_labels(f"06_{label_type.lower()}", html if isinstance(html, str) else (html or {}).get("print_html"))
	frappe.db.commit()
	return {"manufacture_entry": se.name, "fg_batch": fg_batch}


# ---------------------------------------------------------------------------------------------
# Whole flow
# ---------------------------------------------------------------------------------------------
def run(company="ZPharma"):
	from medo_compliance.demo.masters import setup

	print("== 0. masters"); setup(company)
	print("== 1. purchase"); p = purchase(company)
	print("== 2. raw material QC release"); release_rm(p["batches"], company)
	print("== 3. BOM"); bom_no = bom(company)
	print("== 4. work order"); wo = work_order(bom_no, p["batches"], company)
	print("== 5. dispensing & weighing"); d = dispense(wo)
	print("== 6. manufacture"); m = manufacture(wo)
	print("== 7. finished goods release"); isc = release_batch(m["fg_batch"], remarks="QP batch release (demo)")
	frappe.db.commit()
	summary = {**p, "bom": bom_no, "work_order": wo, **d, **m, "fg_release": isc}
	print("== done", summary)
	return summary


def release_rm(batches, company="ZPharma"):
	from medo_compliance.controller.inventory_status import releasable_qty

	out = {}
	for code, batch in batches.items():
		out[code] = release_batch(batch)
		log(f"{code} {batch}: releasable in Stores = {releasable_qty(batch, _wh('Stores', company))}")
	frappe.db.commit()
	return out
