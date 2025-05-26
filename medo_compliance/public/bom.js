frappe.ui.form.on('BOM', {
    refresh(frm) {
        frm.set_query("item", function(){
            return {
                filters: {
                    "item_group": ['in', ['Semi Finished', 'Finished']],
                    "is_stock_item":1
                }
            }
        });
        if (frm.doc.item) {
            frappe.db.get_value("Item", frm.doc.item, "custom_category")
            .then(r => {
                if (r && r.message.custom_category) {
                    if(r.message.custom_category == "Commercial"){
                        frm.set_query("item_code", "items", function(){
                            return {
                                filters: {
                                    "item_group": ['in', ['Raw Material', 'Semi Finished']],
                                    "custom_category": ["!=", "R&D"]
                                }
                            }
                        });
                    }
                    // if(r.message.custom_category == "R&D"){
                    //     frm.set_query("item_code", "items", function(){
                    //         return {
                    //             filters: {
                    //                 "item_group": ['in', ['Semi Finished']],
                    //                 "custom_category": ["in", ["R&D", "Commercial"]]
                    //             }
                    //         }
                    //     });
                    // }
                }
            });
        }
    },
    item(frm) {
        if (frm.doc.item) {
            frappe.db.get_value("Item", frm.doc.item, "custom_category")
            .then(r => {
                if (r && r.message.custom_category) {
                    if(r.message.custom_category == "Commercial"){
                        frm.set_query("item_code", "items", function(){
                            return {
                                filters: {
                                    "item_group": ['in', ['Raw Material', 'Semi Finished']],
                                    "custom_category": ["!=", "R&D"]
                                }
                            }
                        });
                    }
                    // if(r.message.custom_category == "R&D"){
                    //     frm.set_query("item_code", "items", function(){
                    //         return {
                    //             filters: {
                    //                 "item_group": ['in', ['Semi Finished']],
                    //                 "custom_category": ["in", ["R&D", "Commercial"]]
                    //             }
                    //         }
                    //     });
                    // }
                }
            });
        }
    },
	setup(frm) {
        if (frm.is_new()) {
            document.querySelector('div[data-fieldname="item"]').childNodes[1].childNodes[1].innerText = 'Product'
		}
	},
    
})