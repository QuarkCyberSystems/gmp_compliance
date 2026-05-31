# Copyright (c) 2025, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class MedoSettings(Document):
	def on_update(self):
		self._sync_item_flags()

	def _sync_item_flags(self):
		"""Mark items in Purchase Item Groups with is_purchase_item=1 and items
		in Produced Item Groups with custom_is_manufactured=1. Additive only;
		never clears flags."""
		purchase_groups = [r.item_group for r in (self.purchase_item_groups or []) if r.item_group]
		produced_groups = [r.item_group for r in (self.produced_item_groups or []) if r.item_group]

		if purchase_groups:
			frappe.db.sql(
				"""UPDATE `tabItem` SET is_purchase_item = 1
				   WHERE item_group IN %(groups)s
				     AND (is_purchase_item = 0 OR is_purchase_item IS NULL)""",
				{"groups": purchase_groups},
			)

		if produced_groups:
			columns = frappe.db.get_table_columns("Item")
			if "custom_is_manufactured" in columns:
				frappe.db.sql(
					"""UPDATE `tabItem` SET custom_is_manufactured = 1
					   WHERE item_group IN %(groups)s
					     AND (custom_is_manufactured = 0 OR custom_is_manufactured IS NULL)""",
					{"groups": produced_groups},
				)
