"""
Unit tests for the item controller: item rename, batch series and the minimum-stock alert.
"""
import frappe
import pytest

from gmp_compliance.controller.item import batch_series, item_rename, min_qty_notification


@pytest.fixture
def plain_item(masters):
	"""A non-batch stock item in its own item group."""
	group = f"TST Group {frappe.generate_hash(length=6)}"
	frappe.get_doc({"doctype": "Item Group", "item_group_name": group, "parent_item_group": "All Item Groups"}).insert(
		ignore_permissions=True
	)
	code = f"TST-ITEM-{frappe.generate_hash(length=6).upper()}"
	item = frappe.get_doc({
		"doctype": "Item", "item_code": code, "item_name": code, "item_group": group,
		"stock_uom": "Nos", "is_stock_item": 1,
	}).insert(ignore_permissions=True)
	return item


class TestItemRename:
	"""item_rename: whitelisted API that re-codes an item under another item group prefix."""

	def test_requires_stock_manager(self, plain_item):
		frappe.set_user("Guest")
		with pytest.raises(frappe.PermissionError):
			item_rename(plain_item.name, "MAT", "All Item Groups")

	def test_unknown_item_is_refused(self, frappe_site):
		with pytest.raises(frappe.ValidationError, match="does not exist"):
			item_rename("NON-EXISTENT-ITEM", "MAT", "All Item Groups")

	def test_unknown_item_group_is_refused(self, plain_item):
		with pytest.raises(frappe.ValidationError, match="does not exist"):
			item_rename(plain_item.name, "MAT", "NON-EXISTENT-GROUP")

	def test_same_prefix_does_nothing(self, plain_item):
		frappe.db.set_value("Item", plain_item.name, "custom_item_group_prefix", "MAT")
		assert item_rename(plain_item.name, "MAT", plain_item.item_group) is None
		assert frappe.db.exists("Item", plain_item.name)


class TestBatchSeries:
	"""batch_series: an item group with a batch numbering series makes its items batch-tracked."""

	def test_item_group_series_enables_batches(self, plain_item):
		frappe.db.set_value("Item Group", plain_item.item_group, "custom_batch_numbering_series", "TSTB-.####")
		item = frappe.get_doc("Item", plain_item.name)

		batch_series(item, "validate")

		assert item.has_batch_no == 1
		assert item.create_new_batch == 1
		assert item.batch_number_series == "TSTB-.####"

	def test_item_group_without_series_changes_nothing(self, plain_item):
		item = frappe.get_doc("Item", plain_item.name)

		batch_series(item, "validate")

		assert not item.has_batch_no


class TestMinQtyNotification:
	"""min_qty_notification: alert when projected free stock falls to the item minimum."""

	def _alerts_for(self, item_code):
		return frappe.get_all(
			"Notification Log",
			filters={"subject": "Projected Minimum Stock Alert", "email_content": ["like", f"%{item_code}%"]},
			pluck="name",
		)

	def test_alert_when_projected_stock_below_minimum(self, received_batch):
		frappe.db.set_value("Item", "RM-MCC-001", "custom_min_wo_qty", 10**6)

		min_qty_notification()

		assert self._alerts_for("RM-MCC-001")

	def test_no_alert_for_item_without_stock_or_minimum(self, plain_item):
		min_qty_notification()

		assert not self._alerts_for(plain_item.name)
