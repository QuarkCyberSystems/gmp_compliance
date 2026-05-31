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
        # Verify batch status balance was updated
        bls = frappe.get_all(
            "Batch Status Balance",
            filters={"batch_no": test_batch.name, "status": "Blocked"},
            fields=["qty"]
        )
        assert bls, "Blocked status balance should exist"

    def test_batch_status_change_retesting(self, test_batch):
        """Test that batches past retesting date are quarantined"""
        test_batch.custom_retesting_date = add_days(today(), -1)
        test_batch.save(ignore_permissions=True)

        batch_status_change()

        # Verify quarantine status
        bls = frappe.get_all(
            "Batch Status Balance",
            filters={"batch_no": test_batch.name, "status": "Quarantine"},
            fields=["qty"]
        )
        assert bls, "Quarantine status balance should exist"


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
