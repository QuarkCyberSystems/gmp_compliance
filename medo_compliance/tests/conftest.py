"""
Pytest configuration and fixtures for Medo Compliance tests.
"""
import frappe
import pytest


@pytest.fixture(scope="session")
def frappe_site():
    """Initialize Frappe for testing"""
    frappe.init(site="test_site")
    frappe.connect()
    yield
    frappe.destroy()


@pytest.fixture
def test_batch(frappe_site):
    """Create a test batch for testing"""
    batch = frappe.get_doc({
        "doctype": "Batch",
        "item": "_Test Item",
        "batch_id": "TEST-BATCH-001"
    })
    batch.insert(ignore_permissions=True)
    yield batch
    frappe.delete_doc("Batch", batch.name, force=True)


@pytest.fixture
def test_item(frappe_site):
    """Create a test item for testing"""
    item = frappe.get_doc({
        "doctype": "Item",
        "item_code": "_Test Item For Medo",
        "item_name": "_Test Item For Medo",
        "item_group": "All Item Groups",
        "stock_uom": "Nos"
    })
    if not frappe.db.exists("Item", item.item_code):
        item.insert(ignore_permissions=True)
    yield item


@pytest.fixture
def test_work_order(frappe_site, test_item):
    """Create a test work order for testing"""
    wo = frappe.get_doc({
        "doctype": "Work Order",
        "production_item": test_item.item_code,
        "qty": 10,
        "company": "_Test Company"
    })
    wo.insert(ignore_permissions=True)
    yield wo
    frappe.delete_doc("Work Order", wo.name, force=True)
