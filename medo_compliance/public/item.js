frappe.ui.form.on("Item", {
	custom_category: function (frm) {
        // frappe.call({
        //     method: "medo_compliance.controller.batch.update_batch_workflow_state",
        //     args: {
        //         "item": cur_frm.doc.name,
        //         "category": cur_frm.doc.custom_category,
        //     },
        // });
        if (cur_frm.doc.custom_category == "Commercial"){
            frappe.call({
                method: "medo_compliance.controller.item.duplicate_item",
                args: {
                    "item": cur_frm.doc.name,
                },
                callback: function(r) {
                    if (r.message) {
                        let new_item_name = r.message;
                        frappe.call({
                            method: "medo_compliance.controller.item.create_supplier_specific_item",
                            args: {
                                "source_name": new_item_name,
                            },
                            callback: function(d) {
                                if (d.message) {
                                    let doc = frappe.model.sync(d.message)[0];
                                    frappe.set_route("Form", doc.doctype, doc.name);
                                }
                            }
                        });
                    }
                }
            });
        }
    }
});