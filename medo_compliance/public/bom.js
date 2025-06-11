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
        });
    },
    refresh(frm) {
        frappe.call({
            method: "medo_compliance.controller.bom.get_item_group_items1",
            callback: function(response) {
                let allowed_item_groups = response.message.map(d => d.name);
                frm.set_query("item", function(){
                    return {
                        filters: {
                            "item_group": ['in', allowed_item_groups],
                            "is_stock_item":1
                        }
                    };
                });
            }
        });
        if(cur_frm.doc.workflow_state == "Released" && !cur_frm.doc.custom_released_user){
            frappe.db.set_value("BOM", cur_frm.doc.name, "custom_released_user", frappe.session.user)
            frm.refresh_field('custom_released_user');
        }
        if(cur_frm.doc.workflow_state == "Released" && !cur_frm.doc.custom_released_datetime){
            frappe.db.set_value("BOM", cur_frm.doc.name, "custom_released_datetime", frappe.datetime.now_datetime())
            frm.refresh_field('custom_released_datetime');
        }
        // if(cur_frm.doc.workflow_state == "Pending RA Review" || cur_frm.doc.workflow_state == "Approved" || cur_frm.doc.workflow_state == "Rejected" || cur_frm.doc.workflow_state == "Released" || cur_frm.doc.workflow_state == "Inactive"){
        //     frappe.validated = false;

        //     const d = new frappe.ui.Dialog({
        //         title: __("Enter Your Password"),
        //         fields: [
        //             {
        //                 label: "Password",
        //                 fieldname: "passcode",
        //                 fieldtype: "Password",
        //                 reqd: 1,
        //             },
        //         ],
        //         primary_action: function () {
        //             const data = d.get_values();
        //             frappe.call({
        //                 method: "medo_compliance.controller.batch.validate_password",
        //                 args: {
        //                     passcode: data.passcode,
        //                     dt: frm.doc.doctype,
        //                     dn: frm.doc.name
        //                 },
        //                 callback: function (r) {
        //                     if (r.message === "Success") {
        //                         d.hide();
        //                         // frm.save('Submit');
        //                     } else {
        //                         frappe.msgprint(__("Incorrect password. Document not submitted."));
        //                     }
        //                 }
        //             });
        //         },
        //         primary_action_label: __("Ok"),
        //     });

        //     d.show();
        // }

        
        if (frm.doc.item) {
            frappe.db.get_value("Item", frm.doc.item, "custom_category")
            .then(r => {
                if (r && r.message.custom_category) {
                    if(r.message.custom_category == "Commercial"){
                        frappe.call({
                            method: "medo_compliance.controller.bom.get_item_group_items",
                            callback: function(response) {
                                let allowed_item_groups = response.message.map(d => d.name);

                                frm.set_query("item_code", "items", function() {
                                    return {
                                        filters: {
                                            "item_group": ['in', allowed_item_groups],
                                            "custom_category": ["!=", "R&D"]
                                        }
                                    };
                                });
                            }
                        });
                    }
                    if(r.message.custom_category == "R&D"){
                        frappe.call({
                            method: "medo_compliance.controller.bom.get_item_group_items",
                            callback: function(response) {
                                let allowed_item_groups = response.message.map(d => d.name);

                                frm.set_query("item_code", "items", function() {
                                    return {
                                        filters: {
                                            "item_group": ['in', allowed_item_groups],
                                        }
                                    };
                                });
                            }
                        });
                    } 
                }
            });
        }
    },
    validate(frm){
        console.log(cur_frm.doc.workflow_state)
        if(frm.is_new){
            frm.set_value("custom_prepared_user", frappe.session.user)
            frm.set_value("custom_prepared__datetime", frappe.datetime.now_datetime())
        }
    },
    item(frm) {
        if (frm.doc.item) {
            frappe.db.get_value("Item", frm.doc.item, "custom_category")
            .then(r => {
                if (r && r.message.custom_category) {
                    if(r.message.custom_category == "Commercial"){
                        frappe.call({
                            method: "medo_compliance.controller.bom.get_item_group_items",
                            callback: function(response) {
                                let allowed_item_groups = response.message.map(d => d.name);

                                frm.set_query("item_code", "items", function() {
                                    return {
                                        filters: {
                                            "item_group": ['in', allowed_item_groups],
                                            "custom_category": ["!=", "R&D"]
                                        }
                                    };
                                });
                            }
                        });
                    }
                    if(r.message.custom_category == "R&D"){
                        frappe.call({
                            method: "medo_compliance.controller.bom.get_item_group_items",
                            callback: function(response) {
                                let allowed_item_groups = response.message.map(d => d.name);

                                frm.set_query("item_code", "items", function() {
                                    return {
                                        filters: {
                                            "item_group": ['in', allowed_item_groups],
                                        }
                                    };
                                });
                            }
                        });
                    }
                }
            });
        }
    },
	setup(frm) {
        if (frm.is_new()) {
            document.querySelector('div[data-fieldname="item"]').childNodes[1].childNodes[1].innerText = 'Product'
		}
	},
    
})