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
        // Add by Batch: only batches holding stock -- in the Default Source Warehouse when set.
        frm.set_query("custom_add_by_batch", function (doc) {
            return {
                query: "medo_compliance.controller.stock_entry.search_batches_with_stock",
                filters: doc.from_warehouse ? { warehouse: doc.from_warehouse } : {},
            };
        });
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

// Batch-first entry (FAL request 15-10-2026): pick or scan a batch in "Add by Batch" and the
// item, source warehouse, movable qty and inventory status come from the batch's stock. One row
// per (warehouse, status) the batch holds; with a Default Source Warehouse only that warehouse.
frappe.ui.form.on("Stock Entry", {
    custom_add_by_batch(frm) {
        const batch_no = frm.doc.custom_add_by_batch;
        if (!batch_no) return;
        frappe.call({
            method: "medo_compliance.controller.stock_entry.get_batch_rows_for_entry",
            args: { batch_no, warehouse: frm.doc.from_warehouse || null },
            callback: (r) => {
                frm.set_value("custom_add_by_batch", "");
                const d = r.message || {};
                const rows = d.rows || [];
                if (!rows.length) {
                    frappe.msgprint(__("Batch {0} has no movable stock{1}.", [batch_no,
                        frm.doc.from_warehouse ? __(" in {0}", [frm.doc.from_warehouse]) : ""]));
                    return;
                }
                const add = (picked) => {
                    picked.forEach((x) => {
                        // replace an empty trailing row instead of leaving it behind
                        const blank = (frm.doc.items || []).find((it) => !it.item_code);
                        const row = blank || frm.add_child("items");
                        Object.assign(row, {
                            item_code: d.item_code, item_name: d.item_name,
                            uom: d.stock_uom, stock_uom: d.stock_uom, conversion_factor: 1,
                            qty: x.qty, transfer_qty: x.qty,
                            s_warehouse: x.warehouse, t_warehouse: frm.doc.to_warehouse || row.t_warehouse,
                            use_serial_batch_fields: 1, batch_no: batch_no, serial_and_batch_bundle: null,
                            inventory_status: x.status, to_inventory_status: frm.doc.to_warehouse ? x.status : null,
                        });
                    });
                    frm.refresh_field("items");
                    frappe.show_alert({ message: __("Added batch {0} ({1})", [batch_no, d.item_code]), indicator: "green" });
                };
                if (frm.doc.from_warehouse || new Set(rows.map((x) => x.warehouse)).size === 1) {
                    add(rows);
                    return;
                }
                // Batch sits in several warehouses: let the user choose which to move from.
                const dlg = new frappe.ui.Dialog({
                    title: __("Batch {0} — choose source", [batch_no]),
                    fields: [{ fieldtype: "MultiCheck", fieldname: "pick", label: __("Warehouse / status / qty"),
                        options: rows.map((x, i) => ({ label: `${x.warehouse} · ${x.status || __("Unclassified")} · ${format_number(x.qty, null, 3)} ${d.stock_uom}`, value: String(i) })) }],
                    primary_action_label: __("Add"),
                    primary_action: (v) => {
                        const picked = (v.pick || []).map((i) => rows[+i]);
                        if (!picked.length) return;
                        dlg.hide();
                        add(picked);
                    },
                });
                dlg.show();
            },
        });
    },
});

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
