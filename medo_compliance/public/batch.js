frappe.ui.form.on('Batch', {
    onload(frm) {
        frm.is_password_validated = false;
    },
    custom_status(frm) {
        if (cur_frm.doc.custom_status == "Rejected") {
            frm.set_value("disabled", 1);
        } else {
            frm.set_value("disabled", 0);
        }
    },
    validate(frm) {
        if (frm.is_new()) {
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
    }
});
