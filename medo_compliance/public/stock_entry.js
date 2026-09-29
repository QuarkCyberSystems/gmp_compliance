frappe.ui.form.on("Stock Entry", {
	refresh: function (frm, cdt, cdn) {
        // "Create Repack" retired (client, 2026-07-16): the container documentation is handled
        // by the WO's Intermediate/Shipping/Sample labels (count from the BOM container master,
        // audited via the Label Print Ledger). The sketch-quality repack (hardcoded
        // "Container 25 KG" UoM, 1:1 qty copy, no conversion) only produced unusable drafts.
        // Server endpoint create_repack_container kept for a one-line revert if FAL ever wants
        // FG stock ledgered in container units -- rework the qty math first if so.
    }
});