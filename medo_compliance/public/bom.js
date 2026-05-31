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

        // Auto-populate Approved user/datetime when RA approves (state moves to Pending QP Review)
        if(cur_frm.doc.workflow_state == "Pending QP Review" && !cur_frm.doc.custom_approved_user){
            frappe.db.set_value("BOM", cur_frm.doc.name, "custom_approved_user", frappe.session.user);
            frappe.db.set_value("BOM", cur_frm.doc.name, "custom_approved_datetime", frappe.datetime.now_datetime());
            frm.refresh_field('custom_approved_user');
            frm.refresh_field('custom_approved_datetime');
        }

        if(cur_frm.doc.workflow_state == "Released" && !cur_frm.doc.custom_released_user){
            frappe.db.set_value("BOM", cur_frm.doc.name, "custom_released_user", frappe.session.user)
            frm.refresh_field('custom_released_user');
        }
        if(cur_frm.doc.workflow_state == "Released" && !cur_frm.doc.custom_released_datetime){
            frappe.db.set_value("BOM", cur_frm.doc.name, "custom_released_datetime", frappe.datetime.now_datetime())
            frm.refresh_field('custom_released_datetime');
        }
    },
    validate(frm){
        if(frm.is_new){
            frm.set_value("custom_prepared_user", frappe.session.user)
            frm.set_value("custom_prepared__datetime", frappe.datetime.now_datetime())
        }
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