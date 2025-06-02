import frappe
from frappe import _
from frappe.utils import get_link_to_form


def update_psi_bath_count(self, event): #batch counter 
	tab = self.items
	for i in range(0, len(tab)):
		item = frappe.get_doc("Item", tab[i].item_code)
		if item.has_batch_no == 1:
			psi = frappe.get_all("Supplier Status", filters={"based_on_value": tab[i].item_code, "party": self.supplier, "disabled": 0}, fields=["name"])
			if psi:
				psi_doc = frappe.get_doc("Supplier Status", psi[0]["name"])
				if psi_doc.custom_estatus_ == "Approved":
					new_count = psi_doc.custom_batch_counter +1
					frappe.db.set_value("Supplier Status", psi_doc.name, "custom_batch_counter", new_count)
					if new_count % 10 == 0:
						send_batch_count_notification(psi_doc, new_count)
				else:
					frappe.throw(f"{tab[i].item_code} is not approved for this supplier. Please check the {get_link_to_form('Supplier Status', psi_doc.name)}")
			else:
				frappe.throw(_("Please create a Supplier Status for this '{0}' item.").format(tab[i].item_code))
	
 
	
def send_batch_count_notification(psi_doc, new_count):
	notification_message = f"""
				<p>The batch count for item <b>{psi_doc.based_on_value}</b> has reached <b>{new_count}</b>.</p>
				<p>Reference PSI: {psi_doc.name}</p>
			"""

	frappe.get_doc({
		"doctype": "Notification Log",
		"subject": f"Batch Threshold Reached for Item: {psi_doc.based_on_value}",
		"email_content": notification_message,
		"for_user": "Administrator",  # Change this to the appropriate role/user
		"type": "Alert"
	}).insert(ignore_permissions=True)
 
 
def reduce_batch_status_balance_qty_during_cancel(self, event):
		tab = self.items
		for i in range(0, len(tab)):
			if tab[i].get("batch_no"):
				bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": tab[i].get("batch_no")}, fields=["name"])
				if bls_doc1:
					for k in bls_doc1:
						doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
						doc1.qty = 0
						doc1.save(ignore_permissions=True)