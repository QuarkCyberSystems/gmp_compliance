import frappe
from frappe.utils import today, add_days, getdate


def send_manufacturer_document_notifications():
    six_months_ahead = add_days(today(), 180)

    manufacturers = frappe.get_all(
        "Manufacturer",
        fields=["name", "full_name"]
    )

    for manufacturer in manufacturers:
        expiring_docs = frappe.get_all(
            "Supplier Document",
            filters={"parent": manufacturer.name, "valid_to": six_months_ahead},
            fields=["name", "valid_to"]
        )

        if expiring_docs:
            notification_message = f"Reminder: Documents for <b>{manufacturer['full_name']} - {six_months_ahead}</b> are expiring soon."

            frappe.get_doc({
                "doctype": "Notification Log",
                "subject": "Document Expiry Reminder",
                "email_content": notification_message,
                "for_user": "Administrator",  # Change this to the appropriate role/user
                "type": "Alert"
            }).insert(ignore_permissions=True)
            


def send_manufacturer_reduced_testing_evaluation_date_notifications():
    day = getdate(today())
    manufacturers = frappe.get_all(
        "Manufacturer",
        fields=["name", "full_name", "custom_reduced_testing_evaluation_date"]
    )
    for manufacturer in manufacturers:
        if manufacturer['custom_reduced_testing_evaluation_date']:
            two_months = getdate(add_days(manufacturer['custom_reduced_testing_evaluation_date'], -60))
            if two_months == day:
                notification_message = f"Reminder: Reduced Testing Evaluation Date for <b>{manufacturer['full_name']}</b> on <b>{manufacturer['custom_reduced_testing_evaluation_date']}</b> is expiring soon."

                frappe.get_doc({
                    "doctype": "Notification Log",
                    "subject": "Reduced Testing Evaluation Date Expiry Reminder",
                    "email_content": notification_message,
                    "for_user": "Administrator",
                    "type": "Alert"
                }).insert(ignore_permissions=True)

                frappe.db.commit()
