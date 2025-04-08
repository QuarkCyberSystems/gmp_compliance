frappe.ui.form.on('Manufacturer Chain', {
    refresh(frm) {
        if(frm.doc.quality_status){
            frm.set_query("manufacturer_number", function () {
                return {
                    filters: {
                        custom_quality_status: frm.doc.quality_status,
                    },
                };
            });
        }
    }, 
    quality_status(frm) {
        if(frm.doc.quality_status){
            frm.set_query("manufacturer_number", function () {
                return {
                    filters: {
                        custom_quality_status: frm.doc.quality_status,
                    },
                };
            });
        }
    }, 
})