"""
Unit tests for the batch controller: the expiry / retest scheduler, the batch-date guard and
e-signatures.
"""
import frappe
import pytest
from frappe.utils import add_days, today

from gmp_compliance.controller.batch import batch_status_change, validate_password, validate_password1


def _set_dates(batch, **dates):
	"""Batch dates are guarded on the form; the scheduler tests set them the way the system does."""
	frappe.db.set_value("Batch", batch, dates, update_modified=False)


class TestBatchStatusChange:
	"""batch_status_change: the daily scheduler moving expired / retest-due stock."""

	def test_expired_stock_becomes_rejected(self, received_batch, status_qty):
		b = received_batch
		_set_dates(b.batch, expiry_date=add_days(today(), -1))

		batch_status_change()

		assert status_qty(b.batch, b.warehouse, "Rejected") == 10
		assert status_qty(b.batch, b.warehouse, "Quarantine") == 0
		assert "Expired" in (frappe.db.get_value("Batch", b.batch, "custom_remark") or "")

	def test_retest_due_released_stock_returns_to_quarantine(self, received_batch, status_qty):
		from gmp_compliance.controller.inventory_status import system_reclassify

		b = received_batch
		system_reclassify(b.batch, "Released")
		assert status_qty(b.batch, b.warehouse, "Released") == 10
		_set_dates(b.batch, custom_retesting_date=add_days(today(), -1))

		batch_status_change()

		assert status_qty(b.batch, b.warehouse, "Quarantine") == 10
		assert status_qty(b.batch, b.warehouse, "Released") == 0

	def test_batch_with_future_dates_is_untouched(self, received_batch, status_qty):
		b = received_batch
		_set_dates(b.batch, expiry_date=add_days(today(), 365), custom_retesting_date=add_days(today(), 180))

		batch_status_change()

		assert status_qty(b.batch, b.warehouse, "Quarantine") == 10
		assert status_qty(b.batch, b.warehouse, "Rejected") == 0


class TestBatchDateGuard:
	"""Batch dates are GMP data: a direct edit on the Batch form is refused."""

	def test_direct_expiry_edit_is_refused(self, received_batch):
		batch = frappe.get_doc("Batch", received_batch.batch)
		batch.expiry_date = add_days(today(), 30)
		with pytest.raises(frappe.ValidationError, match="cannot be edited here"):
			batch.save(ignore_permissions=True)

	def test_system_date_change_is_allowed(self, received_batch):
		batch = frappe.get_doc("Batch", received_batch.batch)
		batch.expiry_date = add_days(today(), 30)
		batch.flags.allow_batch_date_change = True
		batch.save(ignore_permissions=True)
		assert str(frappe.db.get_value("Batch", batch.name, "expiry_date")) == add_days(today(), 30)


class TestPasswordValidation:
	"""validate_password / validate_password1: the e-signature behind GMP actions."""

	def test_valid_password_creates_signature_log(self, signing_user, received_batch):
		frappe.set_user(signing_user.user)

		assert validate_password(signing_user.password, "Batch", received_batch.batch) == "Success"

		assert frappe.db.exists("Signature Log", {"user": signing_user.user, "dt": "Batch", "dn": received_batch.batch})

	def test_invalid_password_is_refused_and_not_logged(self, signing_user, received_batch):
		frappe.set_user(signing_user.user)

		with pytest.raises(frappe.AuthenticationError):
			validate_password("wrong password", "Batch", received_batch.batch)

		assert not frappe.db.exists("Signature Log", {"user": signing_user.user, "dn": received_batch.batch})

	def test_signature_with_action_records_the_activity(self, signing_user, received_batch):
		frappe.set_user(signing_user.user)

		validate_password1(signing_user.password, "Batch", received_batch.batch, "Release")

		assert frappe.db.get_value("Signature Log", {"user": signing_user.user, "dn": received_batch.batch}, "activity") == "Release"
