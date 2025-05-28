import frappe

def deactivte_bom():
    doc = frappe.get_all("BOM", filters={"is_active": 1, "workflow_state": "Open"}, fields=["name"])
    if doc:
        for i in doc:
            bom = frappe.get_doc("BOM", i.name)
            item = frappe.get_doc("Item", bom.item)
            if item.custom_category == "R&D":
                bom.is_active = 0
                bom.save()
                frappe.db.commit()
                
def set_bom_version(self, event):
    if self.name and "-" in self.name:
        self.custom_bom_version = self.name.split("-")[-1]
        self.save(ignore_permissions=True)
    
    
                

@frappe.whitelist()
def update_bom_workflow_state(item, category):
    bom = frappe.get_all("BOM", filters={"item": item}, fields=["name"])
    if bom:
        for i in bom:
            bom = frappe.get_doc("BOM", i.name)
            if category == "R&D":
                bom.is_active = 0
                bom.save()
                frappe.db.commit()
                frappe.msgprint("BOM is deactivated")
            if category == "Commercial":
                bom.is_active = 1
                bom.save()
                frappe.db.commit()
                frappe.msgprint("BOM is activated")
                
                
@frappe.whitelist()
def get_item_group_items():
    return frappe.db.sql("""
        SELECT name
        FROM `tabItem Group`
        WHERE parent_item_group IN ('Raw Material', 'Semi Finished')
    """, as_dict=True)
    
    
@frappe.whitelist()
def get_item_group_items1():
    return frappe.db.sql("""
        SELECT name
        FROM `tabItem Group`
        WHERE parent_item_group IN ('Finished', 'Semi Finished')
    """, as_dict=True)                
                
