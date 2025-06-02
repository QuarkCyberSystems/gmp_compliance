frappe.ui.form.on('Batch', {
    onload(frm) {
        frm.is_password_validated = false;
    },
    make_dashboard: frm => {
    if (frm.is_new()) return;
    frm.dashboard.clear();
    frappe.call({
      method: 'medo_compliance.api.get_batch_status_balances',
      args: { batch_no: frm.doc.name },
      callback: r => {
        if (!r.message) return;
        const section = frm.dashboard.add_section('', __('Status Balances'));
        r.message.forEach(d => {
          if (d.qty > 0) {
            $(`
              <div class="row mb-2">
                <div class="col-sm-3 small pt-1">${d.warehouse}</div>
                <div class="col-sm-2 small text-right pt-1">${d.qty}</div>
                <div class="col-sm-2 small text-right pt-1">${d.uom}</div>
                <div class="col-sm-2 small text-center pt-1">${d.status}</div>
              </div>
            `).appendTo(section);
          }
        });
        frm.dashboard.show();
      }
    });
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
                        "dt": cur_frm.doc.doctype,
                        "dn": cur_frm.doc.name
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
