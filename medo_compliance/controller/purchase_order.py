import frappe
from frappe import _
from frappe.model.mapper import get_mapped_doc
from frappe.utils import get_link_to_form


def check_psi(self, event): #validate of Purchase Order
    tab = self.items
    for i in range(0, len(tab)):
        item = frappe.get_doc("Item", tab[i].item_code)
        if item.custom_category == "Commercial":
            psi = frappe.get_all("Supplier Status", filters={"based_on_value": tab[i].item_code, "party": self.supplier}, fields=["name"])
            if psi:
                psi_doc = frappe.get_doc("Supplier Status", psi[0]["name"])
                if psi_doc.custom_estatus_ == "Approved":
                    pass
                else:
                    frappe.throw(f"{tab[i].item_code} is not approved for this supplier. Please check the {get_link_to_form('Supplier Status', psi_doc.name)}")
            else:
                frappe.throw(_("Please create a Supplier Status for this '{0}' item.").format(tab[i].item_code))
                
@frappe.whitelist() #trigger when selecting item itself. linked with public/item.js
def to_check_item_category(item_code, supplier):
	item = frappe.get_doc("Item", item_code)
	if item.custom_category == "Commercial":
		psi = frappe.get_all("Supplier Status", filters={"based_on_value": item_code, "party": supplier}, fields=["name"])
		if psi:
			psi_doc = frappe.get_doc("Supplier Status", psi[0]["name"])
			if psi_doc.custom_estatus_ == "Approved":
				pass
			else:
				frappe.throw(f"{item_code} is not approved for this supplier. Please check the {get_link_to_form('Supplier Status', psi_doc.name)}")
		else:
			frappe.throw(_("Please create a Supplier Status for this '{0}' item.").format(item_code))