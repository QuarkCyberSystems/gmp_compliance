import frappe
from frappe.utils import today, getdate
from dateutil.relativedelta import relativedelta
from frappe.contacts.address_and_contact import (
	delete_contact_and_address,
	load_address_and_contact,
)
from frappe.contacts.doctype.contact.contact import get_contact_details
from frappe.contacts.doctype.address.address import get_address_display, get_default_address

@frappe.whitelist()
def get_supplier_status_item_groups():
    """Return item groups allowed for Supplier Status item selection from Medo Settings."""
    settings = frappe.get_single("Medo Settings")
    if settings.supplier_status_item_groups:
        return [row.item_group for row in settings.supplier_status_item_groups]
    return []


@frappe.whitelist()
def status_expired():
    doc = frappe.get_all("Supplier Status", filters={"custom_estatus_": ["!=", "Expired"], "docstatus": ["!=", 2]}, fields=["name", "custom_valid_to"])
    expired_count = 0
    expired_names = []
    for i in doc:
        if i.custom_valid_to and getdate(i.custom_valid_to) < getdate(today()):
            frappe.db.set_value("Supplier Status", i.name, {
                "custom_estatus_": "Expired",
                "custom_blocking_reason": "Expiration",
                "docstatus": 2,
                "disabled": 1
            })
            expired_count += 1
            expired_names.append(i.name)
    frappe.db.commit()
    return {"expired_count": expired_count, "expired_names": expired_names}


@frappe.whitelist()
def reset_batch_counters_manual():
    """Manually reset all SSL batch counters to 0. Called from Medo Settings."""
    result = frappe.db.sql("SELECT COUNT(*) FROM `tabSupplier Status` WHERE custom_batch_counter > 0")[0][0]
    frappe.db.sql("UPDATE `tabSupplier Status` SET custom_batch_counter = 0 WHERE custom_batch_counter > 0")
    frappe.db.commit()
    return {"reset_count": result}


def reset_batch_counters():
    """Reset all SSL batch counters to 0 based on Medo Settings frequency."""
    frequency = frappe.db.get_single_value("Medo Settings", "batch_counter_reset_frequency") or "Yearly"
    current_month = getdate(today()).month

    reset_months = [1]  # Yearly: Jan only
    if frequency == "Semi-Annual":
        reset_months = [1, 7]  # Jan + Jul

    if current_month in reset_months:
        frappe.db.sql("UPDATE `tabSupplier Status` SET custom_batch_counter = 0 WHERE custom_batch_counter > 0")
        frappe.db.commit()


def set_valid_to(self, event):
    """Default Valid To to N years after Valid From, where N is configurable in
    Medo Settings (Supplier Status Validity (Years), default 3). Only filled when
    Valid To is empty, so a value the user edits before submitting is preserved."""
    if not self.custom_valid_from or self.custom_valid_to:
        return
    years = frappe.db.get_single_value("Medo Settings", "supplier_status_validity_years") or 3
    self.custom_valid_to = getdate(self.custom_valid_from) + relativedelta(years=int(years))


def man_fields_alert(self, event):
    if not self.custom_manufacturer and not self.custom_manufacturer_chain:
        frappe.throw("Please select Manufacturer or Manufacturer Chain")


def update_item_enable(self, event):
    item = frappe.get_doc("Item", self.based_on_value)
    if item.disabled == 1:
        frappe.db.set_value("Item", self.based_on_value, "disabled", 0)
        frappe.db.commit()


def sync_disabled_with_status(self, event):
    """Keep disabled checkbox in sync with status: Approved = enabled, all else = disabled."""
    should_be_disabled = 0 if self.custom_estatus_ == "Approved" else 1
    if self.disabled != should_be_disabled:
        self.disabled = should_be_disabled
        # Also force DB update for on_update event (after save)
        if event == "on_update":
            frappe.db.set_value("Supplier Status", self.name, "disabled", should_be_disabled, update_modified=False)
            frappe.db.commit()


def address_and_contact(self, event):
	load_address_and_contact(self)


@frappe.whitelist()
def fetch_supplier_address_contact(custom_manufacturer):
    out = {}

    # Fetch all Contact links for the Manufacturer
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
        except (frappe.DoesNotExistError, frappe.ValidationError) as e:
            frappe.log_error(f"Error fetching contact {link.parent}: {str(e)}", "Contact Fetch Error")
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Unexpected Error fetching contact")

    out["contact_html"] = "".join(contact_html_list) if contact_html_list else "<div>No Contacts Found</div>"

    # Fetch all Address links for the Manufacturer
    address_links = frappe.get_all("Dynamic Link", {
        "link_doctype": "Manufacturer",
        "link_name": custom_manufacturer,
        "parenttype": "Address"
    }, ["parent"])

    address_html_list = []

    for link in address_links:
        try:
            address_doc = frappe.get_doc("Address", link.parent)
            address_display = get_address_display(address_doc.name)
            address_html_list.append(f"""
                <div style="margin-bottom: 10px;">
                    {address_display}
                </div>
                <hr>
            """)
        except (frappe.DoesNotExistError, frappe.ValidationError) as e:
            frappe.log_error(f"Error fetching address {link.parent}: {str(e)}", "Address Fetch Error")
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Unexpected Error fetching address")

    out["address_html"] = "".join(address_html_list) if address_html_list else "<div>No Addresses Found</div>"

    return out
