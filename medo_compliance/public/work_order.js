frappe.ui.form.on('Work Order', {
    refresh(frm) {
        // BOMs here stay at docstatus 0; allow selecting active 'Released' BOMs
        frm.set_query("bom_no", function() {
            return {
                query: "medo_compliance.controller.work_order.released_bom_query",
                filters: frm.doc.production_item ? { item: frm.doc.production_item } : {}
            };
        });

        frappe.call({
            method: "medo_compliance.controller.bom.get_item_group_items1",
            callback: function(response) {
                let allowed_item_groups = response.message.map(d => d.name);
                frm.set_query("production_item", function(){
                    return {
                        filters: {
                            "item_group": ['in', allowed_item_groups],
                            "is_stock_item":1
                        }
                    };
                });
            }
        });
        if(cur_frm.doc.bom_no){
            frm.fields_dict['required_items'].grid.get_field('custom_batch').get_query = function(doc, cdt, cdn) {
                let row = locals[cdt][cdn];
                let filters = {"item_code": row.item_code, "warehouse": row.source_warehouse, "expiry_date": [">", frappe.datetime.get_today()]}
                return {
					query: "erpnext.controllers.queries.get_batch_no",
					filters: filters,
				};
            };
        }
        if (cur_frm.doc.required_items && cur_frm.doc.required_items.length > 0) {
            cur_frm.doc.required_items.forEach(item => {
                if (!item.custom_bom_original_qty || item.custom_bom_original_qty === 0) {
                    item.custom_bom_original_qty = item.required_qty;
                }
            });
            frm.refresh_field('required_items');
        }
        if (cur_frm.doc.docstatus==1) {
            let any_item_without_dispense_entry = frm.doc.required_items.some(item => !item.custom_dispensing_entry);
            if (any_item_without_dispense_entry){
                frm.add_custom_button(__("Create Dispensing Entry"), function () {
                    if (frm.doc.required_items && frm.doc.required_items.length > 0) {
                        frappe.call({
                            method:"medo_compliance.controller.work_order.create_dispense_entry",
                            args:{
                                "work_order": cur_frm.doc.name,
                            },
                        })
                    }

                });
            }
        }
    },
    before_submit(frm){
        frm.set_value("custom_release_date", frappe.datetime.get_today());
    },
    bom_no(frm){
        if(cur_frm.doc.bom_no){
            frm.fields_dict['required_items'].grid.get_field('custom_batch').get_query = function(doc, cdt, cdn) {
                let row = locals[cdt][cdn];
                let filters = {"item_code": row.item_code, "warehouse": row.source_warehouse, "expiry_date": [">", frappe.datetime.get_today()]}
                return {
					query: "erpnext.controllers.queries.get_batch_no",
					filters: filters,
				};
            };
        }
        if (cur_frm.doc.required_items && cur_frm.doc.required_items.length > 0) {
            cur_frm.doc.required_items.forEach(item => {
                if (!item.custom_bom_original_qty || item.custom_bom_original_qty === 0) {
                    item.custom_bom_original_qty = item.required_qty;
                }
            });
            frm.refresh_field('required_items');
        }

    }
})

frappe.ui.form.on('Work Order Item', {
    custom_batch(frm, cdt, cdn){
        let row = locals[cdt][cdn];
        if(row.custom_batch){
            frappe.call({
                method: "medo_compliance.override_files.work_order.get_released_qty",
                args: {
                    "batch_no": row.custom_batch,
                    "warehouse": row.source_warehouse
                },
                callback: function (r) {
                    if(r.message){
                        console.log(r.message)
                        frappe.model.set_value(cdt, cdn, "custom_released_qty_from_inventory_status_change", r.message);
                    }
                },
            });
        }
        else{
            frappe.model.set_value(cdt, cdn, "custom_released_qty_from_inventory_status_change", 0);
        }
    }
})
// custom_released_qty_from_inventory_status_change