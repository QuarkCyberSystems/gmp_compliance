frappe.ui.form.on('Purchase Receipt Item', {
    custom_manufacturing_date(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (row.custom_manufacturing_date && row.custom_self_life) {
            let mfg_date = frappe.datetime.str_to_obj(row.custom_manufacturing_date);
            let expiry_date = frappe.datetime.add_days(mfg_date, row.custom_self_life);
            frappe.model.set_value(cdt, cdn, 'custom_expiry_date', frappe.datetime.obj_to_str(expiry_date));

        }
        if (row.custom_manufacturing_date && row.custom_retesting_period) {
            let mfg_date = frappe.datetime.str_to_obj(row.custom_manufacturing_date);
            let retesting_date = frappe.datetime.add_days(mfg_date, row.custom_retesting_period);
            frappe.model.set_value(cdt, cdn, 'custom_retesting_date', frappe.datetime.obj_to_str(retesting_date));

        }
    }
})

// custom_retesting_date