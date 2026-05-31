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
        if (cur_frm.doc.custom_last_audit_date){
            let next_audit_date = moment(frm.doc.custom_last_audit_date).add(3, 'years').format("YYYY-MM-DD");
            frm.set_value("custom_next_audit_date", next_audit_date);
        }
    },
    custom_start_date_of_technical_agreement(frm) {
        if (cur_frm.doc.custom_start_date_of_technical_agreement){
            let ex_tech_date = moment(frm.doc.custom_start_date_of_technical_agreement).add(3, 'years').format("YYYY-MM-DD");
            frm.set_value("custom_expiry_date_of_technical_agreement", ex_tech_date);
        }
    },
    custom_manufacturer_approval_date(frm) {
        if (cur_frm.doc.custom_manufacturer_approval_date){
            let next_approval_date = moment(frm.doc.custom_manufacturer_approval_date).add(3, 'years').format("YYYY-MM-DD");
            frm.set_value("custom_next_approval_date", next_approval_date);
        }
    },
    custom_reduced_testing_evaluation_date(frm) {
        if (cur_frm.doc.custom_reduced_testing_evaluation_date){
            let next_reduced_date = moment(frm.doc.custom_reduced_testing_evaluation_date).add(3, 'years').format("YYYY-MM-DD");
            frm.set_value("custom_next_reduced_testing_evaluation_date", next_reduced_date);
        }
    }
});
