"""
Inventory Status Transition Rules: who may move which item group's stock between statuses, quantity
and remarks validation, reference quantities, signature date write-back and expiry -> Rejected.

Runs the checks in tests/verify_transition_rules.py (also usable by hand with `bench execute`),
after creating the semi-finished item they need: a child of the "Semi Finished" group, whose
transition rules (QP only) apply to it through the parent group.
"""
import frappe
import pytest

from gmp_compliance.tests import verify_transition_rules


@pytest.fixture
def semi_finished_item(masters):
	if not frappe.db.exists("Item Group", "Semi Finished"):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": "Semi Finished",
		                "parent_item_group": "All Item Groups", "is_group": 1}).insert(ignore_permissions=True)
	frappe.db.set_value("Item Group", "Semi Finished", "is_group", 1)
	if not frappe.db.exists("Item Group", "Semi-finished Fixed BS"):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": "Semi-finished Fixed BS",
		                "parent_item_group": "Semi Finished"}).insert(ignore_permissions=True)
	code = f"TST-SEMI-{frappe.generate_hash(length=6).upper()}"
	return frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code,
	                       "item_group": "Semi-finished Fixed BS", "stock_uom": "Kg"}).insert(ignore_permissions=True)


def test_transition_rules_and_status_change_validation(semi_finished_item):
	verify_transition_rules.results.clear()

	verify_transition_rules.run()

	results = list(verify_transition_rules.results)
	failed = [r for r in results if r.startswith("FAIL")]
	assert len(results) >= 12, f"expected the full set of checks, got: {results}"
	assert not failed, "\n".join(failed)
