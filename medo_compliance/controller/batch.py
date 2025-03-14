import frappe
from frappe.utils import today, getdate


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
    if self.reference_doctype == "Purchase Receipt":
        if self.reference_name:
            pr = frappe.get_doc("Purchase Receipt", self.reference_name)
            tab = pr.items
            for i in range(0, len(tab)):
                if self.item == tab[i].get("item_code"):
                    self.custom_vendor_lot_no = tab[i].get("custom_vendor_lot_no")

                
                
