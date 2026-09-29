import frappe
from frappe.utils import today, add_days, getdate
from frappe.contacts.address_and_contact import (
	delete_contact_and_address,
	load_address_and_contact,
)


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
				
def address_and_contact(self, event):
		load_address_and_contact(self)


def validate(self, event):
	"""Auto-calculate validity date fields if source date is set and target is empty.
	The offset (years) is configurable in Medo Settings (Manufacturer Validity (Years),
	default 3)."""
	from dateutil.relativedelta import relativedelta

	years = int(frappe.db.get_single_value("Medo Settings", "manufacturer_validity_years") or 3)

	date_pairs = [
		("custom_last_audit_date", "custom_next_audit_date"),
		("custom_start_date_of_technical_agreement", "custom_expiry_date_of_technical_agreement"),
		("custom_manufacturer_approval_date", "custom_next_approval_date"),
	]

	for source_field, target_field in date_pairs:
		source_date = getdate(self.get(source_field)) if self.get(source_field) else None
		if source_date and not self.get(target_field):
			self.set(target_field, source_date + relativedelta(years=years))


def sync_ssl_fields(self, event):
	"""When Manufacturer data changes, update all linked Supplier Status records."""
	field_map = {
		"full_name": "custom_manufacturer_name",
		"custom_quality_status": "manufacturer_quality_status",
		"custom_last_audit_date": "custom_manufacturer_last_audit_date",
		"custom_next_audit_date": "custom_manufacturer_next_audit_date",
		"custom_start_date_of_technical_agreement": "custom_manufacturer_start_date_of_technical_agreement",
		"custom_expiry_date_of_technical_agreement": "custom_manufacturer_expiry_date_of_technical_agreement",
		"custom_manufacturer_approval_date": "custom_manufacturer_approval_date",
		"custom_next_approval_date": "custom_manufacturer_next_approval_date",
		"custom_reduced_testing_applied": "custom_reduced_testing_applied",
		"custom_reduced_testing_evaluation_date": "custom_manufacturer_reduced_testing_evaluation_date",
	}

	ssl_list = frappe.get_all("Supplier Status",
		filters={"custom_manufacturer": self.name},
		fields=["name"]
	)

	if not ssl_list:
		return

	updates = {}
	for manuf_field, ssl_field in field_map.items():
		updates[ssl_field] = self.get(manuf_field)

	for ssl in ssl_list:
		frappe.db.set_value("Supplier Status", ssl.name, updates, update_modified=False)


def sync_manufacturer_chain_fields(self, event):
	"""When Manufacturer data changes, update all Manufacturer Chain Table rows referencing it."""
	field_map = {
		"full_name": "manufacturer_name",
		"custom_last_audit_date": "last_audit_date",
		"country": "country",
		"custom_quality_status": "quality_status",
	}

	rows = frappe.get_all("Manufacturer Chain Table",
		filters={"manufacturer_number": self.name},
		fields=["name"]
	)
	if not rows:
		return

	updates = {child_field: self.get(manuf_field) for manuf_field, child_field in field_map.items()}

	for row in rows:
		frappe.db.set_value("Manufacturer Chain Table", row.name, updates, update_modified=False)
