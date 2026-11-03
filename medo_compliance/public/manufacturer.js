function set_validity_offset(frm, source_field, target_field) {
    // Set target = source + N years, where N is configurable in Medo Settings
    // (Manufacturer Validity (Years), default 3).
    if (!frm.doc[source_field]) return;
    frappe.db.get_single_value("Medo Settings", "manufacturer_validity_years").then((years) => {
        years = parseInt(years, 10) || 3;
        frm.set_value(target_field, moment(frm.doc[source_field]).add(years, "years").format("YYYY-MM-DD"));
    });
}

frappe.ui.form.on("Manufacturer", {
    refresh(frm){
        if(cur_frm.doc.disabled == 1 && !frm.is_new()){
            frm.add_custom_button(__("Enable"), function(){
                frm.set_value("disabled", "0")
                frm.save();
            }).addClass("btn-primary")
        }
        if(cur_frm.doc.disabled == 0 && !frm.is_new()){
            frm.add_custom_button(__("Disable"), function(){
                frm.set_value("disabled", "1")
                frm.save();
            }).addClass("btn-primary")
        }
        unhide_field(["address_html", "contact_html"]);
		if (!frm.is_new()) {
			frappe.contacts.render_address_and_contact(frm);
		}
    },
	custom_last_audit_date(frm) {
        set_validity_offset(frm, "custom_last_audit_date", "custom_next_audit_date");
    },
    custom_start_date_of_technical_agreement(frm) {
        set_validity_offset(frm, "custom_start_date_of_technical_agreement", "custom_expiry_date_of_technical_agreement");
    },
    custom_manufacturer_approval_date(frm) {
        set_validity_offset(frm, "custom_manufacturer_approval_date", "custom_next_approval_date");
    },
    custom_reduced_testing_evaluation_date(frm) {
        set_validity_offset(frm, "custom_reduced_testing_evaluation_date", "custom_next_reduced_testing_evaluation_date");
    }
});
