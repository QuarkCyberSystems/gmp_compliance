import frappe
from frappe.utils import today, getdate


def status_expired():
    doc = frappe.get_all("Supplier Status", filters={"custom_estatus_": ["!=", "Expired"], "docstatus": ["!=", 2]}, fields=["name", "custom_valid_to"])
    for i in doc:
        spi_doc = frappe.get_doc("Supplier Status", i.name)
        if spi_doc.custom_valid_to:
            if getdate(spi_doc.custom_valid_to) < getdate(today()):
                frappe.errprint(spi_doc.name)
                spi_doc.custom_estatus_ = "Expired"
                spi_doc.custom_blocking_reason = "Expiration"
                spi_doc.save(ignore_permissions=True)
                frappe.db.commit()
                
                
def man_fields_alert(self, event):
    if not self.custom_manufacturer and not self.custom_manufacturer_chain:
        frappe.throw("Please select Manufacturer or Manufacturer Chain")
    # if self.restrict_based_on == "Item":
    #     if self.based_on_value:
    #         item = frappe.get_doc("Item", self.based_on_value)
    #         self.custom_item_group = item.item_group
    #         self.custom_internal_article_number_jkz = item.item_name
            
            
def update_item_enable(self, event):
    item = frappe.get_doc("Item", self.based_on_value)
    if item.disabled == 1:
        frappe.db.set_value("Item", self.based_on_value, "disabled", 0)
        frappe.db.commit()
    
    
