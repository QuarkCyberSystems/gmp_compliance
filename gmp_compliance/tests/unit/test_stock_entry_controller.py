"""
Unit tests for the stock entry controller: repacking into containers and prefilling planned
Work Order lots.

Batch-status quantities are no longer kept in a Batch Status Balance (the old
reduce_batch_status_balance_qty / increase_stock_during_cancel helpers are gone): they live in the
stock ledger's Inventory Status dimension and are covered by test_batch_controller.py and the
integration test.
"""
import frappe
import pytest

from gmp_compliance.controller.stock_entry import create_repack_container, set_batch_from_wo


class TestCreateRepackContainer:
	"""create_repack_container: a draft Repack entry splitting received stock into containers."""

	def test_requires_stock_role(self, frappe_site):
		frappe.set_user("Guest")
		with pytest.raises(frappe.PermissionError):
			create_repack_container("SE-00001")

	def test_unknown_stock_entry_is_refused(self, frappe_site):
		with pytest.raises(frappe.ValidationError, match="does not exist"):
			create_repack_container("NON-EXISTENT-SE")

	def test_repack_pairs_each_batch_row(self, received_batch):
		if not frappe.db.exists("UOM", "Container 25 KG"):
			frappe.get_doc({"doctype": "UOM", "uom_name": "Container 25 KG"}).insert(ignore_permissions=True)
		item = frappe.get_doc("Item", "RM-MCC-001")
		if not any(r.uom == "Container 25 KG" for r in item.uoms):
			item.append("uoms", {"uom": "Container 25 KG", "conversion_factor": 25})
			item.save(ignore_permissions=True)

		name = create_repack_container(received_batch.stock_entry)

		repack = frappe.get_doc("Stock Entry", name)
		assert repack.docstatus == 0
		assert repack.stock_entry_type == "Repack"
		source, target = repack.items
		assert source.s_warehouse == received_batch.warehouse and source.batch_no == received_batch.batch
		assert target.t_warehouse == received_batch.warehouse and target.uom == "Container 25 KG"
		assert target.is_finished_item == 1


class TestSetBatchFromWo:
	"""set_batch_from_wo: fill-only prefill of the WO's planned lots on a manual transfer."""

	def _entry(self, **values):
		se = frappe.new_doc("Stock Entry")
		se.update(values)
		return se

	def test_entry_without_work_order_is_untouched(self, frappe_site):
		se = self._entry(stock_entry_type="Material Transfer for Manufacture", items=[{"item_code": "RM-MCC-001", "qty": 1}])
		set_batch_from_wo(se, "validate")
		assert not se.items[0].batch_no

	def test_other_purposes_are_untouched(self, frappe_site):
		wo = frappe.db.get_value("Work Order", {}, "name") or "WO-NONE"
		se = self._entry(stock_entry_type="Material Transfer", purpose="Material Transfer", work_order=wo,
		                 items=[{"item_code": "RM-MCC-001", "qty": 1}])
		set_batch_from_wo(se, "validate")
		assert not se.items[0].batch_no

	def test_rows_with_a_batch_keep_it(self, frappe_site):
		wo = frappe.db.get_value("Work Order Item", {"custom_batch": ("is", "set")}, "parent")
		if not wo:
			pytest.skip("needs a Work Order with planned lots (run the integration test first)")
		se = self._entry(stock_entry_type="Material Transfer for Manufacture", purpose="Material Transfer for Manufacture",
		                 work_order=wo, items=[{"item_code": "RM-MCC-001", "qty": 1, "batch_no": "ACTUAL-LOT"}])
		set_batch_from_wo(se, "validate")
		assert se.items[0].batch_no == "ACTUAL-LOT"
