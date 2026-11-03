"""Demo state for product screenshots: one batch mid-dispensing, plus a screenshot user.

    bench --site <site> execute medo_compliance.demo.screens.prepare
"""

import json

import frappe

from medo_compliance.demo import e2e
from medo_compliance.demo.masters import DEMO_PASSWORD

SCREEN_USER = "demo.manager@example.com"


def _screen_user():
	from frappe.utils.password import update_password

	if not frappe.db.exists("User", SCREEN_USER):
		frappe.get_doc({"doctype": "User", "email": SCREEN_USER, "first_name": "Maya", "last_name": "Manager",
		                "send_welcome_email": 0, "user_type": "System User"}).insert(ignore_permissions=True)
	u = frappe.get_doc("User", SCREEN_USER)
	u.add_roles("System Manager", "Manufacturing Manager", "Manufacturing User", "Stock Manager", "Stock User",
	            "Item Manager", "Purchase Manager", "Purchase User", "QC", "QP", "QA", "Weighing Operator",
	            "Logistics")
	update_password(SCREEN_USER, DEMO_PASSWORD)


def prepare(company="ZPharma"):
	"""Buy and release a fresh set of lots, release a Work Order, stage it, and move the API into the
	weighing room -- so the Dispensing Queue and weighing station show live work."""
	from erpnext.manufacturing.doctype.work_order.work_order import create_pick_list

	from medo_compliance.controller.dispensing import move_to_weighing
	from medo_compliance.controller.pick_list import create_stock_entry

	frappe.set_user("Administrator")
	_screen_user()
	p = e2e.purchase(company)
	e2e.release_rm(p["batches"])
	bom_no = e2e.bom(company)
	wo_name = e2e.work_order(bom_no, p["batches"], company)
	wo = frappe.get_doc("Work Order", wo_name)
	pl = create_pick_list(wo.name, for_qty=wo.qty)
	pl.insert(ignore_permissions=True)
	pl.submit()
	se = frappe.get_doc(create_stock_entry(json.dumps(pl.as_dict(), default=str)))
	se.insert(ignore_permissions=True)
	se.submit()
	api = next(r for r in wo.required_items if r.item_code == "RM-PARA-001")
	move_to_weighing(work_order=wo.name, item_code=api.item_code, batch_no=api.custom_batch)
	# A second, released-but-not-staged order so the queue shows more than one state.
	wo2 = e2e.work_order(bom_no, p["batches"], company)
	frappe.db.commit()
	print({"in_progress_wo": wo.name, "released_wo": wo2, "pick_list": pl.name, "user": SCREEN_USER})
	return {"in_progress_wo": wo.name, "released_wo": wo2}
