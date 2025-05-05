frappe.ui.form.on('Supplier Status', {
    refresh(frm) {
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
        if(frm.doc.custom_manufacturer){
            frm.set_query("custom_manufacturer_chain", function () {
                return {
                    filters: {
                        manufacturer_number: frm.doc.custom_manufacturer,
                    },
                };
            });
        }
        frm.set_query("custom_manufacturer", function () {
            return {
                filters: {
                    disabled: ["!=", 1],
                },
            };
        });
        frm.set_query("custom_manufacturer_chain", function () {
            return {
                filters: {
                    disabled: ["!=", 1],
                },
            };
        });
    }, 
    custom_manufacturer_chain(frm){
        if (cur_frm.doc.custom_manufacturer_chain){
            frappe.call({
                method: "frappe.client.get",
                args: {
                    doctype: "Manufacturer Chain",
                    name: frm.doc.custom_manufacturer_chain
                },
                callback: function (r) {
                    console.log(r.message)
                    if (r.message && r.message.manufacturer_chain_table) {
                        frm.clear_table("manufacturer_chain_table");

                        r.message.manufacturer_chain_table.forEach(row => {
                            let new_row = frm.add_child("manufacturer_chain_table");
                            Object.assign(new_row, row);
                        });

                        frm.refresh_field("manufacturer_chain_table");
                    }
                }
            });
        }
        else{
            frm.set_value("manufacturer_chain_table", "")
        }
    }
})