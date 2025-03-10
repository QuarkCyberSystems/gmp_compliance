frappe.ui.form.on('Manufacturer Chain', {
    refresh(frm) {
        if(frm.doc.quality_status){
            frm.set_query("manufacturer_number", function () {
                return {
                    filters: {
                        quality_status: frm.doc.quality_status,
                    },
                };
            });
        }
    }, 
    custom_manufacturer(frm) {
        if(frm.doc.quality_status){
            console.log("kkkkkkkkkkkkk")
            frm.set_query("manufacturer_number", function () {
                return {
                    filters: {
                        quality_status: frm.doc.quality_status,
                    },
                };
            });
        }
    }, 
})