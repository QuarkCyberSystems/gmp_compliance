# Copyright (c) 2025, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class SupplierStatus(Document):
	def validate(self):
		self.validate_unique_supplier_item_manufacturer()

	def validate_unique_supplier_item_manufacturer(self):
		filters = {
			"party": self.party,
			"based_on_value": self.based_on_value,
			"docstatus": ["!=", 2],
			"name": ["!=", self.name],
		}

		if self.custom_manufacturer:
			filters["custom_manufacturer"] = self.custom_manufacturer
			label = _("Manufacturer {0}").format(frappe.bold(self.custom_manufacturer))
		elif self.custom_manufacturer_chain:
			filters["custom_manufacturer_chain"] = self.custom_manufacturer_chain
			label = _("Manufacturer Chain {0}").format(frappe.bold(self.custom_manufacturer_chain))
		else:
			filters["custom_manufacturer"] = ("is", "not set")
			filters["custom_manufacturer_chain"] = ("is", "not set")
			label = None

		existing = frappe.db.exists("Supplier Status", filters)
		if existing:
			msg = _("A Supplier Status already exists for Supplier {0} and Item {1}").format(
				frappe.bold(self.party), frappe.bold(self.based_on_value)
			)
			if label:
				msg += _(" with {0}").format(label)
			msg += ": " + frappe.bold(existing)
			frappe.throw(msg, title=_("Duplicate Supplier Status"))
