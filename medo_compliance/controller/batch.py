import frappe
from frappe import _
from frappe.utils import today, getdate, now_datetime, flt, cint
from frappe.utils.password import check_password
from frappe.exceptions import AuthenticationError
from datetime import timedelta



# @frappe.whitelist()
# def update_batch_workflow_state(item, category):
#     batch = frappe.get_all("Batch", filters={"item": item}, fields=["name"])
#     if batch:
#         for i in batch:
#             batch_doc = frappe.get_doc("Batch", i.name)
#             if category == "Commercial":
#                 batch_doc.custom_status = "Quarantine"
#                 batch_doc.save()
#                 frappe.db.commit()
#         frappe.msgprint("All the Existing Stock Quarantined")
		
		
def batch_status_change():
	batches = frappe.get_all(
		"Batch",
		filters={"disabled": 0, "batch_qty": [">", 0]},
		fields=["name", "custom_retesting_date", "expiry_date", "custom_remark"],
	)
	for batch in batches:
		expired = batch.expiry_date and getdate(batch.expiry_date) < getdate(today())
		retest_due = batch.custom_retesting_date and getdate(batch.custom_retesting_date) < getdate(today())

		if expired:
			# FAL decision (workshop minutes 02.10.2024): expired stock becomes
			# Rejected with remark "Expired" (no separate Expired status)
			move_all_balances_to_status(batch.name, "Rejected")
			if "Expired" not in (batch.custom_remark or ""):
				remark = (batch.custom_remark + "\n" if batch.custom_remark else "") + "Expired"
				frappe.db.set_value("Batch", batch.name, "custom_remark", remark)
		elif retest_due:
			move_all_balances_to_status(batch.name, "Quarantine")


def move_all_balances_to_status(batch_no, to_status):
	"""Move all current ledger stock of the batch to `to_status` (lifecycle event).
	Realised as a system reclassification Stock Entry in the native stock ledger."""
	from medo_compliance.controller.inventory_status import system_reclassify

	system_reclassify(batch_no, to_status)
	
				
				
@frappe.whitelist()
def doc_active_and_deactive():
	"""Disable a batch when all of its on-hand stock is Rejected, derived from the stock
	ledger (Inventory Status dimension) — not the legacy scalar custom_status."""
	for i in frappe.get_all("Batch", filters={"batch_qty": [">", 0]}, fields=["name"]):
		statuses = frappe.db.sql(
			"""
			select nullif(status,'') status, sum(q) qty from (
				select sle.inventory_status status, sle.actual_qty q from `tabStock Ledger Entry` sle
				where sle.batch_no=%(b)s and sle.is_cancelled=0
				union all
				select sle.inventory_status status, sbe.qty q from `tabStock Ledger Entry` sle
				join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
				where sbe.batch_no=%(b)s and sle.is_cancelled=0 and (sle.batch_no is null or sle.batch_no='')
			) t group by status having sum(q) > 0.0001
			""",
			{"b": i.name}, as_dict=True,
		)
		if not statuses:
			continue
		all_rejected = all(s.status == "Rejected" for s in statuses)
		disabled = 1 if all_rejected else 0
		if cint(frappe.db.get_value("Batch", i.name, "disabled")) != disabled:
			frappe.db.set_value("Batch", i.name, "disabled", disabled)
	frappe.db.commit()
				
				
def set_lot_number(self, event):
	"""Copy vendor lot / dates / assay from the receiving document onto the batch.
	(Batch Status Balance seeding retired — new stock is classified in the ledger by the
	intake defaulting hooks in controller/inventory_status.py.)"""
	if self.reference_doctype == "Purchase Receipt" and self.reference_name:
		pr = frappe.get_doc("Purchase Receipt", self.reference_name)
		for row in pr.items:
			if self.item == row.get("item_code"):
				self.custom_vendor_lot_no = row.get("custom_vendor_lot_no")
				self.manufacturing_date = row.get("custom_manufacturing_date")
				self.expiry_date = row.get("custom_expiry_date")
				self.custom_retesting_date = row.get("custom_retesting_date")
				if row.get("custom_assay_percent"):
					self.custom_assay_percentage = row.get("custom_assay_percent")
		self.flags.allow_batch_date_change = True  # system-derived dates at creation
		self.save(ignore_permissions=True)

	if self.reference_doctype == "Stock Entry" and self.reference_name:
		se = frappe.get_doc("Stock Entry", self.reference_name)
		if se.stock_entry_type == "Material Receipt":
			for row in se.items:
				if self.item == row.get("item_code") and row.get("custom_assay_percent"):
					self.custom_assay_percentage = row.get("custom_assay_percent")
			self.flags.allow_batch_date_change = True  # system-derived dates at creation
			self.save(ignore_permissions=True)
				


def set_customer_name(self, event):
	if self.reference_doctype == "Work Order":
		if self.reference_name:
			wo = frappe.get_doc("Work Order", self.reference_name)
			if wo.sales_order:
				so = frappe.get_doc("Sales Order", wo.sales_order)
				self.custom_sales_order = so.name
				self.custom_customer_name = so.customer
				self.custom_customer_number = so.customer
				
				address = frappe.db.get_value(
					"Dynamic Link",
					{
						"link_doctype": "Customer",
						"link_name": so.customer,
						"parenttype": "Address"
					},
					"parent"
				)
				
				# Link to Country: leave empty when the customer has no address / country
				# (a placeholder like "N/A" fails link validation and blocks WO release).
				self.custom_customer_country = (
					frappe.db.get_value("Address", address, "country") if address else None
				)

			# Carry the customer/vendor lot from the Work Order onto the produced batch.
			# Both WO fields are in use; they are not editable after submit, so the value
			# is final by the time the batch is created (WO submit).
			lot_no = wo.get("custom_customer_lot_no") or wo.get("custom_vendorcustomer_lot_number")
			if lot_no and not self.custom_vendor_lot_no:
				self.custom_vendor_lot_no = lot_no

			item = frappe.get_doc("Item", self.item)
			# Most items have no shelf life / retesting period configured; coerce to int
			# so timedelta() never receives None (was crashing batch creation on submit).
			shelf_life_days = cint(item.shelf_life_in_days)
			retest_days = cint(item.custom_retesting_period_in_months)
			self.custom_self_life = shelf_life_days

		 # set manuf date
			se = frappe.get_all("Stock Entry", filters={"stock_entry_type": "Material Transfer for Manufacture", "work_order": self.reference_name, "docstatus": 1}, fields=["name", "posting_date"])
			if se:
				date = []
				for i in se:
					date.append(i.get("posting_date"))
				if date:
					self.manufacturing_date = getdate(min(date))
			# set expire date (only when a shelf life / retesting period is defined)
				if (self.manufacturing_date):
					if shelf_life_days:
						self.expiry_date = self.manufacturing_date + timedelta(days=shelf_life_days)
					if retest_days:
						self.custom_retesting_date = self.manufacturing_date + timedelta(days=retest_days)
			else:
				self.manufacturing_date = getdate(today())
				if shelf_life_days:
					self.expiry_date = self.manufacturing_date + timedelta(days=shelf_life_days)
				if retest_days:
					self.custom_retesting_date = self.manufacturing_date + timedelta(days=retest_days)
				
			self.flags.allow_batch_date_change = True  # system-derived dates at creation
			self.save(ignore_permissions=True)
			frappe.db.set_value("Work Order", wo.name, {
				"custom_assigned_batch": self.name,
				"custom_manufacturing_date": self.manufacturing_date,
				"custom_expiry_date": self.expiry_date,
			})
			frappe.db.commit()


@frappe.whitelist()
def validate_password(passcode, dt, dn):
	user = frappe.session.user
	try:
		check_password(user, passcode)
	except AuthenticationError:
		frappe.throw("Incorrect password. Please try again.", AuthenticationError)
  
	frappe.get_doc({
		"doctype": "Signature Log",
		"datetime_tthx": now_datetime(),
		"user": user,
		"dt": dt,
		"dn": dn
	}).insert(ignore_permissions=True)

	frappe.msgprint("Password verified.")
	return "Success"


@frappe.whitelist()
def validate_password1(passcode, dt, dn, actions):
	user = frappe.session.user
	try:
		check_password(user, passcode)
	except AuthenticationError:
		frappe.throw("Incorrect password. Please try again.", AuthenticationError)
  
	frappe.get_doc({
		"doctype": "Signature Log",
		"datetime_tthx": now_datetime(),
		"user": user,
		"dt": dt,
		"dn": dn,
		"activity": actions
	}).insert(ignore_permissions=True)

	frappe.msgprint("Password verified.")
	return "Success"




	
			
				
				


BATCH_DATE_FIELDS = ("manufacturing_date", "expiry_date", "custom_retesting_date")


def guard_batch_dates(doc, event=None):
	"""Batch manufacturing / expiry / retesting dates are GMP data: once the batch exists they
	change only through an Inventory Status Change (QC/QP, remarks, e-signature, audit trail)
	or the system code that derives them (receipt / Work Order dispensing), which sets
	flags.allow_batch_date_change. A direct edit on the Batch form is refused."""
	if doc.is_new() or doc.flags.get("allow_batch_date_change"):
		return
	before = doc.get_doc_before_save()
	if not before:
		return
	changed = [doc.meta.get_label(f) for f in BATCH_DATE_FIELDS
	           if str(doc.get(f) or "") != str(before.get(f) or "")]
	if changed:
		frappe.throw(
			_("{0} of batch {1} cannot be edited here. Use an Inventory Status Change to change "
			  "batch dates (remarks and e-signature required).").format(", ".join(changed), frappe.bold(doc.name)),
			title=_("Batch Dates Locked"),
		)


def equivalent_uom(item_code):
	"""(uom, factor) for showing a batch qty in the item's alternate UOM, e.g. Kg -> THO.
	Same rule as the Work Order print ('equivalent to'): the first UOM row in the item's
	conversion table that is not the stock UOM. factor = alternate units per stock unit
	(UOM Conversion Detail.conversion_factor, as the WO print uses it). (None, 0) if none."""
	stock_uom = frappe.db.get_value("Item", item_code, "stock_uom")
	rows = frappe.get_all(
		"UOM Conversion Detail",
		filters={"parent": item_code, "parenttype": "Item", "uom": ["!=", stock_uom]},
		fields=["uom", "conversion_factor"], order_by="idx asc", limit=1,
	)
	return (rows[0].uom, flt(rows[0].conversion_factor)) if rows else (None, 0.0)


def set_equivalent_uom(doc, event=None):
	"""Stamp the alternate UOM + factor on the batch (FAL feedback #13: show the Kg -> THO
	equivalent on the batch). The equivalent qty itself is a virtual field (batch_qty x factor),
	so it always follows the live batch qty."""
	if doc.get("custom_equivalent_uom") or not doc.get("item"):
		return
	uom, factor = equivalent_uom(doc.item)
	if uom:
		doc.custom_equivalent_uom = uom
		doc.custom_equivalent_factor = factor
