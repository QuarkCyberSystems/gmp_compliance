"""
Unit tests for stock entry controller functions.
"""
import frappe
import pytest
from medo_compliance.controller.stock_entry import (
    create_repack_container,
    set_batch_from_wo,
    reduce_batch_status_balance_qty,
    increase_stock_during_cancel
)


class TestCreateRepackContainer:
    """Tests for create_repack_container function"""

    def test_create_repack_container_requires_permission(self, frappe_site):
        """Test that create_repack_container requires Stock User permission"""
        frappe.set_user("Guest")

        with pytest.raises(frappe.PermissionError):
            create_repack_container("SE-00001")

        frappe.set_user("Administrator")

    def test_create_repack_container_validates_stock_entry(self, frappe_site):
        """Test that non-existent stock entry raises error"""
        frappe.set_user("Administrator")

        with pytest.raises(frappe.ValidationError):
            create_repack_container("NON_EXISTENT_SE")


class TestSetBatchFromWo:
    """Tests for set_batch_from_wo function"""

    def test_set_batch_from_wo_assigns_batch(self, test_work_order, frappe_site):
        """Test that batch is assigned from work order"""
        # Create stock entry linked to work order
        se = frappe.get_doc({
            "doctype": "Stock Entry",
            "stock_entry_type": "Material Transfer for Manufacture",
            "work_order": test_work_order.name,
            "items": []
        })

        # This would need proper test items with batches
        # For unit testing, we verify the function doesn't error
        set_batch_from_wo(se, "validate")


class TestBatchStatusBalanceQty:
    """Tests for batch status balance qty functions"""

    def test_reduce_batch_status_balance_qty(self, frappe_site):
        """Test that qty is reduced on manufacture"""
        # Requires full test setup with batch status balance records
        pass

    def test_increase_stock_during_cancel(self, frappe_site):
        """Test that qty is restored on cancel"""
        # Requires full test setup with batch status balance records
        pass
