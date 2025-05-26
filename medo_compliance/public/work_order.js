frappe.ui.form.on('Work Order', {
    refresh(frm) {
        frm.set_query("production_item", function(){
            return {
                filters: {
                    "item_group": ['in', ['Semi Finished', 'Finished']],
                    "is_stock_item":1
                }
            }
        });
        if(cur_frm.doc.bom_no){
            frm.fields_dict['required_items'].grid.get_field('custom_batch').get_query = function(doc, cdt, cdn) {
                let row = locals[cdt][cdn];
                return {
                    filters: {
                        "item": row.item_code,
                        "disabled": 0,
                        "batch_qty": [">", 0]
                    }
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
    },
    bom_no(frm){
        if(cur_frm.doc.bom_no){
            frm.fields_dict['required_items'].grid.get_field('custom_batch').get_query = function(doc, cdt, cdn) {
                let row = locals[cdt][cdn];
                return {
                    filters: {
                        "item": row.item_code,
                        "disabled": 0,
                        "batch_qty": [">", 0]
                    }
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