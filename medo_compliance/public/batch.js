frappe.ui.form.on('Batch', {
    onload(frm) {
        frm.is_password_validated = false;
    },
    // make_dashboard is already triggered by ERPNext's standard batch.js refresh;
    // do NOT trigger it again here or every dashboard section renders twice.
    make_dashboard: frm => {
    if (frm.is_new()) return;
    const STATUS_COLOR = {
        'Released': 'green', 'Quarantine': 'orange', 'Blocked': 'red',
        'Rejected': 'red', 'Conditional Released': 'blue', 'Unclassified': 'gray',
    };
    frappe.call({
      method: 'medo_compliance.api.get_batch_status_balances',
      args: { batch_no: frm.doc.name },
      callback: r => {
        const data = (r.message || []).filter(d => Math.abs(d.qty) > 0.0001);
        if (!data.length) return;  // non-GMP / no stock -> no section
        const section = frm.dashboard.add_section('', __('Inventory Status Balances'));
        // Equivalent in the item's alternate UOM (e.g. Kg -> THO), from the factor stamped on the batch.
        const eq_uom = frm.doc.custom_equivalent_uom, eq_factor = flt(frm.doc.custom_equivalent_factor);
        const show_eq = !!(eq_uom && eq_factor);
        $(`<div class="row text-muted" style="font-size:11px;font-weight:600;border-bottom:1px solid var(--border-color);padding-bottom:4px;margin-bottom:4px;">
             <div class="col-sm-${show_eq ? 3 : 4}">${__('Warehouse')}</div>
             <div class="col-sm-3">${__('Status')}</div>
             <div class="col-sm-2 text-right">${__('Qty')}</div>
             <div class="col-sm-${show_eq ? 1 : 3}">${__('UoM')}</div>
             ${show_eq ? `<div class="col-sm-3 text-right">${__('Equivalent')}</div>` : ''}
           </div>`).appendTo(section);
        data.forEach(d => {
            const color = STATUS_COLOR[d.status] || 'gray';
            $(`<div class="row" style="font-size:12px;padding:2px 0;">
                 <div class="col-sm-${show_eq ? 3 : 4}">${frappe.utils.escape_html(d.warehouse || '')}</div>
                 <div class="col-sm-3"><span class="indicator-pill ${color}">${frappe.utils.escape_html(d.status)}</span></div>
                 <div class="col-sm-2 text-right">${format_number(d.qty)}</div>
                 <div class="col-sm-${show_eq ? 1 : 3}">${frappe.utils.escape_html(d.uom || '')}</div>
                 ${show_eq ? `<div class="col-sm-3 text-right">${format_number(d.qty * eq_factor, null, 2)} ${frappe.utils.escape_html(eq_uom)}</div>` : ''}
               </div>`).appendTo(section);
        });
        frm.dashboard.show();
      }
    });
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
