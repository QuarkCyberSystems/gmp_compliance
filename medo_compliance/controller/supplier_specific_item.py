import frappe
from frappe.utils import today, getdate
from frappe.contacts.address_and_contact import (
	delete_contact_and_address,
	load_address_and_contact,
)
from frappe.contacts.doctype.contact.contact import get_contact_details
from frappe.contacts.doctype.address.address import get_address_display, get_default_address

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
        
        
def address_and_contact(self, event):
	load_address_and_contact(self)
 

# @frappe.whitelist()
# def fetch_supplier_address_contact(custom_manufacturer):
#     out = {}
#     doc = frappe.get_doc("Manufacturer", custom_manufacturer)

#     # Get contact details
#     contact_info = get_contact_details(doc)
#     out.update(contact_info)

#     # Get all addresses linked to the Manufacturer
#     addresses = frappe.get_all("Address", 
#         filters={
#             "disabled": 0,
#             "link_doctype": "Manufacturer",
#             "link_name": custom_manufacturer
#         },
#         fields=["name"]
#     )

#     # Format addresses
#     address_html_list = []
#     for addr in addresses:
#         address_html = get_address_display(addr.name)
#         address_html_list.append(address_html)

#     out["address_html"] = "<hr>".join(address_html_list) if address_html_list else "No Address Found"
#     return out



@frappe.whitelist()
def fetch_supplier_address_contact(custom_manufacturer):
    out = {}

    # 🔹 Fetch all Contact links for the Manufacturer
    contact_links = frappe.get_all("Dynamic Link", {
        "link_doctype": "Manufacturer",
        "link_name": custom_manufacturer,
        "parenttype": "Contact"
    }, ["parent"])

    contact_html_list = []

    for link in contact_links:
        try:
            contact = frappe.get_doc("Contact", link.parent)
            phone = contact.phone or ""
            mobile_no = contact.mobile_no or ""
            email_id = contact.email_id or ""

            html = f"""
                <div style="margin-bottom: 10px;">
                    <b>{contact.first_name or ''} {contact.last_name or ''}</b><br>
                    Phone: {phone}<br>
                    Mobile: {mobile_no}<br>
                    Email: {email_id}
                </div>
                <hr>
            """
            contact_html_list.append(html)
        except Exception as e:
            frappe.log_error(f"Error fetching contact {link.parent}: {str(e)}")

    out["contact_html"] = "".join(contact_html_list) if contact_html_list else "<div>No Contacts Found</div>"

    # 🔹 Fetch all Address links for the Manufacturer
    address_links = frappe.get_all("Dynamic Link", {
        "link_doctype": "Manufacturer",
        "link_name": custom_manufacturer,
        "parenttype": "Address"
    }, ["parent"])

    address_html_list = []

    for link in address_links:
        try:
            address_doc = frappe.get_doc("Address", link.parent)
            address_display = get_address_display(address_doc.name)  # or address_doc.as_dict()
            address_html_list.append(f"""
                <div style="margin-bottom: 10px;">
                    {address_display}
                </div>
                <hr>
            """)
        except Exception as e:
            frappe.log_error(f"Error fetching address {link.parent}: {str(e)}")

    out["address_html"] = "".join(address_html_list) if address_html_list else "<div>No Addresses Found</div>"

    return out



    
    
