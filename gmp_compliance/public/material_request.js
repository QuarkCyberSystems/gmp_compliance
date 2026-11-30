frappe.ui.form.on("Material Request", {
    onload: function(frm) {
        if (frm.is_new() && !frm.doc.custom_department) {
            frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "department")
                .then(r => {
                    if (r && r.message && r.message.department) {
                        frm.set_value("custom_department", r.message.department);
                    }
                });
        }
    }
});
