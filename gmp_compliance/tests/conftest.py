"""
Pytest configuration and fixtures for GMP Compliance tests.

Run from the bench's `sites` directory against a TEST site (the tests create documents):

    cd ~/frappe-bench/sites
    ../env/bin/python -m pytest ../apps/gmp_compliance/gmp_compliance/tests --site <site>

or set GMP_TEST_SITE instead of passing --site. The site needs ERPNext's setup wizard completed
(a default company) and gmp_compliance installed; the fixtures create everything else through the
demo masters (`gmp_compliance.demo.masters`).

Unit tests run inside a transaction that is rolled back afterwards. The integration test drives
the real workflow APIs, which commit, so its documents stay on the site.
"""
import os

import frappe
import pytest
from frappe.utils import flt, nowdate
from frappe.utils.password import update_password

TEST_PASSWORD = "Gmp-Test-Pass-1!"
TEST_USER = "gmp.tester@example.com"


def pytest_addoption(parser):
	parser.addoption("--site", action="store", default=None, help="Frappe site to run the tests on")


@pytest.fixture(scope="session")
def frappe_site(request):
	"""Connect to the test site as Administrator for the whole run."""
	site = request.config.getoption("--site") or os.environ.get("GMP_TEST_SITE")
	if not site:
		pytest.exit("Pass --site <site> or set GMP_TEST_SITE (use a test site: the tests create data).")
	frappe.init(site=site)
	frappe.connect()
	frappe.set_user("Administrator")
	yield site
	frappe.db.rollback()
	frappe.destroy()


@pytest.fixture(scope="session")
def company(frappe_site):
	name = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	if not name:
		pytest.exit("The test site has no Company. Complete the ERPNext setup wizard first.")
	return name


@pytest.fixture(scope="session")
def masters(company):
	"""Demo masters: GMP raw materials, supplier, manufacturer chain, warehouses, users."""
	from gmp_compliance.demo.masters import setup

	out = setup(company)
	frappe.db.commit()
	return out


@pytest.fixture(autouse=True)
def isolated(request, masters, monkeypatch):
	"""Roll back whatever a unit test wrote and restore the session user.

	Some app code commits on purpose (e.g. emit_reclassification, after each stock entry), which
	would make a unit test's data permanent. Inside unit tests commits are no-ops, so the
	rollback undoes everything; the integration test keeps real commits."""
	unit = "integration" not in request.node.nodeid
	if unit:
		monkeypatch.setattr(frappe.db, "commit", lambda *args, **kwargs: None)
	yield
	if unit:
		frappe.db.rollback()
	frappe.set_user("Administrator")


@pytest.fixture
def received_batch(masters):
	"""A fresh RM-MCC-001 batch with 10 Kg received into Stores as Quarantine."""
	stores = masters["warehouses"]["stores"]
	batch = frappe.get_doc({
		"doctype": "Batch",
		"item": "RM-MCC-001",
		"batch_id": f"TST-{frappe.generate_hash(length=8).upper()}",
		"manufacturing_date": nowdate(),
	}).insert(ignore_permissions=True)
	se = frappe.get_doc({
		"doctype": "Stock Entry",
		"stock_entry_type": "Material Receipt",
		"company": frappe.db.get_value("Warehouse", stores, "company"),
		"items": [{
			"item_code": "RM-MCC-001",
			"qty": 10,
			"t_warehouse": stores,
			"basic_rate": 4,
			"use_serial_batch_fields": 1,
			"batch_no": batch.name,
			"inventory_status": "Quarantine",
		}],
	})
	se.insert(ignore_permissions=True)
	se.submit()
	return frappe._dict(batch=batch.name, warehouse=stores, stock_entry=se.name)


@pytest.fixture
def status_qty():
	"""status_qty(batch, warehouse, status) -> qty the batch holds in that inventory status."""
	from gmp_compliance.controller.inventory_status import batch_status_balances

	return lambda batch, warehouse, status: flt(batch_status_balances(batch, warehouse).get(status))


@pytest.fixture
def signing_user(frappe_site):
	"""A user with a known password, for the e-signature checks."""
	if not frappe.db.exists("User", TEST_USER):
		frappe.get_doc({
			"doctype": "User", "email": TEST_USER, "first_name": "GMP Tester",
			"send_welcome_email": 0, "roles": [{"role": "Stock User"}],
		}).insert(ignore_permissions=True)
	update_password(TEST_USER, TEST_PASSWORD)
	return frappe._dict(user=TEST_USER, password=TEST_PASSWORD)
