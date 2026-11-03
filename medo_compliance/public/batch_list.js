// FAL feedback #13: show the batch qty in the item's alternate UOM (e.g. Kg -> THO) next to
// the batch qty in the list. Extends ERPNext's Batch list settings (indicator kept).
(function () {
	const s = (frappe.listview_settings["Batch"] = frappe.listview_settings["Batch"] || {});
	s.add_fields = (s.add_fields || []).concat(["custom_equivalent_uom", "custom_equivalent_factor"]);
	s.formatters = Object.assign(s.formatters || {}, {
		batch_qty(value, df, doc) {
			const qty = format_number(value || 0, null, 3);
			if (!doc.custom_equivalent_uom || !doc.custom_equivalent_factor) return qty;
			const eq = format_number((value || 0) * doc.custom_equivalent_factor, null, 2);
			return `${qty} <span class="text-muted">(= ${eq} ${frappe.utils.escape_html(doc.custom_equivalent_uom)})</span>`;
		},
	});
})();
