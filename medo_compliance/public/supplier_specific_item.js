frappe.ui.form.on('Party Specific Item', {
    refresh(frm) {
        if(frm.doc.custom_manufacturer){
            frm.set_query("custom_manufacturer_chain", function () {
                return {
                    filters: {
                        manufacturer_number: frm.doc.custom_manufacturer,
                    },
                };
            });
        }
    }, 
    custom_manufacturer(frm) {
        if(frm.doc.custom_manufacturer){
            frm.set_query("custom_manufacturer_chain", function () {
                return {
                    filters: {
                        manufacturer_number: frm.doc.custom_manufacturer,
                    },
                };
            });
        }
    },
})