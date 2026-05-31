frappe.ui.form.on('Supplier Status', {
    refresh(frm) {
        // Filter Item field by Medo Settings -> supplier_status_item_groups
        frappe.call({
            method: "medo_compliance.controller.supplier_specific_item.get_supplier_status_item_groups",
            callback: function(response) {
                if (response.message && response.message.length) {
                    frm.set_query("based_on_value", function() {
                        return {
                            filters: {
                                "item_group": ["in", response.message]
                            }
                        };
                    });
                }
            }
        });

        // Enable/Disable is managed automatically via sync_disabled_with_status
        // Approved = enabled, all other statuses = disabled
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
        unhide_field(["contact_html"]);
        frappe.contacts.render_address_and_contact(frm);
        unhide_field(["manufacturer_address_contact"]);

        // Re-fetch manufacturer address/contact on refresh
        if (frm.doc.custom_manufacturer) {
            frappe.call({
                method: "medo_compliance.controller.supplier_specific_item.fetch_supplier_address_contact",
                args: {
                    custom_manufacturer: frm.doc.custom_manufacturer
                },
                callback: function(r) {
                    if (r.message) {
                        frm.set_df_property('manufacturer_address_contact', 'options', r.message.address_html || '');
                        frm.set_df_property('contact', 'options', r.message.contact_html || '');
                        frm.refresh_field('manufacturer_address_contact');
                        frm.refresh_field('contact');
                    }
                }
            });
        }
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
                    if (r.message && r.message.manufacturer_chain_table) {
                        frm.clear_table("manufacturer_chain_table");

                        // Only copy data fields - never the source row's system fields
                        // (name/parent/parenttype/idx/doctype/etc), otherwise the new
                        // child row's identity gets corrupted and mandatory checks fail.
                        var copy_fields = [
                            "manufacturer_number", "manufacturer_name", "quality_status",
                            "last_audit_date", "country", "material_name",
                            "act_manufacturing", "act_intermediate_manufacturing", "act_qc_testing"
                        ];
                        r.message.manufacturer_chain_table.forEach(row => {
                            let new_row = frm.add_child("manufacturer_chain_table");
                            copy_fields.forEach(function(f) {
                                if (row[f] !== undefined && row[f] !== null) {
                                    new_row[f] = row[f];
                                }
                            });
                        });

                        frm.refresh_field("manufacturer_chain_table");
                    }
                }
            });
        }
        else{
            frm.set_value("manufacturer_chain_table", "")
        }
    },
    custom_manufacturer: function(frm) {
        if (frm.doc.custom_manufacturer) {
            frappe.call({
                method: "medo_compliance.controller.supplier_specific_item.fetch_supplier_address_contact",
                args: {
                    custom_manufacturer: frm.doc.custom_manufacturer
                },
                callback: function(r) {
                    if (r.message) {
                        frm.set_df_property('manufacturer_address_contact', 'options', r.message.address_html || '');
                        frm.set_df_property('contact', 'options', r.message.contact_html || '');
                        frm.refresh_field('manufacturer_address_contact');
                        frm.refresh_field('contact');
                    }
                }
            });
        }
    }
})