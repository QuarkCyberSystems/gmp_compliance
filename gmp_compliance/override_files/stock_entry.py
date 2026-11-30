import frappe
from frappe import _
from frappe.utils import cstr, flt

from erpnext.stock.doctype.stock_entry.stock_entry import StockEntry


class CustomStockEntry(StockEntry):
	def check_if_operations_completed(self):
		"""Override of ERPNext's operations gate on the Manufacture entry.

		Client decision (Work Orders workshop + 2026-07-13): weighing/manufacturing steps
		are NOT tracked through Job Cards -- operators weigh, print labels, and at the end
		declare the produced qty on ONE final Manufacture entry. The native check blocks
		that entry until every operation's Job Card is completed, which is exactly the
		UAT complaint ('no option to proceed with the operations execution'). The real
		gate for finishing is dispensing completeness within tolerance
		(dispensing.create_final_manufacture_entry -> _wo_all_dispensed), so this check
		is disabled."""
		return

	def set_process_loss_qty(self):
		"""Override of ERPNext's StockEntry.set_process_loss_qty.

		ERPNext resets process_loss_qty to max(Work Order Operation.process_loss_qty)
		whenever the WO has operations. That column is a Float defaulting to 0, so on any
		WO whose operations never track loss, an explicitly declared yield loss (the
		'declare produced qty' finish flow) is silently wiped back to 0 on every
		validate. Defer to the operations figure only when it is actually set."""
		if self.purpose in ("Manufacture", "Repack") and self.work_order and flt(self.process_loss_qty):
			ops = frappe.get_all(
				"Work Order Operation",
				filters={"parent": self.work_order},
				fields=[{"MAX": "process_loss_qty", "as": "process_loss_qty"}],  # v16: no SQL-function strings
			)
			if not flt(ops and ops[0].process_loss_qty):
				# keep the declared loss; still derive the percentage like core does
				if not self.process_loss_percentage and flt(self.fg_completed_qty):
					self.process_loss_percentage = flt(
						flt(self.process_loss_qty) / flt(self.fg_completed_qty) * 100
					)
				return
		super().set_process_loss_qty()

	def validate_bom(self):
		"""Override of ERPNext's StockEntry.validate_bom.

		ERPNext (via erpnext.manufacturing.doctype.bom.bom.validate_bom_no) rejects any
		BOM that isn't submitted (docstatus == 1). Medochemie needs to consume against
		draft BOMs as well, so we re-implement the same checks here but drop the
		"must be submitted" guard. The BOM must still be *active* and the line item must
		still genuinely belong to the BOM.
		"""
		for d in self.get("items"):
			if d.bom_no and d.is_finished_item:
				item_code = d.original_item or d.item_code
				_validate_bom_no_allow_draft(item_code, d.bom_no)


def _validate_bom_no_allow_draft(item, bom_no):
	"""Same as erpnext ...bom.validate_bom_no but without the docstatus==1 requirement."""
	bom = frappe.get_doc("BOM", bom_no)
	if not bom.is_active:
		frappe.throw(_("BOM {0} must be active").format(bom_no))
	# Submission check intentionally removed: draft BOMs are allowed for Medochemie.
	if item:
		rm_item_exists = False
		for d in bom.items:
			if d.item_code.lower() == item.lower():
				rm_item_exists = True
		for d in bom.secondary_items:  # v16: BOM.scrap_items was renamed secondary_items
			if d.item_code.lower() == item.lower():
				rm_item_exists = True
		if (
			bom.item.lower() == item.lower()
			or bom.item.lower() == cstr(frappe.db.get_value("Item", item, "variant_of")).lower()
		):
			rm_item_exists = True
		if not rm_item_exists:
			frappe.throw(_("BOM {0} does not belong to Item {1}").format(bom_no, item))
