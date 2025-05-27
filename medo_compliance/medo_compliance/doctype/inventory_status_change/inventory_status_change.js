// Copyright (c) 2025, Quark Cyber Systems FZC and contributors
// For license information, please see license.txt

frappe.ui.form.on("Inventory Status Change", {
    onload(frm) {
        frm.is_password_validated = false;
    },
    validate(frm) {
        if (!frm.is_new()) {
            return;
        }

        if (frm.is_password_validated) {
            frm.is_password_validated = false;
            return;
        }

        frappe.validated = false;

        var d = new frappe.ui.Dialog({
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
                var data = d.get_values();
                frappe.call({
                    method: "medo_compliance.controller.batch.validate_password",
                    args: {
                        "passcode": data.passcode,
                    },
                    callback: function (r) {
                        if (r.message === "Success") {
                            frm.is_password_validated = true;
                            frappe.validated = true;
                            d.hide();
                            frm.save();
                        } else {
                            frappe.msgprint(__("Incorrect password. Document not saved."));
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
        }
        else{
            frm.set_value("table_tixd", "");
        }
	},
});
