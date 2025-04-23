import frappe
from erpnext.controllers.queries import get_batch_no
from frappe.utils import nowdate



# def fetch_batch_fefo(self, event):
# 	tab = self.locations
# 	if len(tab) > 0:
# 		for i in range(len(tab)):
# 			if tab[i].get("batch_no"):
# 				warehouse = tab[i].get("warehouse")
# 				bin_list = frappe.get_all("Batch",filters={"item": tab[i].get("item_code"),"disabled": ["!=", 1],"custom_status": "Released", "batch_qty": [">", 0]}, fields=["name", "expiry_date"])
# 				serial_and_batch_bundle = frappe.get_all("Serial and Batch Bundle", filters = {"item_code":tab[i].get("item_code"),"warehouse":warehouse}, fields=["name"])
# 				valid_batches = [b for b in bin_list if b.get("expiry_date")]
# 				if valid_batches:
# 					earliest_batch = min(valid_batches, key=lambda x: x["expiry_date"])
# 					frappe.msgprint(f"Batch with earliest expiry: {earliest_batch['name']} - Expiry: {earliest_batch['expiry_date']}")
# 					tab[i]["batch_no"] = earliest_batch["name"]
	 
	 
	 
# def fetch_batch_fefo(self, event):
# 	tab = self.locations
# 	if len(tab) > 0:
# 		for i in range(len(tab)):
# 			item_code = tab[i].get("item_code")
# 			warehouse = tab[i].get("warehouse")

# 			# Only proceed if batch_no is provided (can change this if logic needs to always fetch)
# 			if tab[i].get("batch_no"):
# 				# Step 1: Get all eligible batches for the item
# 				batch_list = frappe.get_all(
# 					"Batch",
# 					filters={
# 						"item": item_code,
# 						"disabled": 0,
# 						"custom_status": "Released",
# 						"batch_qty": [">", 0]
# 					},
# 					fields=["name", "expiry_date"]
# 				)

# 				# Step 2: Filter batches that exist in Serial and Batch Entry for the same warehouse
# 				valid_batches = []
# 				for batch in batch_list:
# 					exists = frappe.db.exists(
# 						{
# 							"doctype": "Serial and Batch Entry",
# 							"parenttype": "Serial and Batch Bundle",
# 							"batch_no": batch["name"],
# 							"warehouse": warehouse
# 						}
# 					)
# 					if exists and batch.get("expiry_date"):
# 						valid_batches.append(batch)  # Append full batch dict

# 				# Step 3: Apply FEFO - get the batch with the earliest expiry date
# 				frappe.errprint(valid_batches)
# 				if valid_batches:
# 					earliest_batch = min(valid_batches, key=lambda x: x["expiry_date"])
# 					frappe.errprint(earliest_batch)
# 					tab[i]["batch_no"] = earliest_batch["name"]
# 				else:
# 					frappe.msgprint(f"No valid FEFO batch found in warehouse {warehouse} for item {item_code}.")




def fetch_batch_fefo(self, event):
	tab = self.locations
	today = nowdate()
	for i in range(0, len(tab)):
			if tab[i].get("batch_no"):
				batch_list = []
				item_code = tab[i].get("item_code")
				warehouse = tab[i].get("warehouse")

				filters = {"item_code": item_code, "warehouse": warehouse}
				batches = get_batch_no(None, None, None, None, None, filters)
				for j in batches:
					batch_list.append(j[0])
				valid_batches = frappe.get_all("Batch",filters={"name": ["in", batch_list], "disabled": ["!=", 1],"custom_status": "Released", "batch_qty": [">", 0]},fields=["name", "expiry_date"])

				# valid_batches = [b for b in valid_batches if b.get("expiry_date")]

				valid_batches = [
					b for b in valid_batches
					if b.get("expiry_date") and b.get("expiry_date") >= today
				]
    
				if valid_batches:
					earliest_batch = min(valid_batches, key=lambda x: x["expiry_date"])
					new_batch_no = earliest_batch.get("name")
					if tab[i].get("batch_no") == new_batch_no:
						pass
					else:
						frappe.throw(
							f"Please select batch <b>{new_batch_no}</b> for item <b>{tab[i].get('item_code')}</b> "
							f"because its expiry date is sooner: <b>{earliest_batch.get('expiry_date')}</b>."
						)
					# frappe.db.set_value(tab[i].doctype, tab[i].name, "batch_no", new_batch_no)
					# tab[i].batch_no = earliest_batch.get("name")

