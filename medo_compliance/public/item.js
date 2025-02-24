frappe.ui.form.on("Item", {
	custom_category: function (frm) {
        // frappe.call({
        //     method: "medo_compliance.controller.bom.update_bom_workflow_state",
        //     args: {
        //         "item": cur_frm.doc.name,
        //         "category": cur_frm.doc.custom_category,
        //     },
        // });
        frappe.call({
            method: "medo_compliance.controller.batch.update_batch_workflow_state",
            args: {
                "item": cur_frm.doc.name,
                "category": cur_frm.doc.custom_category,
            },
        });
    }
});