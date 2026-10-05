frappe.ui.form.on("Stock Entry", {
	refresh: function (frm, cdt, cdn) {
        // "Create Repack" retired (client, 2026-07-16): the container documentation is handled
        // by the WO's Intermediate/Shipping/Sample labels (count from the BOM container master,
        // audited via the Label Print Ledger). The sketch-quality repack (hardcoded
        // "Container 25 KG" UoM, 1:1 qty copy, no conversion) only produced unusable drafts.
        // Server endpoint create_repack_container kept for a one-line revert if FAL ever wants
        // FG stock ledgered in container units -- rework the qty math first if so.
    },
    setup: function (frm) {
        // Transfer rows: the source status may only be one the row's batch actually holds in
        // the source warehouse (FAL feedback #15). Other rows keep the plain status list.
        frm.set_query("inventory_status", "items", function (doc, cdt, cdn) {
            const row = locals[cdt][cdn];
            const held = (row._held_statuses || []);
            return (row.s_warehouse && row.t_warehouse && held.length)
                ? { filters: { name: ["in", held] } } : {};
        });
    }
});

// FAL feedback #15: on a transfer the inventory status follows the batch -- the source status
// is filled from what the batch holds in the source warehouse, and the target always equals
// the source (read-only). Status changes go through an Inventory Status Change. The server
// (inventory_status.enforce_system_statuses + guard_status_integrity) enforces the same rules.
function medo_fill_transfer_status(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    if (!(row.s_warehouse && row.t_warehouse && row.batch_no)) {
        if (row.s_warehouse && row.t_warehouse) frappe.model.set_value(cdt, cdn, "to_inventory_status", row.inventory_status || "");
        return;
    }
    frappe.call({
        method: "medo_compliance.controller.inventory_status.get_batch_statuses",
        args: { batch_no: row.batch_no, warehouse: row.s_warehouse },
        callback: (r) => {
            const held = (r.message || []).map((x) => x.status);
            row._held_statuses = held;
            let status = row.inventory_status;
            if (held.length === 1 || !held.includes(status)) status = held[0] || "";
            frappe.model.set_value(cdt, cdn, "inventory_status", status);
            frappe.model.set_value(cdt, cdn, "to_inventory_status", status);
            if (held.length > 1) {
                frappe.show_alert({
                    message: __("Batch {0} holds several statuses in {1}: {2}. Pick the source status for row {3}.",
                        [row.batch_no, row.s_warehouse, (r.message || []).map((x) => `${x.status} ${format_number(x.qty, null, 3)}`).join(", "), row.idx]),
                    indicator: "orange",
                }, 8);
            }
        },
    });
}

frappe.ui.form.on("Stock Entry Detail", {
    batch_no: medo_fill_transfer_status,
    s_warehouse: medo_fill_transfer_status,
    t_warehouse: medo_fill_transfer_status,
    inventory_status: function (frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (row.s_warehouse && row.t_warehouse && row.to_inventory_status !== row.inventory_status) {
            frappe.model.set_value(cdt, cdn, "to_inventory_status", row.inventory_status || "");
        }
    },
});
