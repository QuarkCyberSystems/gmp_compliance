import frappe
from frappe.utils import today, getdate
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
	doc = frappe.get_all("Batch", filters={"disabled": 0, "custom_status": ["!=", "Released"]}, fields=["name", "custom_retesting_date", "expiry_date"])
	for i in doc:
		batch_doc = frappe.get_doc("Batch", i.name)
		if batch_doc.custom_retesting_date:
			if getdate(batch_doc.custom_retesting_date) < getdate(today()):
				batch_doc.custom_status = "Quarantine"
				batch_doc.save(ignore_permissions=True)
				frappe.db.commit()
		
		if batch_doc.expiry_date:
			if getdate(batch_doc.expiry_date) < getdate(today()):
				batch_doc.custom_status = "Blocked"
				batch_doc.save(ignore_permissions=True)
				frappe.db.commit()
				
				
@frappe.whitelist()
def doc_active_and_deactive():
	batch = frappe.get_all("Batch", fields=["name"])
	if batch:
		for i in batch:
			batch_doc = frappe.get_doc("Batch", i.name)
			if batch_doc.custom_status == "Rejected":
				batch_doc.disabled = 1
				batch_doc.save()
				frappe.db.commit()
			else:
				batch_doc.disabled = 0
				batch_doc.save()
				frappe.db.commit()
				
				
def set_lot_number(self, event):
	# if self.is_new():       
		if self.reference_doctype == "Purchase Receipt":
			if self.reference_name:
				pr_warehouse = [] 
				pr = frappe.get_doc("Purchase Receipt", self.reference_name)
				tab = pr.items
				for i in range(0, len(tab)):
					if self.item == tab[i].get("item_code"):
						self.custom_vendor_lot_no = tab[i].get("custom_vendor_lot_no")
						self.manufacturing_date = tab[i].get("custom_manufacturing_date")
						self.expiry_date = tab[i].get("custom_expiry_date")
						self.custom_retesting_date = tab[i].get("custom_retesting_date")
						if tab[i].get("custom_assay_percent"):
							self.custom_assay_percentage = tab[i].get("custom_assay_percent")
						pr_warehouse.append(tab[i].get("warehouse"))
						pr_warehouse.append(tab[i].get("qty"))
						
				if self.custom_item_group:
					group = frappe.get_doc("Item Group", self.custom_item_group)
					self.custom_status = group.custom_entry_status
				self.save(ignore_permissions=True)

				doc = frappe.new_doc("Batch Status Balance")
				doc.update({
					"batch_no": self.name,
					"status": self.custom_status,
					"warehouse": pr_warehouse[0],
					"qty": pr_warehouse[1]
				})
				doc.save(ignore_permissions=True)
		
					
		if self.reference_doctype == "Stock Entry":
			if self.reference_name:
				st_warehouse = []   
				se = frappe.get_doc("Stock Entry", self.reference_name)
				if se.stock_entry_type == "Material Receipt":
					tab = se.items
					for i in range(0, len(tab)):
						if self.item == tab[i].get("item_code"):
							if tab[i].get("custom_assay_percent"):
								self.custom_assay_percentage = tab[i].get("custom_assay_percent")
							st_warehouse.append(tab[i].get("t_warehouse"))
							st_warehouse.append(tab[i].get("qty"))
							
					if self.custom_item_group:
						group = frappe.get_doc("Item Group", self.custom_item_group)
						self.custom_status = group.custom_entry_status
						
					self.save(ignore_permissions=True)
				
				frappe.errprint(self.batch_qty)
				doc = frappe.new_doc("Batch Status Balance")
				doc.update({
					"batch_no": self.name,
					"status": self.custom_status,
					"warehouse": st_warehouse[0],
					"qty": st_warehouse[1]
				})
				doc.save(ignore_permissions=True)
			


def set_customer_name(self, event):
	if self.reference_doctype == "Work Order":
		if self.reference_name:
			wo = frappe.get_doc("Work Order", self.reference_name)
			if wo.sales_order:
				so = frappe.get_doc("Sales Order", wo.sales_order)
				self.custom_sales_order = so.name
				self.custom_customer_name = so.customer
				
				address = frappe.db.get_value(
					"Dynamic Link",
					{
						"link_doctype": "Customer",
						"link_name": so.customer,
						"parenttype": "Address"
					},
					"parent"
				)
				
				if address:
					country = frappe.db.get_value("Address", address, "country")
					self.custom_customer_country = country if country else "N/A"
				else:
					self.custom_customer_country = "N/A"
					
			item = frappe.get_doc("Item", self.item)
			self.custom_self_life = item.shelf_life_in_days
					
		 # set manuf date
			se = frappe.get_all("Stock Entry", filters={"stock_entry_type": "Material Transfer for Manufacture", "work_order": self.reference_name, "docstatus": 1}, fields=["name", "posting_date"])
			if se:
				date = []
				for i in se:
					date.append(i.get("posting_date"))
				self.manufacturing_date = min(date)
			# set expire date
				if (self.manufacturing_date):
					self.expiry_date = self.manufacturing_date + timedelta(days=self.custom_self_life)
					self.custom_retesting_date = self.manufacturing_date + timedelta(days=item.custom_retesting_period_in_months)

				
			
			
@frappe.whitelist()
def validate_password(passcode):
	user = frappe.session.user
	try:
		check_password(user, passcode)
	except AuthenticationError:
		frappe.throw("Incorrect password. Please try again.", AuthenticationError)

	frappe.msgprint("Password verified.")
	return "Success"
	
			
				
				
