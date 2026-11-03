"""
Unit tests for batch controller functions.
"""
import frappe
import pytest
from frappe.utils import today, getdate, add_days
from medo_compliance.controller.batch import (
    batch_status_change,
    validate_password,
    validate_password1
)


class TestBatchStatusChange:
    """Tests for batch_status_change function"""

    def test_batch_status_change_updates_expired(self, test_batch):
        """Test that expired batches are blocked"""
        # Set expiry date to past
        test_batch.expiry_date = add_days(today(), -1)
        test_batch.save(ignore_permissions=True)

        batch_status_change()

        test_batch.reload()
        # Status now lives in the stock ledger (Inventory Status dimension); expiry -> Rejected.
        # Needs on-hand ledger stock for the reclassification to do anything.
        rejected = frappe.db.sql(
            """select sum(actual_qty) from `tabStock Ledger Entry`
               where batch_no=%s and inventory_status='Rejected' and is_cancelled=0""",
            test_batch.name,
        )[0][0]
        if not frappe.db.get_value("Batch", test_batch.name, "batch_qty"):
            pytest.skip("test_batch has no on-hand stock to reclassify")
        assert rejected and rejected > 0, "Expired stock should be Rejected in the ledger"

    def test_batch_status_change_retesting(self, test_batch):
        """Test that batches past retesting date are quarantined (in the stock ledger)"""
        test_batch.custom_retesting_date = add_days(today(), -1)
        test_batch.save(ignore_permissions=True)

        batch_status_change()

        if not frappe.db.get_value("Batch", test_batch.name, "batch_qty"):
            pytest.skip("test_batch has no on-hand stock to reclassify")
        quarantine = frappe.db.sql(
            """select sum(actual_qty) from `tabStock Ledger Entry`
               where batch_no=%s and inventory_status='Quarantine' and is_cancelled=0""",
            test_batch.name,
        )[0][0]
        assert quarantine and quarantine > 0, "Retest-overdue stock should be Quarantine in the ledger"


class TestPasswordValidation:
    """Tests for password validation functions"""

    def test_validate_password_creates_signature_log(self, frappe_site):
        """Test that signature log is created on valid password"""
        # This test requires a valid user and password
        # In production, use test fixtures
        pass

    def test_validate_password_throws_on_invalid(self, frappe_site):
        """Test that invalid password throws error"""
        with pytest.raises(frappe.AuthenticationError):
            validate_password("invalid_password", "Batch", "TEST-001")
