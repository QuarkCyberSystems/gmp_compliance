# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

from erpnext.stock.doctype.item.item import Item


class CustomItem(Item):
	def check_for_active_boms(self):
		# Disabled on purpose: BOMs on this site stay at docstatus 0 and are governed by the
		# BOM workflow, so the stock "Default BOM must be active for this item or its template"
		# check is skipped (same behaviour as the former v15 full-copy override).
		pass
