# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class LabelPrintLedger(Document):
	def validate(self):
		if not self.printed_by:
			self.printed_by = frappe.session.user
		if not self.printed_on:
			self.printed_on = now_datetime()
		if not self.status:
			self.status = "Active"
