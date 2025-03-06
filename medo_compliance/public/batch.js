frappe.ui.form.on('Batch', {
    custom_status(frm) {
        if (cur_frm.doc.custom_status == "Rejected") {
            frm.set_value("disabled", 1);
            frm.save();
        }
        else {
            frm.set_value("disabled", 0);
            frm.save();
        }
    }
});