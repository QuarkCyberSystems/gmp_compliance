import frappe
from frappe.utils import today, add_days


def send_supplier_document_notifications():
    six_months_ahead = add_days(today(), 180)

    suppliers = frappe.get_all(
        "Supplier",
        fields=["name", "supplier_name"]
    )

    for supplier in suppliers:
        expiring_docs = frappe.get_all(
            "Supplier Document",
            filters={"parent": supplier.name, "valid_to": six_months_ahead},
            fields=["name", "valid_to"]
        )

        if expiring_docs:
            notification_message = f"Reminder: Documents for <b>{supplier['supplier_name']} - {six_months_ahead}</b> are expiring soon."

            frappe.get_doc({
                "doctype": "Notification Log",
                "subject": "Document Expiry Reminder",
                "email_content": notification_message,
                "for_user": "Administrator",  # Change this to the appropriate role/user
                "type": "Alert"
            }).insert(ignore_permissions=True)