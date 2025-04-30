frappe.ui.form.on('Manufacturer Chain', {
    refresh(frm) {
        if(frm.doc.quality_status){
            frm.fields_dict["manufacturer_chain_table"].grid.get_field("manufacturer_number").get_query = function(doc, cdt, cdn) {
                return {
                    filters: {
                        custom_quality_status: frm.doc.quality_status,
                    },
                };
            };
        }
    }, 
    quality_status(frm) {
        if(frm.doc.quality_status){
            frm.fields_dict["manufacturer_chain_table"].grid.get_field("manufacturer_number").get_query = function(doc, cdt, cdn) {

                return {
                    filters: {
                        custom_quality_status: frm.doc.quality_status,
                    },
                };
            };
        }
    }, 
})