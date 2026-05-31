import frappe
from frappe import _
from frappe.utils import get_link_to_form


def update_psi_bath_count(self, event):
	tab = self.items
	for i in range(0, len(tab)):
		item = frappe.get_doc("Item", tab[i].item_code)

		# Only enforce SSL for GMP items
		is_gmp = frappe.db.get_value("Item Group", item.item_group, "custom_is_gmp")
		if not is_gmp:
			continue

		# Use SSL from the row if set, otherwise look it up
		ssl_name = tab[i].get("custom_supplier_status")
		if ssl_name:
			psi_doc = frappe.get_doc("Supplier Status", ssl_name)
		else:
			psi = frappe.get_all("Supplier Status", filters={"based_on_value": tab[i].item_code, "party": self.supplier, "disabled": 0}, fields=["name"], limit=1)
			if not psi:
				frappe.throw(_("Please create a Supplier Status for this '{0}' item.").format(tab[i].item_code))
			psi_doc = frappe.get_doc("Supplier Status", psi[0]["name"])

		if psi_doc.custom_estatus_ == "Approved":
			# Only increment batch counter for batch-tracked items
			if item.has_batch_no == 1:
				new_count = psi_doc.custom_batch_counter + 1
				frappe.db.set_value("Supplier Status", psi_doc.name, "custom_batch_counter", new_count)
				if new_count % 10 == 0:
					send_batch_count_notification(psi_doc, new_count)
		else:
			# Non-Approved SSL: allow receipt but set batch to Blocked
			if tab[i].get("batch_no"):
				frappe.db.set_value("Batch", tab[i].batch_no, "custom_status", "Blocked")
			frappe.msgprint(
				msg=_("Supplier Status for {0} is not Approved ({1}). Batch has been set to Blocked.").format(
					tab[i].item_code,
					get_link_to_form("Supplier Status", psi_doc.name)
				),
				title=_("Supplier Status Warning"),
				indicator="orange"
			)


def send_batch_count_notification(psi_doc, new_count):
	notification_message = f"""
				<p>The batch count for item <b>{psi_doc.based_on_value}</b> has reached <b>{new_count}</b>.</p>
				<p>Reference PSI: {psi_doc.name}</p>
			"""

	frappe.get_doc({
		"doctype": "Notification Log",
		"subject": f"Batch Threshold Reached for Item: {psi_doc.based_on_value}",
		"email_content": notification_message,
		"for_user": "Administrator",
		"type": "Alert"
	}).insert(ignore_permissions=True)


def validate_dataloggers(self, event):
	"""Check datalogger count on Purchase Receipt against Supplier's requirement."""
	if not self.supplier:
		return

	supplier_doc = frappe.get_cached_doc("Supplier", self.supplier)

	if supplier_doc.get("custom_dataloggers") != "Dataloggers":
		return

	requirement = supplier_doc.get("custom_datalogger_requirements")
	n = supplier_doc.get("custom_n_per_receiving_lot") or 0

	if not requirement or not n:
		return

	if requirement == "N per Receiving":
		expected = n
	elif requirement == "N per Lot":
		expected = n * len(self.items)
	else:
		return

	received = self.get("custom_no_of_dataloggers_received") or 0

	if received != expected:
		frappe.msgprint(
			msg=_("Number of Dataloggers received ({0}) does not match the number in Supplier Master record. "
				"Expected: {1} ({2}, N={3}).").format(received, expected, requirement, n),
			title=_("Datalogger Warning"),
			indicator="orange"
		)


def reduce_batch_status_balance_qty_during_cancel(self, event):
		tab = self.items
		for i in range(0, len(tab)):
			if tab[i].get("batch_no"):
				bls_doc1 = frappe.get_all("Batch Status Balance", filters={"batch_no": tab[i].get("batch_no")}, fields=["name"])
				if bls_doc1:
					for k in bls_doc1:
						doc1 = frappe.get_doc("Batch Status Balance", k.get("name"))
						doc1.qty = 0
						doc1.save(ignore_permissions=True)
