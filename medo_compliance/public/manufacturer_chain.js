frappe.ui.form.on('Manufacturer Chain', {
    refresh(frm) {
        if(frm.doc.quality_status){
            frm.fields_dict["manufacturer_chain_table"].grid.get_field("manufacturer_number").get_query = function(doc, cdt, cdn) {
                return {
                    filters: {
                        disabled: 0,
                        // custom_quality_status: ["!=", "Approved"]
                    },
                };
            };
        }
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
    }, 
})