frappe.ui.form.on('BOM', {
    refresh(frm) {
        frappe.call({
            method: "medo_compliance.controller.bom.get_item_group_items1",
            callback: function(response) {
                let allowed_item_groups = response.message.map(d => d.name);
                frm.set_query("item", function(){
                    return {
                        filters: {
                            "item_group": ['in', allowed_item_groups],
                            "is_stock_item":1
                        }
                    };
                });
            }
        });
            // return {
            //     filters: {
            //         "item_group": ['in', ['Semi Finished', 'Finished']],
            //         "is_stock_item":1
            //     }
            // }
        
        if (frm.doc.item) {
            frappe.db.get_value("Item", frm.doc.item, "custom_category")
            .then(r => {
                if (r && r.message.custom_category) {
                    if(r.message.custom_category == "Commercial"){
                        frappe.call({
                            method: "medo_compliance.controller.bom.get_item_group_items",
                            callback: function(response) {
                                let allowed_item_groups = response.message.map(d => d.name);

                                frm.set_query("item_code", "items", function() {
                                    return {
                                        filters: {
                                            "item_group": ['in', allowed_item_groups],
                                            "custom_category": ["!=", "R&D"]
                                        }
                                    };
                                });
                            }
                        });
                        // frm.set_query("item_code", "items", function(){
                        //     return {
                        //         filters: {
                        //             "item_group": ['in', ['Raw Material', 'Semi Finished']],
                        //             "custom_category": ["!=", "R&D"]
                        //         }
                        //     }
                        // });
                    }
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
                        frappe.call({
                            method: "medo_compliance.controller.bom.get_item_group_items",
                            callback: function(response) {
                                let allowed_item_groups = response.message.map(d => d.name);

                                frm.set_query("item_code", "items", function() {
                                    return {
                                        filters: {
                                            "item_group": ['in', allowed_item_groups],
                                            "custom_category": ["!=", "R&D"]
                                        }
                                    };
                                });
                            }
                        });
                        // frm.set_query("item_code", "items", function(){
                        //     return {
                        //         filters: {
                        //             "item_group": ['in', ['Raw Material', 'Semi Finished']],
                        //             "custom_category": ["!=", "R&D"]
                        //         }
                        //     }
                        // });
                    }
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