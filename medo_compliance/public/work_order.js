// Batch size rules from the Item master: equal Min/Max WO Qty = fixed batch size
// (qty locked to the BOM quantity), different values = range batch size (editable,
// validated server-side against the min/max).
function apply_batch_size_rules(frm) {
    if (!frm.doc.production_item || frm.doc.docstatus !== 0) return;
    // Batch-size type from the item's Item Group (Fixed => qty locked to BOM; Range => editable
    // within Min/Max WO Qty). Falls back to Min==Max inference server-side.
    frappe.call({
        method: "medo_compliance.controller.work_order.get_batch_size_rule",
        args: { item_code: frm.doc.production_item },
        callback: r => {
            const rule = r.message || {};
            frm.set_df_property("qty", "read_only", rule.type === "Fixed" ? 1 : 0);
            if (rule.type === "Range" && (rule.min_qty || rule.max_qty)) {
                frm.set_df_property("qty", "description",
                    __("Allowed range: {0} – {1}", [rule.min_qty || 0, rule.max_qty || "∞"]));
            } else {
                frm.set_df_property("qty", "description", "");
            }
        },
    });
}

function set_qty_from_bom(frm) {
    if (!frm.doc.bom_no || frm.doc.docstatus !== 0) return;
    // NOTE: ERPNext's standard qty handler calls frm.trigger("bom_no"), so this runs on
    // every qty edit too. Only force the BOM qty for FIXED items (locked) or as an initial
    // default when qty is empty — never overwrite a Range item's user-entered qty.
    frappe.call({
        method: "medo_compliance.controller.work_order.get_batch_size_rule",
        args: { item_code: frm.doc.production_item },
        callback: r => {
            const rule = r.message || {};
            if (rule.type !== "Fixed" && flt(frm.doc.qty)) return;  // keep user's Range qty
            frappe.db.get_value("BOM", frm.doc.bom_no, "quantity").then(b => {
                if (b.message && b.message.quantity) frm.set_value("qty", b.message.quantity);
            });
        },
    });
}

// Spec (Required Items sub-tab):
//  - NON-factorizing, SINGLE row: quantity is frozen (required_qty read-only); batch optional.
//    The server reverts any qty edit as the authoritative guard.
//  - NON-factorizing, SPLIT across >1 batch row: quantity is editable (the operator sets the
//    per-lot split) and each line's batch is MANDATORY. The server checks the lines add up to
//    the BOM total (enforce_non_factorizing_required_items).
//  - Factorizing materials: a batch is MANDATORY (so the assay-adjusted qty can be computed);
//    required_qty stays editable and is recomputed from the batch assay on pick / on save.
// mandatory_depends_on on the grid field is client-only, so the hard block lives server-side;
// this just gives the operator the red asterisk / editable cell up front.
function lock_non_factorizing_rows(frm) {
    if (!frm.doc.bom_no || frm.doc.docstatus !== 0) return;
    frappe.call({
        method: "medo_compliance.controller.work_order.get_factorizing_items",
        args: { bom_no: frm.doc.bom_no },
        callback: r => {
            const fact = new Set(r.message || []);
            const grid = frm.fields_dict.required_items && frm.fields_dict.required_items.grid;
            if (!grid) return;
            // Count rows per item so a non-factorizing material split across several batch
            // rows unlocks its qty (the operator sets the split; the server checks the sum).
            const counts = {};
            (frm.doc.required_items || []).forEach(it => {
                counts[it.item_code] = (counts[it.item_code] || 0) + 1;
            });
            (grid.grid_rows || []).forEach(gr => {
                if (!gr || !gr.doc) return;
                const isFact = fact.has(gr.doc.item_code);
                const isSplit = (counts[gr.doc.item_code] || 0) > 1;
                // Show the BOM's Factorizing flag in the row straight away. Assigned on the row
                // doc rather than through frappe.model.set_value on purpose: merely opening a
                // Work Order must not mark it dirty. The server re-stamps it on save.
                const flag = isFact ? 1 : 0;
                if (gr.doc.custom_factorizing !== flag) {
                    gr.doc.custom_factorizing = flag;
                    if (gr.refresh) gr.refresh();
                }
                // Editable qty for factorizing (assay-driven) OR a non-factorizing split line.
                if (gr.toggle_editable) gr.toggle_editable("required_qty", isFact || isSplit);
                // Batch mandatory for factorizing rows and for every split line.
                if (gr.toggle_reqd) gr.toggle_reqd("custom_batch", isFact || isSplit);
            });
        },
    });
}

// "Add Batch Row" grid affordance: split a selected material into another batch/lot line.
// For a non-factorizing material the BOM total is FIXED, so the new line is seeded with the
// remaining unallocated qty (total - already split); for a factorizing material the new line
// starts blank (its qty is assay-derived once a batch is chosen). The server enforces that a
// non-factorizing split totals the BOM qty and that every split line carries a batch.
function setup_add_batch_row(frm) {
    if (frm.doc.docstatus !== 0) return;
    const grid = frm.fields_dict.required_items && frm.fields_dict.required_items.grid;
    if (!grid || !grid.add_custom_button) return;
    grid.add_custom_button(__('Add Batch Row'), () => {
        const selected = grid.get_selected_children ? grid.get_selected_children() : [];
        if (!selected || !selected.length) {
            frappe.msgprint(__('Tick a material row first, then click Add Batch Row to source it from another batch.'));
            return;
        }
        selected.forEach(src => {
            const total = flt(src.custom_bom_original_qty) || flt(src.required_qty);
            const allocated = (frm.doc.required_items || [])
                .filter(r => r.item_code === src.item_code)
                .reduce((s, r) => s + flt(r.required_qty), 0);
            const remaining = Math.max(0, total - allocated);
            frm.add_child('required_items', {
                item_code: src.item_code,
                item_name: src.item_name,
                source_warehouse: src.source_warehouse,
                required_qty: remaining,
                custom_bom_original_qty: total,
                stock_uom: src.stock_uom,
            });
        });
        frm.refresh_field('required_items');
        lock_non_factorizing_rows(frm);
        frappe.show_alert({ message: __('Batch line added — set the quantities so the lots add up to the required qty, and pick a batch on each line.'), indicator: 'blue' });
    });
}

// WO-Release labels: pre-printed at Released. Count defaults to the BOM container count
// (8 for samples), editable; intermediate labels carry a production stage; last label is the
// rest container; QR = batch. All printed through the audited Label Tracker gateway.
function open_wo_label_dialog(frm, label_type) {
    frappe.call({
        method: 'medo_compliance.controller.work_order.get_wo_label_defaults',
        args: { work_order: frm.doc.name },
        callback: (r) => {
            const d = r.message || {};
            const default_count = label_type === 'Sample' ? (d.sample_default || 8) : (d.default_containers || 1);
            // Reprint control is per stage for intermediate labels (printing KERNEN after
            // MENGSEL is a new set, not a reprint), so fetch the stages already printed.
            const is_intermediate = label_type === 'Intermediate';
            frappe.call({
                method: is_intermediate
                    ? 'medo_compliance.controller.label_tracker.active_label_stages'
                    : 'medo_compliance.controller.label_tracker.has_active_labels',
                args: { reference_doctype: 'Work Order', reference_name: frm.doc.name, label_type: label_type, batch: d.batch },
                callback: (rr) => {
                    const printed_stages = is_intermediate ? ((rr && rr.message) || []) : [];
                    const is_reprint = !is_intermediate && !!(rr && rr.message);
                    const fields = [
                        { fieldtype: 'Int', fieldname: 'count', label: __('Number of containers'), default: default_count, reqd: 1 }
                    ];
                    if (label_type === 'Intermediate') {
                        // Production stage: the controlled Medo Settings vocabulary (MENGSEL VOOR
                        // TABLETTEREN, KERNEN, …), NOT scoped to the BOM/WO operations — the operator
                        // picks any stage. Falls back to a free-text field if none are configured.
                        const stages = d.production_stages || [];
                        fields.push(stages.length ? {
                            fieldtype: 'Select', fieldname: 'production_stage', label: __('Production Stage'),
                            options: [''].concat(stages).join('\n'),
                            default: stages.length === 1 ? stages[0] : undefined
                        } : {
                            fieldtype: 'Data', fieldname: 'production_stage', label: __('Production Stage')
                        });
                    }
                    if (is_reprint) {
                        fields.push({ fieldtype: 'Small Text', fieldname: 'reprint_reason', label: __('Reprint Reason (already printed)'), reqd: 1 });
                    } else if (printed_stages.length) {
                        // Shown (and required) only when the picked stage already has labels.
                        const cond = 'eval:' + JSON.stringify(printed_stages) + '.includes(doc.production_stage)';
                        fields.push({
                            fieldtype: 'Small Text', fieldname: 'reprint_reason',
                            label: __('Reprint Reason (this stage is already printed)'),
                            depends_on: cond, mandatory_depends_on: cond,
                        });
                    }
                    const dlg = new frappe.ui.Dialog({
                        title: __('Print {0} Labels', [label_type]),
                        fields: fields,
                        primary_action_label: __('Print'),
                        primary_action: (v) => {
                            dlg.hide();
                            frappe.call({
                                method: 'medo_compliance.controller.work_order.print_wo_labels',
                                args: {
                                    work_order: frm.doc.name, label_type: label_type, count: v.count,
                                    production_stage: v.production_stage || null, reprint_reason: v.reprint_reason || null
                                },
                                callback: (res) => {
                                    const m = res.message || {};
                                    frappe.show_alert({ message: __('{0} {1} label(s) recorded', [(m.labels || []).length, label_type]), indicator: 'green' });
                                    if (m.print_html) {
                                        const w = window.open('', '_blank');
                                        if (w) { w.document.write(m.print_html); w.document.close(); }
                                        else { frappe.msgprint(__('Labels recorded. Allow pop-ups to open the print view.')); }
                                    }
                                }
                            });
                        }
                    });
                    dlg.show();
                }
            });
        }
    });
}

// Gate ERPNext's native production buttons to the real dispensing state — they otherwise appear at
// the wrong times because ERPNext keys them off transferred_qty (bumped only when a material is
// weighed) and operation.status, not the pick / stage / move progress of this flow.
//   Start           -> hidden always (bulk-transfers materials to WIP, bypassing the weighing station)
//   Create Job Card -> hidden once a Job Card exists for the WO
//   Create Pick List-> hidden once a Pick List exists for the WO
//   Finish          -> hidden ALWAYS: the native dialog scales raw-material consumption down with the
//                      entered qty. Replaced by "Declare Produced Qty" (create_final_manufacture_entry),
//                      which consumes ALL dispensed material and books the shortfall as process loss.
function gate_native_buttons(frm) {
    if (frm.doc.docstatus !== 1) return;
    frm.remove_custom_button(__('Start'));   // no-flicker path when this refresh runs after ERPNext's
    frm.remove_custom_button(__('Finish'));
    frappe.call({
        method: 'medo_compliance.controller.dispensing.wo_button_state',
        args: { work_order: frm.doc.name },
        callback: (r) => {
            const s = r.message || {};
            frm.remove_custom_button(__('Start'));
            frm.remove_custom_button(__('Finish'));
            if (s.has_job_card) frm.remove_custom_button(__('Create Job Card'));
            if (s.has_pick_list) frm.remove_custom_button(__('Create Pick List'));
            if (s.all_dispensed && !['Completed', 'Stopped', 'Closed'].includes(frm.doc.status)) {
                frm.add_custom_button(__('Declare Produced Qty (Finish)'),
                    () => open_declare_produced_dialog(frm)).addClass('btn-primary');
            }
        },
    });
}

// The final manufacture step: operator declares the actually produced qty; raw-material
// consumption stays at the full dispensed quantities (yield shortfall = process loss).
function open_declare_produced_dialog(frm) {
    const remaining = flt(frm.doc.qty) - flt(frm.doc.produced_qty) - flt(frm.doc.process_loss_qty);
    const d = new frappe.ui.Dialog({
        title: __('Declare Produced Qty'),
        fields: [{
            fieldname: 'produced_qty',
            fieldtype: 'Float',
            label: __('Actually produced qty ({0})', [frm.doc.stock_uom || '']),
            reqd: 1,
            default: remaining,
            description: __('Raw materials are consumed at their full dispensed quantities. Any shortfall vs {0} is recorded as process loss and the Work Order completes.', [format_number(remaining, null, 3)]),
        }],
        primary_action_label: __('Create Manufacture Entry'),
        primary_action(values) {
            d.hide();
            frappe.call({
                method: 'medo_compliance.controller.dispensing.create_final_manufacture_entry',
                args: { work_order: frm.doc.name, produced_qty: values.produced_qty },
                freeze: true,
                callback: (r) => {
                    if (r.message) frappe.set_route('Form', 'Stock Entry', r.message);
                },
            });
        },
    });
    d.show();
}

frappe.ui.form.on('Work Order', {
    refresh(frm) {
        apply_batch_size_rules(frm);
        lock_non_factorizing_rows(frm);
        setup_add_batch_row(frm);
        gate_native_buttons(frm);

        // Print / reprint the WO's labels from Released ONWARD (Released / In Process / Completed),
        // once the batch exists — kept available past Released so reprints stay possible during
        // production (the workflow now auto-advances off Released once dispensing starts).
        if (frm.doc.docstatus === 1 && ['Released', 'In Process', 'Completed'].includes(frm.doc.workflow_state) && frm.doc.custom_assigned_batch) {
            ['Intermediate', 'Shipping', 'Sample'].forEach(lt => {
                frm.add_custom_button(__('{0} Labels', [lt]), () => open_wo_label_dialog(frm, lt), __('Print Labels'));
            });
        }

        // Weighing / dispensing report (per Work Order) — assembled from the weighing Stock Entries
        // (the flow skips Job Cards), showing required vs dispensed per material, each batch, and the
        // session start/end/operator. Available once dispensing has begun (Released onward).
        if (frm.doc.docstatus === 1 && ['Released', 'In Process', 'Completed'].includes(frm.doc.workflow_state)) {
            frm.add_custom_button(__('Weighing Report'), () => {
                const url = `/printview?doctype=${encodeURIComponent('Work Order')}&name=${encodeURIComponent(frm.doc.name)}`
                    + `&format=${encodeURIComponent('Weighing Report')}&trigger_print=1`;
                window.open(url, '_blank');
            }, __('Print'));
        }
        // BOMs here stay at docstatus 0; allow selecting active 'Released' BOMs
        frm.set_query("bom_no", function() {
            return {
                query: "medo_compliance.controller.work_order.released_bom_query",
                filters: frm.doc.production_item ? { item: frm.doc.production_item } : {}
            };
        });

        frappe.call({
            method: "medo_compliance.controller.bom.get_item_group_items1",
            callback: function(response) {
                let allowed_item_groups = response.message.map(d => d.name);
                frm.set_query("production_item", function(){
                    return {
                        filters: {
                            "item_group": ['in', allowed_item_groups],
                            "is_stock_item":1
                        }
                    };
                });
            }
        });
        if(cur_frm.doc.bom_no){
            frm.fields_dict['required_items'].grid.get_field('custom_batch').get_query = function(doc, cdt, cdn) {
                let row = locals[cdt][cdn];
                // Only batches with enough usable (Released / Conditional Released) stock to
                // cover this row's required qty, in its source warehouse, ordered FEFO. The
                // required_qty threshold falls back to the BOM-original qty before factorizing
                // has recomputed it. See released_batch_query.
                return {
					query: "medo_compliance.controller.work_order.released_batch_query",
					filters: {
						"item_code": row.item_code,
						"warehouse": row.source_warehouse,
						"required_qty": flt(row.required_qty) || flt(row.custom_bom_original_qty),
					},
				};
            };
        }
        if (cur_frm.doc.required_items && cur_frm.doc.required_items.length > 0) {
            cur_frm.doc.required_items.forEach(item => {
                if (!item.custom_bom_original_qty || item.custom_bom_original_qty === 0) {
                    item.custom_bom_original_qty = item.required_qty;
                }
            });
            frm.refresh_field('required_items');
        }
        // Dispensing is now performed at the weighing station (Job Card -> "Start Weighing"),
        // which posts the standard "Material Transfer for Manufacture" Stock Entry on
        // completion. The old "Create Dispensing Entry" button is therefore retired.
    },
    // custom_release_date is stamped server-side in CustomWorkOrder.before_submit -- the
    // workflow "Release" action submits via apply_workflow, which never runs form scripts.
    // Re-evaluate the per-item lock whenever a required line is removed: dropping a split
    // material back to a single row re-freezes its qty to the BOM total.
    required_items_remove(frm){
        lock_non_factorizing_rows(frm);
    },
    production_item(frm){
        apply_batch_size_rules(frm);
    },
    bom_no(frm){
        set_qty_from_bom(frm);
        lock_non_factorizing_rows(frm);
        if(cur_frm.doc.bom_no){
            frm.fields_dict['required_items'].grid.get_field('custom_batch').get_query = function(doc, cdt, cdn) {
                let row = locals[cdt][cdn];
                // Only batches with enough usable (Released / Conditional Released) stock to
                // cover this row's required qty, in its source warehouse, ordered FEFO. The
                // required_qty threshold falls back to the BOM-original qty before factorizing
                // has recomputed it. See released_batch_query.
                return {
					query: "medo_compliance.controller.work_order.released_batch_query",
					filters: {
						"item_code": row.item_code,
						"warehouse": row.source_warehouse,
						"required_qty": flt(row.required_qty) || flt(row.custom_bom_original_qty),
					},
				};
            };
        }
        if (cur_frm.doc.required_items && cur_frm.doc.required_items.length > 0) {
            cur_frm.doc.required_items.forEach(item => {
                if (!item.custom_bom_original_qty || item.custom_bom_original_qty === 0) {
                    item.custom_bom_original_qty = item.required_qty;
                }
            });
            frm.refresh_field('required_items');
        }

    }
})

frappe.ui.form.on('Work Order Item', {
    // A hand-added duplicate row (standard grid "Add Row" + same item) must unlock its qty for
    // the split, and carry the BOM total so the sum check has a reference. Seed the recorded
    // total from a sibling row of the same item, then re-evaluate the per-item lock.
    item_code(frm, cdt, cdn){
        const row = locals[cdt][cdn];
        if (!row || !row.item_code) return;
        if (!flt(row.custom_bom_original_qty)) {
            const sib = (frm.doc.required_items || []).find(
                r => r.item_code === row.item_code && r.name !== cdn && flt(r.custom_bom_original_qty));
            if (sib) frappe.model.set_value(cdt, cdn, "custom_bom_original_qty", sib.custom_bom_original_qty);
        }
        lock_non_factorizing_rows(frm);
    },
    custom_batch(frm, cdt, cdn){
        let row = locals[cdt][cdn];
        if(!row.custom_batch){
            frappe.model.set_value(cdt, cdn, "custom_released_qty_from_inventory_status_change", 0);
            return;
        }
        // Released (usable) qty for the picked batch in this row's source warehouse.
        frappe.call({
            method: "medo_compliance.override_files.work_order.get_released_qty",
            args: { "batch_no": row.custom_batch, "warehouse": row.source_warehouse },
            callback: function (r) {
                frappe.model.set_value(cdt, cdn, "custom_released_qty_from_inventory_status_change", r.message || 0);
            },
        });
        // Immediate feedback: recompute the assay-adjusted required_qty for a factorizing API
        // row only (its required_qty cell is editable; non-factorizing rows stay frozen). This
        // mirrors the server formula in CustomWorkOrder.validate; the server re-derives on save
        // and also compensates the excipient rows, so this is feedback-only.
        const grid = frm.fields_dict.required_items && frm.fields_dict.required_items.grid;
        const gr = grid && (grid.grid_rows || []).find(g => g.doc && g.doc.name === cdn);
        const fld = gr && gr.get_field && gr.get_field("required_qty");
        if (!fld || fld.df.read_only) return;  // non-factorizing rows keep their frozen BOM qty
        frappe.db.get_value("Batch", row.custom_batch, "custom_assay_percentage").then(b => {
            const assay = flt(b.message && b.message.custom_assay_percentage);
            if (!assay) return;  // release is blocked server-side on missing assay; nothing to do here
            frappe.db.get_value("Item", row.item_code, "item_group").then(it => {
                if (!it.message || it.message.item_group !== "API") return;  // excipient is derived on save
                const orig = flt(row.custom_bom_original_qty) || flt(row.required_qty);
                if (orig) frappe.model.set_value(cdt, cdn, "required_qty", (orig * 100) / assay);
            });
        });
    }
})
// custom_released_qty_from_inventory_status_change