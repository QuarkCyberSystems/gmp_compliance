frappe.ui.form.on("Item", {
    refresh: function(frm){
        // Override ERPNext's stock_exists logic — keep has_serial_no always read-only
        frm.set_df_property("has_serial_no", "read_only", 1);

        frm.set_query("item_group", function () {
            return {
                filters: {
                    is_group : ["!=", 1],
                },
            };
        });
        if (cur_frm.doc.custom_category == "R&D" && cur_frm.doc.disabled == 0){
            frm.add_custom_button(__("Change R&D to Commercial"), function(){
                frm.set_value("custom_category", "Commercial")
            }).addClass("btn-primary")
        }
        if (cur_frm.doc.disabled == 1 && cur_frm.doc.custom_category == "Commercial"){
            frm.add_custom_button(__("Create Supplier Status"), function(){
                frappe.call({
                    method: "medo_compliance.controller.item.create_supplier_specific_item",
                    args: {
                        "source_name": cur_frm.doc.name
                    },
                    callback: function(d) {
                        if (d.message) {
                            let doc = frappe.model.sync(d.message)[0];
                            frappe.set_route("Form", doc.doctype, doc.name);
                        }
                    }
                });
            }).addClass("btn-primary")
        }
        if(cur_frm.doc.disabled == 1 && !frm.is_new()){
            frm.add_custom_button(__("Enable"), function(){
                frm.set_value("disabled", "0")
                frm.save();
            }).addClass("btn-primary")
        }
        if(cur_frm.doc.disabled == 0 && !frm.is_new()){
            frm.add_custom_button(__("Disable"), function(){
                frm.set_value("disabled", "1")
                frm.save();
            }).addClass("btn-primary")
        }
    },
	custom_category: function (frm) {
        if (cur_frm.doc.custom_category == "Commercial" && !frm.is_new()){
            frappe.call({
                method: "medo_compliance.controller.item.duplicate_item", // R&D to Commercial trigger  
                args: {
                    "item": cur_frm.doc.name,
                },
                callback: function(r) {
                    if (r.message) {
                        frappe.call({
                            method: "medo_compliance.controller.item.create_new_item", // Create new item with FAL naming rules and set the item as Commercial
                            args: {
                                "source_name": cur_frm.doc.name
                            },
                            callback: function(d) {
                                if (d.message) {
                                    let doc = frappe.model.sync(d.message)[0];
                                    frappe.set_route("Form", doc.doctype, doc.name);
                                }
                            }
                        });
                        // let new_item_name = r.message;
                        // frappe.call({
                        //     method: "medo_compliance.controller.item.create_supplier_specific_item",
                        //     args: {
                        //         "source_name": new_item_name,
                        //     },
                        //     callback: function(d) {
                        //         if (d.message) {
                        //             let doc = frappe.model.sync(d.message)[0];
                        //             frappe.set_route("Form", doc.doctype, doc.name);
                        //         }
                        //     }
                        // });
                    }
                }
            });
        }
    },
  
    item_group: function (frm) {
        if (!frm.is_new()) {
            frappe.call({
                method: "medo_compliance.controller.item.item_rename",
                args: {
                    "item": cur_frm.doc.name,
                    "custom_item_group_prefix": cur_frm.doc.custom_item_group_prefix,
                    "item_group": cur_frm.doc.item_group
                },
                callback: function(r) {
                    if (r.message) {
                        frappe.set_route("Form", "Item", r.message); 
                    }
                }
            })  
        }          
    }
});
// "Is RnD" used to default via `eval:doc.custom_category == 'R&D'`; v16 rejects eval defaults on
// Check fields, so mirror it here: on a new Item, the flag follows the category.
frappe.ui.form.on("Item", {
    custom_category(frm) {
        if (frm.is_new()) {
            frm.set_value("custom_is_rnd", frm.doc.custom_category === "R&D" ? 1 : 0);
        }
    },
});
