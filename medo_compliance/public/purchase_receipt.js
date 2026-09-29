frappe.ui.form.on('Purchase Receipt Item', {
    custom_manufacturing_date(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (row.custom_manufacturing_date && row.custom_self_life) {
            let mfg_date = frappe.datetime.str_to_obj(row.custom_manufacturing_date);
            let expiry_date = frappe.datetime.add_days(mfg_date, row.custom_self_life);
            frappe.model.set_value(cdt, cdn, 'custom_expiry_date', frappe.datetime.obj_to_str(expiry_date));

        }
        if (row.custom_manufacturing_date && row.custom_retesting_period) {
            let mfg_date = frappe.datetime.str_to_obj(row.custom_manufacturing_date);
            let retesting_date = frappe.datetime.add_days(mfg_date, row.custom_retesting_period);
            frappe.model.set_value(cdt, cdn, 'custom_retesting_date', frappe.datetime.obj_to_str(retesting_date));

        }
    },
    custom_supplier_status: function (frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (!row.custom_supplier_status) {
            return;
        }
        frappe.call({
            method: "medo_compliance.controller.purchase_order.get_ssl_details",
            args: { "ssl_name": row.custom_supplier_status },
            callback: function(r) {
                if (!r.message) return;
                let ssl = r.message;
                frappe.model.set_value(cdt, cdn, "manufacturer", ssl.custom_manufacturer || "");
                frappe.model.set_value(cdt, cdn, "manufacturer_part_no", ssl.custom_external_article_number || "");
                frappe.model.set_value(cdt, cdn, "custom_supplier_article_name", ssl.custom_supplier_article_name || "");
            }
        });
    }
})

frappe.ui.form.on("Purchase Receipt", {
    refresh: function(frm) {
        frm.set_query("custom_supplier_status", "items", function(doc, cdt, cdn) {
            var row = locals[cdt][cdn];
            return {
                filters: {
                    "party": doc.supplier,
                    "based_on_value": row.item_code,
                    "custom_estatus_": "Approved",
                    "disabled": 0
                }
            };
        });

        // Restrict selectable items to those valid for the supplier — same rule as Purchase
        // Order: GMP items need an Approved Supplier Status for this supplier, non-GMP items
        // need the supplier on the item. Reuses the PO query so both stay in lockstep.
        if (frm.doc.supplier) {
            frm.set_query("item_code", "items", function() {
                return {
                    query: "medo_compliance.controller.purchase_order.get_items_for_supplier",
                    filters: {
                        "supplier": frm.doc.supplier
                    }
                };
            });
        }

        let batch_options = [""].concat(
            (frm.doc.items || []).map(r => r.batch_no).filter(Boolean)
        ).join("\n");
        frm.fields_dict.custom_received_containers.grid.update_docfield_property(
            "lot_no", "options", batch_options
        );

        // Print one label per received container, per lot, via the audited Label Tracker.
        // Shown on any submitted PR that has container rows; the server validates that
        // counts (number_of_containers) are actually filled and messages if not.
        const has_containers = (frm.doc.custom_received_containers || []).length > 0;
        if (frm.doc.docstatus === 1 && has_containers) {
            frm.add_custom_button(__('Print Container Labels'), function () {
                const do_print = (reason) => frappe.call({
                    method: 'medo_compliance.controller.purchase_receipt.print_container_labels',
                    args: { purchase_receipt: frm.doc.name, reprint_reason: reason || null },
                    callback: (res) => {
                        if (!res.message) return;
                        const total = (res.message.results || []).reduce((s, x) => s + (x.count || 0), 0);
                        frappe.show_alert({ message: __('{0} container label(s) recorded', [total]), indicator: 'green' });
                        // Open the rendered labels (from the ledger) for printing.
                        if (res.message.print_html) {
                            const w = window.open('', '_blank');
                            if (w) { w.document.write(res.message.print_html); w.document.close(); }
                            else { frappe.msgprint(__('Labels recorded. Please allow pop-ups to open the print view.')); }
                        }
                    }
                });
                frappe.call({
                    method: 'medo_compliance.controller.purchase_receipt.container_labels_already_printed',
                    args: { purchase_receipt: frm.doc.name },
                    callback: (r) => {
                        if (r.message) {
                            frappe.prompt(
                                [{ fieldtype: 'Small Text', fieldname: 'reason', label: __('Reprint Reason'), reqd: 1 }],
                                (v) => do_print(v.reason), __('Reprint Container Labels'), __('Reprint')
                            );
                        } else {
                            do_print(null);
                        }
                    }
                });
            });
        }
    }
});

frappe.ui.form.on("Received Container Detail", {
    lot_no: function(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (!row.lot_no) return;
        let match = (frm.doc.items || []).find(r => r.batch_no === row.lot_no);
        if (match) {
            frappe.model.set_value(cdt, cdn, "received_item_code", match.item_code);
            frappe.model.set_value(cdt, cdn, "received_item_name", match.item_name);
            frappe.model.set_value(cdt, cdn, "pr_item", match.name);
        }
    },
    number_of_containers: function(frm, cdt, cdn) {
        calculate_container_totals(frm);
    },
    container_quantity: function(frm, cdt, cdn) {
        calculate_container_totals(frm);
    },
    custom_received_containers_remove: function(frm) {
        calculate_container_totals(frm);
    }
});

function calculate_container_totals(frm) {
    let cum = 0;
    (frm.doc.custom_received_containers || []).forEach(row => {
        row.total_of_line = (row.number_of_containers || 0) * (row.container_quantity || 0);
        cum += row.total_of_line;
        row.cumulative_total = cum;
    });
    frm.refresh_field("custom_received_containers");
}
