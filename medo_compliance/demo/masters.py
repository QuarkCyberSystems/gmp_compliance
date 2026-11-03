"""Test master data for an end-to-end GMP production run.

Idempotent: every record is looked up first and only created when missing, so this can be
re-run safely. Run as Administrator:

    bench --site <site> execute medo_compliance.demo.masters.setup --kwargs "{'company': 'ZPharma'}"

Product modelled: Paracetamol 500 mg tablets, bulk granulate, 100 kg batch.
    API (factorizing)        Paracetamol                   50 kg
    Excipient (factorizing)  Microcrystalline Cellulose    45 kg  (absorbs the API assay overage)
    Excipient                Magnesium Stearate             5 kg
"""

import frappe
from frappe.utils import add_days, add_years, nowdate

ROLES = ["QA", "RA", "QA Admin group", "Production Manager", "Narcotic Approver"]

ITEM_GROUPS = {
	# name: (batch series, batch size type)
	"API": ("API-.YY.-.####", ""),
	"Excipient": ("EXC-.YY.-.####", ""),
	"Packaging Materials": ("PKG-.YY.-.####", ""),
	"Semi Finished": ("SF-.YY.-.####", "Fixed"),
	"Finished": ("FG-.YY.-.####", "Fixed"),
}

SUPPLIER = "Demo Pharma Chemicals"
MANUFACTURER_NAME = "Demo API Manufacturing Ltd"

RAW_MATERIALS = [
	# item_code, item_name, group, internal article no.
	("RM-PARA-001", "Paracetamol (API)", "API", "100001"),
	("RM-MCC-001", "Microcrystalline Cellulose PH102", "Excipient", "200001"),
	("RM-MGST-001", "Magnesium Stearate", "Excipient", "200002"),
]
FG_ITEM = ("FG-PARA-500", "Paracetamol 500 mg Tablets (bulk)", "Finished", "900001")
BATCH_SIZE_KG = 100


def _wh(name, company):
	abbr = frappe.get_cached_value("Company", company, "abbr")
	return f"{name} - {abbr}"


def _ensure(doctype, name, values):
	if frappe.db.exists(doctype, name):
		return frappe.get_doc(doctype, name)
	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.insert(ignore_permissions=True)
	return doc


def setup(company="ZPharma"):
	frappe.set_user("Administrator")
	_roles()
	warehouses = _warehouses(company)
	_item_groups()
	_lookups(company)
	_items()
	_medo_settings(company, warehouses)  # after items: its save syncs Item GMP/purchase/manufactured flags
	supplier, manufacturer = _parties()
	_supplier_statuses(supplier, manufacturer)
	_quality_masters(manufacturer)
	chain = _manufacturer_chain(manufacturer)
	_second_source(chain, manufacturer)
	_users()
	frappe.db.commit()
	print("Masters ready.")
	return {"supplier": supplier, "manufacturer": manufacturer, "warehouses": warehouses, "chain": chain}


# ---------------------------------------------------------------------------------------------
# Quality / qualification masters
# ---------------------------------------------------------------------------------------------
SPECIFICATIONS = {"RM-PARA-001": "Ph. Eur.", "RM-MCC-001": "Ph. Eur.", "RM-MGST-001": "USP-NF",
                  "FG-PARA-500": "In-house"}
STORAGE_LOCATIONS = {"RM-PARA-001": "RM Store - Rack A1", "RM-MCC-001": "RM Store - Rack B2",
                     "RM-MGST-001": "RM Store - Rack B3", "FG-PARA-500": "FG Store - Cage 1"}
CERTIFICATION_TYPES = ["GMP Certificate", "CEP", "DMF", "ISO 9001"]
BLOCK_REASONS = ["Expiration", "Quality Complaint", "Audit Not Passed"]  # "Expiration" is used by code
CHAIN_ACTIVITIES = ["Manufacturing", "Intermediate Manufacturing", "QC Testing"]
SECOND_SUPPLIER = "Demo Excipients Trading"


def _manufacturer(full_name, country):
	name = frappe.db.get_value("Manufacturer", {"full_name": full_name})
	if name:
		return name
	m = frappe.get_doc({
		"doctype": "Manufacturer", "full_name": full_name, "short_name": full_name, "country": country,
		"custom_quality_status": "Approved", "custom_last_audit_date": add_days(nowdate(), -120),
		"custom_manufacturer_approval_date": add_days(nowdate(), -100),
		"custom_start_date_of_technical_agreement": add_days(nowdate(), -365),
	})
	m.insert(ignore_permissions=True)
	return m.name


def _quality_masters(manufacturer):
	for spec in set(SPECIFICATIONS.values()):
		_ensure("Pharmacopoeia Specification", spec, {"specification": spec})
	for loc in set(STORAGE_LOCATIONS.values()):
		_ensure("Storage Locations", loc, {"description": loc})
	for ct in CERTIFICATION_TYPES:
		_ensure("Certification Type", ct, {"certification_type": ct})
	for reason in BLOCK_REASONS:
		if not frappe.db.exists("Block Reason", {"description": reason}):
			frappe.get_doc({"doctype": "Block Reason", "description": reason, "active": 1}).insert(
				ignore_permissions=True)
	for act in CHAIN_ACTIVITIES:
		_ensure("Manufacturer Chains Activity", act, {"activity": act})

	for code, spec in SPECIFICATIONS.items():
		frappe.db.set_value("Item", code, {"custom_specification": spec,
		                                   "custom_storage_location": STORAGE_LOCATIONS[code]})
	# ERPNext Item Manufacturer (approved manufacturer + part no. per raw material)
	for code, *_ in RAW_MATERIALS:
		if not frappe.db.exists("Item Manufacturer", {"item_code": code, "manufacturer": manufacturer}):
			frappe.get_doc({"doctype": "Item Manufacturer", "item_code": code, "manufacturer": manufacturer,
			                "manufacturer_part_no": f"MPN-{code}", "is_default": 1}).insert(ignore_permissions=True)


def _manufacturer_chain(final_manufacturer):
	"""MCC second source: cellulose pulp intermediate -> final MCC manufacturer -> contract QC lab."""
	existing = frappe.db.get_value("Manufacturer Chain", {"custom_material_name": "Microcrystalline Cellulose PH102"})
	if existing:
		return existing
	intermediate = _manufacturer("Demo Cellulose Intermediates GmbH", "Germany")
	lab = _manufacturer("Demo Analytical Labs BV", "Netherlands")
	rows = [
		(intermediate, "Intermediate Manufacturing", {"act_intermediate_manufacturing": 1}, "Cellulose pulp"),
		(final_manufacturer, "Manufacturing", {"act_manufacturing": 1}, "MCC PH102"),
		(lab, "QC Testing", {"act_qc_testing": 1}, "Release testing"),
	]
	chain = frappe.get_doc({
		"doctype": "Manufacturer Chain", "quality_status": "Approved", "custom_order": 1,
		"custom_material_name": "Microcrystalline Cellulose PH102", "custom_country": "Germany",
		"custom_activity": [{"activity": a} for a in CHAIN_ACTIVITIES],
		"manufacturer_chain_table": [
			{"manufacturer_number": m, "material_name": mat, "activity": [{"activity": act}], **flags}
			for m, act, flags, mat in rows
		],
	})
	chain.insert(ignore_permissions=True)
	chain.reload()
	for r in chain.manufacturer_chain_table:
		print(f"Chain {chain.name}: {r.manufacturer_number} {r.manufacturer_name} ({r.country}, "
		      f"quality {r.quality_status}, last audit {r.last_audit_date})")
	return chain.name


def _second_source(chain, manufacturer):
	"""A second supplier: MCC qualified through the Manufacturer Chain (Approved, with certificates
	and documents), and Magnesium Stearate qualified then Blocked after a failed audit."""
	from frappe.model.workflow import apply_workflow

	if not frappe.db.exists("Supplier", {"supplier_name": SECOND_SUPPLIER}):
		frappe.get_doc({"doctype": "Supplier", "supplier_name": SECOND_SUPPLIER, "supplier_group": "API",
		                "supplier_type": "Company", "country": "Germany"}).insert(ignore_permissions=True)
	supplier = frappe.db.get_value("Supplier", {"supplier_name": SECOND_SUPPLIER})

	def ssl(item, target, **links):
		name = frappe.db.get_value("Supplier Status", {"party": supplier, "based_on_value": item, "docstatus": 1})
		doc = frappe.get_doc("Supplier Status", name) if name else frappe.get_doc({
			"doctype": "Supplier Status", "party": supplier, "restrict_based_on": "Item", "based_on_value": item,
			"custom_valid_from": nowdate(), "custom_container_size": "25",
			"supplier_certification_type": [{"certification_type": c} for c in ("GMP Certificate", "ISO 9001")],
			"custom_valid_to_date_of_certification": add_years(nowdate(), 2),
			"documents": [{"valid_from": add_days(nowdate(), -30), "valid_to": add_years(nowdate(), 2),
			               "supplier_name": SECOND_SUPPLIER}],
			**links,
		}).insert(ignore_permissions=True)
		path = {"Approved": ["Submit", "Approve"], "Blocked": ["Submit", "Approve", "Block"]}[target]
		for action in path:
			if doc.custom_estatus_ == target:
				break
			if action == "Block":
				doc.custom_blocking_reason = frappe.db.get_value("Block Reason", {"description": "Audit Not Passed"})
			doc = apply_workflow(doc, action)
		print(f"Supplier Status {doc.name} {SECOND_SUPPLIER} / {item}: {doc.custom_estatus_}, disabled={doc.disabled}"
		      f"{', reason ' + str(doc.custom_blocking_reason) if doc.custom_blocking_reason else ''}")
		return doc.name

	ssl("RM-MCC-001", "Approved", custom_manufacturer_chain=chain)
	ssl("RM-MGST-001", "Blocked", custom_manufacturer=manufacturer)


# ---------------------------------------------------------------------------------------------
# Test users (one per GMP role) -- password e-signatures write Signature Log rows
# ---------------------------------------------------------------------------------------------
DEMO_PASSWORD = "Demo@GMP2026"
USERS = {
	"demo.qc@example.com": ("Quinn", "Control", ["QC", "Stock User", "Stock Manager"]),
	"demo.qp@example.com": ("Pat", "Person", ["QP", "QA", "Stock User", "Stock Manager"]),
	"demo.operator@example.com": ("Olly", "Operator", ["Weighing Operator", "Manufacturing User", "Stock User"]),
	"demo.narcotic@example.com": ("Nina", "Approver", ["Narcotic Approver", "Manufacturing User"]),
}


def _users():
	from frappe.permissions import add_permission, update_permission_property
	from frappe.utils.password import update_password

	# v16 Batch grants read only to Item Manager; QC/QP must read the batch they release
	# (Inventory Status Change reads it with permission checks). Not shipped by the app.
	for role in ("QC", "QP"):
		add_permission("Batch", role, 0)
		for prop in ("read", "report", "export"):
			update_permission_property("Batch", role, 0, prop, 1)

	for email, (first, last, roles) in USERS.items():
		if not frappe.db.exists("User", email):
			u = frappe.get_doc({"doctype": "User", "email": email, "first_name": first, "last_name": last,
			                    "send_welcome_email": 0, "user_type": "System User"})
			u.insert(ignore_permissions=True)
		u = frappe.get_doc("User", email)
		u.add_roles(*roles)
		update_password(email, DEMO_PASSWORD)


def _roles():
	for role in ROLES:
		_ensure("Role", role, {"role_name": role, "desk_access": 1})


def _warehouses(company):
	parent = _wh("All Warehouses", company)
	out = {}
	for key, label in [
		("rnd", "R&D"),
		("staging", "Weighing Staging"),
		("weighing", "Weighing Room"),
	]:
		name = _wh(label, company)
		_ensure("Warehouse", name, {"warehouse_name": label, "company": company, "parent_warehouse": parent})
		out[key] = name
	out["stores"] = _wh("Stores", company)
	out["wip"] = _wh("Work In Progress", company)
	out["fg"] = _wh("Finished Goods", company)
	return out


def _item_groups():
	for name, (series, size_type) in ITEM_GROUPS.items():
		doc = _ensure(
			"Item Group", name, {"item_group_name": name, "parent_item_group": "All Item Groups", "is_group": 0}
		)
		doc.custom_batch_numbering_series = series
		doc.custom__numbering_prefix = name[:3].upper()
		doc.custom_batch_size_type = size_type
		doc.save(ignore_permissions=True)


def _lookups(company):
	_ensure("Item Category", "Commercial", {"category": "Commercial"})
	_ensure("Storage Conditions", "Store below 25°C", {"description": "Store below 25°C"})
	_ensure("Quality Status", "Approved", {"quality_status": "Approved"})
	for uom in ("Kg", "Nos"):
		_ensure("UOM", uom, {"uom_name": uom})
	root = frappe.db.get_value("Department", {"department_name": "All Departments"})
	if not root:
		root = frappe.get_doc(
			{"doctype": "Department", "department_name": "All Departments", "is_group": 1}
		).insert(ignore_permissions=True).name
	dept = frappe.db.get_value("Department", {"department_name": "Production", "company": company})
	if not dept:
		frappe.get_doc(
			{"doctype": "Department", "department_name": "Production", "company": company,
			 "parent_department": root}
		).insert(ignore_permissions=True)


def get_department(company):
	return frappe.db.get_value("Department", {"department_name": "Production", "company": company})


def _medo_settings(company, wh):
	ms = frappe.get_single("Medo Settings")
	ms.r_and_d_warehouse = wh["rnd"]
	ms.inventory_status_enforcement = "Enforce"
	ms.weighing_via_dispensing_queue = 1

	gmp = ["API", "Excipient", "Packaging Materials", "Semi Finished", "Finished"]
	for table, groups in [
		("gmp_item_groups", gmp),
		("purchase_item_groups", ["API", "Excipient", "Packaging Materials"]),
		("produced_item_groups", ["Semi Finished", "Finished"]),
		("bom_product_item_groups", ["Semi Finished", "Finished"]),
		("bom_raw_material_item_groups", ["API", "Excipient", "Packaging Materials", "Semi Finished"]),
		("supplier_status_item_groups", ["API", "Excipient", "Packaging Materials"]),
	]:
		ms.set(table, [{"item_group": g} for g in groups])

	route_wh = {10: wh["stores"], 20: wh["staging"], 30: wh["weighing"]}
	for step in ms.dispensing_route:
		if step.step_order in route_wh:
			step.warehouse = route_wh[step.step_order]

	if not ms.production_stages:
		for stage, text in [("Granulate", "GRANULATE"), ("Final Blend", "FINAL BLEND"), ("Tablets", "TABLETS")]:
			ms.append("production_stages", {"stage_name": stage, "label_text": text,
			                                "print_container_line": 1, "print_container_qty": 1})
	ms.save(ignore_permissions=True)

	# v16: batch numbers must be switched on site-wide before any item can be batch-tracked.
	frappe.db.set_single_value("Stock Settings", "enable_serial_and_batch_no_for_item", 1)

	mfg = frappe.get_single("Manufacturing Settings")
	mfg.backflush_raw_materials_based_on = "Material Transferred for Manufacture"
	mfg.make_serial_no_batch_from_work_order = 1
	mfg.save(ignore_permissions=True)


def _item(code, name, group, article, uom, **extra):
	if frappe.db.exists("Item", code):
		return frappe.get_doc("Item", code)
	doc = frappe.get_doc({
		"doctype": "Item", "item_code": code, "item_name": name, "item_group": group,
		"stock_uom": uom, "is_stock_item": 1, "include_item_in_manufacturing": 1,
		"has_batch_no": 1, "create_new_batch": 1, "has_expiry_date": 1, "shelf_life_in_days": 730,
		"custom_category": "Commercial", "custom_internal_article_number": article,
		"custom_storage_conditions": "Store below 25°C", "valuation_rate": 10,
		**extra,
	})
	doc.insert(ignore_permissions=True)
	return doc


def _items():
	for code, name, group, article in RAW_MATERIALS:
		_item(code, name, group, article, "Kg", is_purchase_item=1, custom_holding_time=24)
	code, name, group, article = FG_ITEM
	_item(code, name, group, article, "Kg", is_purchase_item=0, is_sales_item=1,
	      custom_min_wo_qty=BATCH_SIZE_KG, custom_max_wo_qty=BATCH_SIZE_KG,
	      custom_qty_in_kg_per_bucket=25, custom_no_of_tablets_per_bucket=50000)


def _parties():
	if not frappe.db.exists("Supplier", {"supplier_name": SUPPLIER}):
		frappe.get_doc({
			"doctype": "Supplier", "supplier_name": SUPPLIER, "supplier_group": "API",
			"supplier_type": "Company", "country": "United Arab Emirates",
		}).insert(ignore_permissions=True)
	supplier = frappe.db.get_value("Supplier", {"supplier_name": SUPPLIER})

	manufacturer = frappe.db.get_value("Manufacturer", {"full_name": MANUFACTURER_NAME})
	if not manufacturer:
		m = frappe.get_doc({
			"doctype": "Manufacturer", "full_name": MANUFACTURER_NAME, "short_name": MANUFACTURER_NAME,
			"country": "India", "custom_quality_status": "Approved",
			"custom_last_audit_date": add_days(nowdate(), -90),
			"custom_next_audit_date": add_years(nowdate(), 2),
		})
		m.insert(ignore_permissions=True)
		manufacturer = m.name
	return supplier, manufacturer


def _supplier_statuses(supplier, manufacturer):
	from frappe.model.workflow import apply_workflow

	for code, _name, _group, _art in RAW_MATERIALS:
		existing = frappe.db.get_value(
			"Supplier Status",
			{"party": supplier, "based_on_value": code, "custom_manufacturer": manufacturer, "docstatus": 1},
		)
		doc = frappe.get_doc("Supplier Status", existing) if existing else None
		if not doc:
			doc = frappe.get_doc({
				"doctype": "Supplier Status", "party": supplier, "restrict_based_on": "Item",
				"based_on_value": code, "custom_manufacturer": manufacturer,
				"custom_valid_from": nowdate(), "custom_container_size": "25",
				"custom_dfault_for_purchase": 1,
			})
			doc.insert(ignore_permissions=True)
		for action in ("Submit", "Approve"):
			if doc.custom_estatus_ == "Approved":
				break
			doc = apply_workflow(doc, action)
		print(f"Supplier Status {doc.name} for {code}: {doc.custom_estatus_}, disabled={doc.disabled}")
