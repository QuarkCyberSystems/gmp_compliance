from erpnext.stock.doctype.batch.batch import Batch
from frappe.utils import flt


class CustomBatch(Batch):
	@property
	def custom_equivalent_qty(self):
		"""Virtual field (FAL feedback #13): the batch qty in the item's alternate UOM, e.g. Kg -> THO.
		Computed here, not via the field's `options`: on a Float field the form treats options as a
		currency field and would print a currency symbol."""
		return flt(self.get("batch_qty")) * flt(self.get("custom_equivalent_factor"))
