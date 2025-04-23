frappe.ui.form.on("Stock Entry", {
	refresh: function (frm, cdt, cdn) {
        if(cur_frm.doc.docstatus == 1 && cur_frm.doc.stock_entry_type == "Manufacture"){
            frm.add_custom_button(__("Create Repack"), () => {
                frappe.call({
                    method: "medo_compliance.controller.stock_entry.create_repack_container",
                    args: {
                        "name": cur_frm.doc.name,
                    },
                    callback: function(r) {
                        if (r.message) {
                            // let doc = frappe.model.sync(d.message)[0];
                            frappe.set_route("Form", "Stock Entry", r.message);
                        }
                    }
                });
			});
        }
    }
});