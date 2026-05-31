import frappe


@frappe.whitelist()
def create_repack_container(name):
	# Permission check for API endpoint
	frappe.only_for(["Stock User", "Stock Manager", "System Manager"])

	# Validate stock entry exists
	if not frappe.db.exists("Stock Entry", name):
		frappe.throw("Stock Entry {0} does not exist".format(name))

	stock_entry = frappe.get_doc("Stock Entry", name)
	tab = stock_entry.items
	item = []
	for i in range(0, len(tab)):
		if (tab[i].get("t_warehouse") and tab[i].get("batch_no")):
			item.append({
				"item_code": tab[i].get("item_code"),
				"qty": tab[i].get("qty"),
				"s_warehouse": tab[i].get("t_warehouse"),
				"uom": tab[i].get("uom"),
				"amount": tab[i].get("amount"),
				"use_serial_batch_fields": 1,
				"batch_no": tab[i].get("batch_no") or "",
				# "serial_and_batch_bundle": tab[i].get("serial_and_batch_bundle") or "",
			})
			item.append({
				"item_code": tab[i].get("item_code"),
				"qty": tab[i].get("qty"),
				"t_warehouse": tab[i].get("t_warehouse"),
				"uom": "Container 25 KG",
				"amount": tab[i].get("amount"),
				"use_serial_batch_fields": 1,
				"batch_no": tab[i].get("batch_no") or "",
				# "serial_and_batch_bundle": tab[i].get("serial_and_batch_bundle") or "",
				"is_finished_item": 1
			})
		
	se_doc = frappe.new_doc("Stock Entry")
	se_doc.update({
		"stock_entry_type": "Repack",
		"work_order": stock_entry.work_order or "",
		"pick_list": stock_entry.pick_list or "",
		"items": item,
	})
	se_doc.save(ignore_permissions=True)
	return se_doc.name


def set_batch_from_wo(self, event):
	tab = self.items
	if self.work_order:
		wo = frappe.get_doc("Work Order", self.work_order)
		wo_tab = wo.required_items
		for i in range(0, len(tab)):
			for j in range(0, len(wo_tab)):
				if (tab[i].get("item_code") == wo_tab[j].get("item_code") and tab[i].get("idx") == wo_tab[j].get("idx")):
					tab[i].use_serial_batch_fields = 1
					tab[i].serial_and_batch_bundle = ""
					tab[i].batch_no = wo_tab[j].get("custom_batch")
					
					
def reduce_batch_status_balance_qty(self, event):
	if (self.stock_entry_type == "Manufacture"):
		tab = self.items
		for i in range(0, len(tab)):
			if tab[i].get("batch_no") and tab[i].get("is_finished_item") == 0:
				bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": tab[i].get("batch_no"), "status": "Released"}, fields=["name"])
				if bls_doc1:
					for k in bls_doc1:
						doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
						value1 = doc1.qty - tab[i].get("qty")
						doc1.qty = value1
						doc1.save(ignore_permissions=True)
	  
	  
def increase_stock_during_cancel(self, event):
	if (self.stock_entry_type == "Manufacture"):
		tab = self.items
		for i in range(0, len(tab)):
			if tab[i].get("batch_no") and tab[i].get("is_finished_item") == 0:
				bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": tab[i].get("batch_no"), "status": "Released"}, fields=["name"])
				if bls_doc1:
					for k in bls_doc1:
						doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
						value1 = doc1.qty + tab[i].get("qty")
						doc1.qty = value1
						doc1.save(ignore_permissions=True)
	
			
			