# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class InventoryStatusTransitionRule(Document):
    def validate(self):
        if self.from_status == self.to_status:
            frappe.throw(_("From Status and To Status cannot be the same"))

        duplicate = frappe.db.exists(
            "Inventory Status Transition Rule",
            {
                "from_status": self.from_status,
                "to_status": self.to_status,
                "role": self.role,
                "item_group": self.item_group,
                "name": ["!=", self.name],
            },
        )
        if duplicate:
            frappe.throw(
                _("A transition rule for {0} → {1} ({2}, {3}) already exists: {4}").format(
                    self.from_status, self.to_status, self.role, self.item_group, duplicate
                )
            )
