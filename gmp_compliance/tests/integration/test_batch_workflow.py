"""
Integration test: one GMP production run, stage by stage, through the same workflow actions and
app APIs a user triggers from the desk (gmp_compliance.demo.e2e).

The stages run in file order and share state; if one fails, the later ones are skipped. They
commit, so the documents stay on the test site.
"""
import frappe
import pytest
from frappe.utils import flt

from gmp_compliance.demo import e2e

RAW = ("RM-PARA-001", "RM-MCC-001", "RM-MGST-001")
FLOW = {}


def _need(*keys):
	missing = [k for k in keys if k not in FLOW]
	if missing:
		pytest.skip(f"an earlier stage failed ({', '.join(missing)} missing)")


def _status_qty(batch, warehouse, status):
	from gmp_compliance.controller.inventory_status import batch_status_balances

	return flt(batch_status_balances(batch, warehouse).get(status))


@pytest.fixture(scope="module")
def stores(masters, company):
	FLOW["company"] = company
	return masters["warehouses"]["stores"]


class TestProductionFlow:
	def test_1_purchase_receipt_lands_in_quarantine(self, stores):
		p = e2e.purchase(FLOW["company"])

		po = frappe.get_doc("Purchase Order", p["purchase_order"])
		assert po.workflow_state == "Approved" and po.docstatus == 1
		assert frappe.db.get_value("Purchase Receipt", p["purchase_receipt"], "docstatus") == 1
		for code in RAW:
			batch = p["batches"][code]
			assert _status_qty(batch, stores, "Quarantine") == e2e.PURCHASE_QTY[code]
			assert _status_qty(batch, stores, "Released") == 0
		FLOW.update(purchase=p, batches=p["batches"])

	def test_2_qc_release_moves_stock_to_released(self, stores):
		_need("batches")
		changes = e2e.release_rm(FLOW["batches"], FLOW["company"])

		for code in RAW:
			batch = FLOW["batches"][code]
			isc = frappe.get_doc("Inventory Status Change", changes[code])
			assert isc.docstatus == 1 and isc.batch_no == batch and isc.status == "Released"
			assert _status_qty(batch, stores, "Released") == e2e.PURCHASE_QTY[code]
			assert _status_qty(batch, stores, "Quarantine") == 0

	def test_3_bom_is_released_and_default(self, stores):
		_need("batches")
		bom_no = e2e.bom(FLOW["company"])

		bom = frappe.get_doc("BOM", bom_no)
		assert bom.workflow_state == "Released"
		assert bom.is_active and bom.is_default
		assert frappe.db.get_value("Item", bom.item, "default_bom") == bom_no
		FLOW["bom"] = bom_no

	def test_4_work_order_is_released_with_assay_adjusted_qty(self, stores):
		_need("bom")
		wo_name = e2e.work_order(FLOW["bom"], FLOW["batches"], FLOW["company"])

		wo = frappe.get_doc("Work Order", wo_name)
		assert wo.docstatus == 1 and wo.workflow_state == "Released"
		rows = {r.item_code: r for r in wo.required_items}
		bom_qty = {r.item_code: r.qty for r in frappe.get_doc("BOM", FLOW["bom"]).items}
		# the API is under-potent (assay 98.5 %), so the WO asks for more API and less filler
		assert rows["RM-PARA-001"].required_qty > bom_qty["RM-PARA-001"]
		assert rows["RM-MCC-001"].required_qty < bom_qty["RM-MCC-001"]
		assert flt(sum(r.required_qty for r in wo.required_items), 6) == flt(sum(bom_qty.values()), 6)
		for code in RAW:
			assert rows[code].custom_batch == FLOW["batches"][code]
		FLOW["wo"] = wo_name

	def test_5_dispensing_picks_released_batches_and_weighs(self, stores):
		_need("wo")
		d = e2e.dispense(FLOW["wo"])

		pick_list = frappe.get_doc("Pick List", d["pick_list"])
		assert pick_list.docstatus == 1
		for row in pick_list.locations:
			assert row.batch_no == FLOW["batches"][row.item_code]
		for se in d["weigh_entries"]:
			assert frappe.db.get_value("Stock Entry", se, "docstatus") == 1
		FLOW["dispense"] = d

	def test_6_manufacture_produces_fg_in_quarantine(self, stores):
		_need("dispense")
		m = e2e.manufacture(FLOW["wo"])

		wo = frappe.get_doc("Work Order", FLOW["wo"])
		assert wo.status == "Completed"
		assert flt(wo.produced_qty) + flt(wo.process_loss_qty) == flt(wo.qty)
		fg_wh = frappe.db.get_value("Stock Entry Detail", {"parent": m["manufacture_entry"], "is_finished_item": 1}, "t_warehouse")
		assert _status_qty(m["fg_batch"], fg_wh, "Quarantine") == flt(wo.produced_qty)
		FLOW.update(fg_batch=m["fg_batch"], fg_wh=fg_wh, produced=flt(wo.produced_qty))

	def test_7_finished_goods_release(self, stores):
		_need("fg_batch")
		e2e.release_batch(FLOW["fg_batch"], remarks="QP batch release (test)")

		assert _status_qty(FLOW["fg_batch"], FLOW["fg_wh"], "Released") == FLOW["produced"]
		assert _status_qty(FLOW["fg_batch"], FLOW["fg_wh"], "Quarantine") == 0

	def test_8_manual_transfer_prefills_the_open_planned_lot(self, stores):
		_need("dispense")
		from gmp_compliance.controller.stock_entry import set_batch_from_wo

		# dispensing weighed 4.99 of the 5.0 Kg planned, so 0.01 Kg of that lot is still open
		se = frappe.new_doc("Stock Entry")
		se.update({
			"stock_entry_type": "Material Transfer for Manufacture", "purpose": "Material Transfer for Manufacture",
			"work_order": FLOW["wo"], "items": [{"item_code": "RM-MGST-001", "qty": 0.01}],
		})
		set_batch_from_wo(se, "validate")

		assert se.items[0].batch_no == FLOW["batches"]["RM-MGST-001"]
