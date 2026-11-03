function apply_raw_material_filter(frm) {
    frappe.call({
        method: "medo_compliance.controller.bom.get_item_group_items",
        callback: function(response) {
            if (response.message && response.message.length) {
                let allowed_item_groups = response.message.map(d => d.name);
                let filters = { "item_group": ['in', allowed_item_groups] };
                if (frm.doc.custom_category === "Commercial") {
                    filters["custom_category"] = ["!=", "R&D"];
                }
                frm.set_query("item_code", "items", function() {
                    return { filters: filters };
                });
            }
        }
    });
}

// Prompt for the user's password (GMP e-signature) and, on success, record a
// Signature Log entry for `activity`. Resolves when verified; rejects on cancel
// or wrong password. Same mechanism as before_workflow_action.
function verify_password_for_action(frm, activity) {
    return new Promise((resolve, reject) => {
        const dialog = new frappe.ui.Dialog({
            title: __("Enter Your Password"),
            fields: [
                { label: "Password", fieldname: "passcode", fieldtype: "Password", reqd: 1 },
            ],
            primary_action_label: __("Verify"),
            primary_action(values) {
                frappe.call({
                    method: "medo_compliance.controller.batch.validate_password1",
                    args: {
                        passcode: values.passcode,
                        dt: frm.doc.doctype,
                        dn: frm.doc.name,
                        actions: activity
                    },
                    callback(r) {
                        if (r.message === "Success") {
                            dialog.hide();
                            resolve();
                        } else {
                            frappe.msgprint(__("Incorrect password."));
                            dialog.hide();
                            reject();
                        }
                    }
                });
            }
        });
        dialog.show();
    });
}

frappe.ui.form.on('BOM', {
    before_workflow_action(frm){
        return new Promise((resolve, reject) => {
            const action = frm.selected_workflow_action;
            const dialog = new frappe.ui.Dialog({
                title: __("Enter Your Password"),
                fields: [
                    {
                        label: "Password",
                        fieldname: "passcode",
                        fieldtype: "Password",
                        reqd: 1,
                    },
                ],
                primary_action_label: __("Verify"),
                primary_action(values) {
                    frappe.call({
                        method: "medo_compliance.controller.batch.validate_password1",
                        args: {
                            passcode: values.passcode,
                            dt: frm.doc.doctype,
                            dn: frm.doc.name,
                            actions: action
                        },
                        callback(r) {
                            if (r.message === "Success") {
                                dialog.hide();
                                resolve();
                            } else {
                                frappe.msgprint("Incorrect password.");
                                dialog.hide();
                                reject();
                            }
                        }
                    });
                }
            });
            dialog.show();
            // Raise dialog above Frappe's workflow backdrop so it's clearly visible
            dialog.$wrapper.css('z-index', 2000);
            dialog.$wrapper.find('.modal-backdrop').css('z-index', 1999);
        });
    },
    refresh(frm) {
        // Show a clear banner when BOM is in Inactive workflow state
        if (!frm.is_new() && frm.doc.workflow_state === "Inactive") {
            frm.dashboard.clear_headline();
            frm.dashboard.set_headline_alert(
                __("This BOM is Inactive. Use the workflow 'Review' action to reactivate."),
                "red"
            );
        }

        // Disable form when BOM is Released - no edits allowed
        if (frm.doc.workflow_state === "Released") {
            frm.disable_form();
        }

        // Released BOMs are form-locked, so is_default can't be toggled directly.
        // Offer an explicit action to pick which Released BOM is the item's
        // default (e.g. among several batch sizes). See controller.bom.set_as_default.
        if (frm.doc.workflow_state === "Released" && !frm.doc.is_default) {
            frm.add_custom_button(__("Set as Default"), function () {
                verify_password_for_action(frm, __("Set as Default")).then(function () {
                    frappe.call({
                        method: "medo_compliance.controller.bom.set_as_default",
                        args: { bom: frm.doc.name },
                        freeze: true,
                        freeze_message: __("Setting as default BOM..."),
                        callback: function () {
                            frappe.show_alert({ message: __("This BOM is now the default."), indicator: "green" });
                            frm.reload_doc();
                        }
                    });
                });
            });
        }

        // Apply BOM product item group filter from Medo Settings
        frappe.call({
            method: "medo_compliance.controller.bom.get_item_group_items1",
            callback: function(response) {
                if (response.message && response.message.length) {
                    let allowed_item_groups = response.message.map(d => d.name);
                    frm.set_query("item", function(){
                        return {
                            filters: {
                                "item_group": ['in', allowed_item_groups],
                                "is_stock_item": 1
                            }
                        };
                    });
                }
            }
        });

        // Apply BOM raw material item group filter from Medo Settings
        apply_raw_material_filter(frm);

        // Prepared / Approved / Released signatures are stamped server-side on the
        // workflow transition (controller.bom.stamp_workflow_signatures).
    },
    item(frm) {
        apply_raw_material_filter(frm);
    },
    custom_category(frm) {
        apply_raw_material_filter(frm);
    },
    setup(frm) {
        if (frm.is_new()) {
            document.querySelector('div[data-fieldname="item"]').childNodes[1].childNodes[1].innerText = 'Product'
        }
    },

})

// Factorizing guard (mirrors controller.bom.validate_factorizing_rows): the flag is
// only meaningful on API lines (assay-adjusted on the Work Order) and on exactly ONE
// Excipient line (which absorbs the adjustment). Uncheck-and-alert here for instant
// feedback; the server hook re-validates authoritatively on save.
frappe.ui.form.on('BOM Item', {
    custom_factorizing(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.custom_factorizing) return;
        if (!row.item_code) {
            frappe.model.set_value(cdt, cdn, 'custom_factorizing', 0);
            frappe.show_alert({ message: __('Select an item before marking the line as Factorizing.'), indicator: 'orange' });
            return;
        }
        const flagged_codes = (frm.doc.items || [])
            .filter(d => d.custom_factorizing && d.item_code)
            .map(d => d.item_code);
        frappe.db.get_list('Item', {
            filters: { name: ['in', flagged_codes] },
            fields: ['name', 'item_group'],
            limit: 0,
        }).then(items => {
            const group_of = Object.fromEntries(items.map(i => [i.name, i.item_group]));
            const my_group = group_of[row.item_code];
            if (my_group !== 'API' && my_group !== 'Excipient') {
                frappe.model.set_value(cdt, cdn, 'custom_factorizing', 0);
                frappe.show_alert({
                    message: __('Factorizing can only be checked on API or Excipient lines ({0} is {1}).', [row.item_code, my_group]),
                    indicator: 'red',
                });
                return;
            }
            if (my_group === 'Excipient') {
                const other = (frm.doc.items || []).find(d =>
                    d.name !== row.name && d.custom_factorizing && group_of[d.item_code] === 'Excipient');
                if (other) {
                    frappe.model.set_value(cdt, cdn, 'custom_factorizing', 0);
                    frappe.show_alert({
                        message: __('Only one Excipient line can be Factorizing — {0} (row {1}) is already checked.', [other.item_code, other.idx]),
                        indicator: 'red',
                    });
                }
            }
        });
    }
});