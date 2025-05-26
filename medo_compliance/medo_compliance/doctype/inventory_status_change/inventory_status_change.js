// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Inventory Status Change", {
	batch_no(frm) {
        if(cur_frm.doc.batch_no){
            frappe.call({
                method: "medo_compliance.medo_compliance.doctype.inventory_status_change.inventory_status_change.get_table",
                args: {
                    "batch_no": cur_frm.doc.batch_no,
                },
                callback: function (r) {
                    if (r.message) {
                        frm.set_value("table_tixd", r.message);
                    }
                }
            });
        }
        else{
            frm.set_value("table_tixd", "");
        }
	},
});
