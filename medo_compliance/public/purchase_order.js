frappe.ui.form.on("Purchase Order Item", {
	item_code: function (frm, cdt, cdn) {
        var row = locals[cdt][cdn];
        if (row.item_code && cur_frm.doc.supplier) {
            frappe.call({
                method: "medo_compliance.controller.purchase_order.to_check_item_category",
                args: {
                    "item_code": row.item_code,
                    "supplier": cur_frm.doc.supplier,
                },
            });
        } 
    }
});
