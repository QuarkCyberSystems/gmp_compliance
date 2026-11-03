// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Inventory Status Change", {
    before_submit(frm) {
        frappe.validated = false;

        const d = new frappe.ui.Dialog({
            title: __("Enter Your Password"),
            fields: [
                {
                    label: "Password",
                    fieldname: "passcode",
                    fieldtype: "Password",
                    reqd: 1,
                },
            ],
            primary_action: function () {
                const data = d.get_values();
                frappe.call({
                    method: "medo_compliance.controller.batch.validate_password",
                    args: {
                        passcode: data.passcode,
                        dt: frm.doc.doctype,
                        dn: frm.doc.name
                    },
                    callback: function (r) {
                        if (r.message === "Success") {
                            d.hide();
                            frm.save('Submit');
                        } else {
                            frappe.msgprint(__("Incorrect password. Document not submitted."));
                        }
                    }
                });
            },
            primary_action_label: __("Ok"),
        });

        d.show();
    
    },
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
            frappe.call({
                method: "medo_compliance.medo_compliance.doctype.inventory_status_change.inventory_status_change.get_batch_details",
                args: {
                    "batch_no": cur_frm.doc.batch_no,
                },
                callback: function (r) {
                    if (r.message) {
                        frm.set_value(r.message);
                    }
                }
            });
        }
        else{
            frm.set_value("table_tixd", "");
            frm.set_value({
                order_quantity: 0,
                produced_received_qty: 0,
                actual_qty: 0,
                customer_name: "",
                customer_number: "",
                manufacturing_date: "",
                expiry_date: "",
                retesting_date: ""
            });
        }
	},
});
