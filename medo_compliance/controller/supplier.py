import frappe
from frappe.utils import today, add_days, getdate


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
            


def send_supplier_reduced_testing_evaluation_date_notifications():
    day = getdate(today())
    suppliers = frappe.get_all(
        "Supplier",
        fields=["name", "supplier_name", "custom_reduced_testing_evaluation_date"]
    )
    
    for supplier in suppliers:
        if supplier['custom_reduced_testing_evaluation_date']:
            two_months = getdate(add_days(supplier['custom_reduced_testing_evaluation_date'], -60))
            if two_months == day:
                notification_message = f"Reminder: Reduced Testing Evaluation Date for <b>{supplier['supplier_name']}</b> on <b>{supplier['custom_reduced_testing_evaluation_date']}</b> is expiring soon."

                frappe.get_doc({
                    "doctype": "Notification Log",
                    "subject": "Reduced Testing Evaluation Date Expiry Reminder",
                    "email_content": notification_message,
                    "for_user": "Administrator",
                    "type": "Alert"
                }).insert(ignore_permissions=True)

                frappe.db.commit()
