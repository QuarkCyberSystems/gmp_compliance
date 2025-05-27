# Copyright (c) 2025, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt
# 
import frappe
from frappe.model.document import Document


class ManufacturerChain(Document):
	def validate(self):
		tab = self.manufacturer_chain_table
		if len(tab) >0:
			for i in range(0, len(tab)):
				if tab[i].get("activity"):
					pass
				else:
					frappe.throw(f"{tab[i].get('manufacturer_number')} - Activity is missing")
