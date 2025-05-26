# your_app/your_app/doctype/inventory_status_change/inventory_status_change.py

import frappe
from frappe.model.document import Document

class InventoryStatusChange(Document):
    def validate(self):
        tab = self.table_tixd
        if (len(tab) > 0):
            for i in range(0, len(tab)):
                if tab[i].get("qty") < (tab[i].get("quarantine") or 0):
                    frappe.throw(f"Quarantine Qty is Higher than {tab[i].get('current_status')} qty")
                    
                if tab[i].get("qty") < (tab[i].get("released") or 0):
                    frappe.throw(f"Released Qty is Higher than {tab[i].get('current_status')} qty")
                    
                if tab[i].get("qty") < (tab[i].get("blocked") or 0):
                    frappe.throw(f"Blocked Qty is Higher than {tab[i].get('current_status')} qty")
                    
                if tab[i].get("qty") < (tab[i].get("rejected") or 0):
                    frappe.throw(f"Rejected Qty is Higher than {tab[i].get('current_status')} qty")
                
        
    def before_submit(self):
        frappe.errprint("lllllllllllliiiihh")
        tab = self.table_tixd
        if (len(tab) > 0):
            for i in range(0, len(tab)):
                if tab[i].get("qty") > 0:
                    # quarantine qty
                    if tab[i].get("quarantine") > 0:
                        # update existing qty -> from status
                        bls_doc = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": tab[i].get("current_status")}, fields=["name"])
                        if bls_doc:
                            for j in bls_doc:
                                doc = frappe.get_doc("Batch Status Balance", j.get("name"))
                                value = doc.qty - tab[i].get("quarantine")
                                doc.qty = value
                                doc.save(ignore_permissions=True)
                                
                        # update / create  changing qty -> to status
                        bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": "Quarantine"}, fields=["name"])
                        if bls_doc1:
                            for k in bls_doc1:
                                doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
                                value1 = doc1.qty + tab[i].get("quarantine")
                                doc1.qty = value1
                                doc1.save(ignore_permissions=True)
                                
                        else:
                            new_doc = frappe.new_doc("Batch Status Balance")
                            new_doc.update({
                                "batch_no": self.batch_no,
                                "status": "Quarantine",
                                "warehouse": tab[i].get("warehouse"),
                                "uom": tab[i].get("uom"),
                                "qty": tab[i].get("quarantine")
                            })
                            new_doc.save(ignore_permissions=True)
                            
                            
                    # Released qty
                    if tab[i].get("released") > 0:
                        frappe.errprint("lllllllll")
                        # update existing qty -> from status
                        bls_doc = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": tab[i].get("current_status")}, fields=["name"])
                        if bls_doc:
                            frappe.errprint("mmmmmmmmm")
                            for j in bls_doc:
                                doc = frappe.get_doc("Batch Status Balance", j.get("name"))
                                value = doc.qty - tab[i].get("released")
                                doc.qty = value
                                doc.save(ignore_permissions=True)
                                
                        # update / create  changing qty -> to status
                        bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": "Released"}, fields=["name"])
                        if bls_doc1:
                            for k in bls_doc1:
                                doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
                                value1 = doc1.qty + tab[i].get("released")
                                doc1.qty = value1
                                doc1.save(ignore_permissions=True)
                                
                        else:
                            new_doc = frappe.new_doc("Batch Status Balance")
                            new_doc.update({
                                "batch_no": self.batch_no,
                                "status": "Released",
                                "warehouse": tab[i].get("warehouse"),
                                "uom": tab[i].get("uom"),
                                "qty": tab[i].get("released")
                            })
                            new_doc.save(ignore_permissions=True)
                            
                            
                    # Blocked qty
                    if tab[i].get("blocked") > 0:
                        # update existing qty -> from status
                        bls_doc = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": tab[i].get("current_status")}, fields=["name"])
                        if bls_doc:
                            for j in bls_doc:
                                doc = frappe.get_doc("Batch Status Balance", j.get("name"))
                                value = doc.qty - tab[i].get("blocked")
                                doc.qty = value
                                doc.save(ignore_permissions=True)
                                
                        # update / create  changing qty -> to status
                        bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": "Blocked"}, fields=["name"])
                        if bls_doc1:
                            for k in bls_doc1:
                                doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
                                value1 = doc1.qty + tab[i].get("blocked")
                                doc1.qty = value1
                                doc1.save(ignore_permissions=True)
                                
                        else:
                            new_doc = frappe.new_doc("Batch Status Balance")
                            new_doc.update({
                                "batch_no": self.batch_no,
                                "status": "Blocked",
                                "warehouse": tab[i].get("warehouse"),
                                "uom": tab[i].get("uom"),
                                "qty": tab[i].get("blocked")
                            })
                            new_doc.save(ignore_permissions=True)
                            
                            
                    # Rejected qty
                    if tab[i].get("rejected") > 0:
                        # update existing qty -> from status
                        bls_doc = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": tab[i].get("current_status")}, fields=["name"])
                        if bls_doc:
                            for j in bls_doc:
                                doc = frappe.get_doc("Batch Status Balance", j.get("name"))
                                value = doc.qty - tab[i].get("rejected")
                                doc.qty = value
                                doc.save(ignore_permissions=True)
                                
                        # update / create  changing qty -> to status
                        bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": self.batch_no, "warehouse": tab[i].get("warehouse"), "status": "Rejected"}, fields=["name"])
                        if bls_doc1:
                            for k in bls_doc1:
                                doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
                                value1 = doc1.qty + tab[i].get("rejected")
                                doc1.qty = value1
                                doc1.save(ignore_permissions=True)
                                
                        else:
                            new_doc = frappe.new_doc("Batch Status Balance")
                            new_doc.update({
                                "batch_no": self.batch_no,
                                "status": "Rejected",
                                "warehouse": tab[i].get("warehouse"),
                                "uom": tab[i].get("uom"),
                                "qty": tab[i].get("rejected")
                            })
                            new_doc.save(ignore_permissions=True)
                            
                        
                
            
        

        
        
@frappe.whitelist()
def get_table(batch_no):
    items = []
    bls_doc = frappe.get_all("Batch Status Balance", filters={"batch_no": batch_no}, fields=["name", "warehouse", "status", "qty", "uom"])
    for i in bls_doc:
        items.append({
            "warehouse": i.get("warehouse"),
            "current_status": i.get("status"),
            "qty": i.get("qty"),
            "uom": i.get("uom")
        })
    return items
    
    
