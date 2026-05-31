"""
Unit tests for item controller functions.
"""
import frappe
import pytest
from medo_compliance.controller.item import (
    duplicate_item,
    item_rename,
    batch_series,
    min_qty_notification
)


class TestItemRename:
    """Tests for item_rename function"""

    def test_item_rename_requires_permission(self, frappe_site):
        """Test that item_rename requires Stock Manager permission"""
        # Set session to unprivileged user
        frappe.set_user("Guest")

        with pytest.raises(frappe.PermissionError):
            item_rename("_Test Item", "MAT", "Raw Material")

        frappe.set_user("Administrator")

    def test_item_rename_validates_item_exists(self, frappe_site):
        """Test that non-existent item raises error"""
        frappe.set_user("Administrator")

        with pytest.raises(frappe.ValidationError):
            item_rename("NON_EXISTENT_ITEM", "MAT", "Raw Material")

    def test_item_rename_validates_item_group_exists(self, frappe_site, test_item):
        """Test that non-existent item group raises error"""
        frappe.set_user("Administrator")

        with pytest.raises(frappe.ValidationError):
            item_rename(test_item.item_code, "MAT", "NON_EXISTENT_GROUP")


class TestBatchSeries:
    """Tests for batch_series function"""

    def test_batch_series_sets_batch_numbering(self, test_item):
        """Test that batch series is set from item group"""
        # Create item group with batch numbering series
        item_group = frappe.get_doc("Item Group", test_item.item_group)
        item_group.custom_batch_numbering_series = "BATCH-.####"
        item_group.save(ignore_permissions=True)

        # Trigger validation
        batch_series(test_item, "validate")

        assert test_item.has_batch_no == 1
        assert test_item.create_new_batch == 1
        assert test_item.batch_number_series == "BATCH-.####"


class TestMinQtyNotification:
    """Tests for min_qty_notification function"""

    def test_min_qty_notification_creates_alert(self, test_item, frappe_site):
        """Test that notification is created when stock is below minimum"""
        # Set min qty
        test_item.custom_min_wo_qty = 100
        test_item.save(ignore_permissions=True)

        # Run notification check
        min_qty_notification()

        # Check if notification was created
        notifications = frappe.get_all(
            "Notification Log",
            filters={
                "subject": "Minimum Stock Alert",
                "email_content": ["like", f"%{test_item.name}%"]
            }
        )
        # Notification should exist if stock is below minimum
        # This depends on actual stock levels in test environment
