frappe.ui.form.on('Purchase Receipt Item', {
    custom_manufacturing_date(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (row.custom_manufacturing_date && row.custom_self_life) {
            let mfg_date = frappe.datetime.str_to_obj(row.custom_manufacturing_date);
            let expiry_date = frappe.datetime.add_days(mfg_date, row.custom_self_life);
            frappe.model.set_value(cdt, cdn, 'custom_expiry_date', frappe.datetime.obj_to_str(expiry_date));

        }
        if (row.custom_manufacturing_date && row.custom_retesting_period) {
            let mfg_date = frappe.datetime.str_to_obj(row.custom_manufacturing_date);
            let retesting_date = frappe.datetime.add_days(mfg_date, row.custom_retesting_period);
            frappe.model.set_value(cdt, cdn, 'custom_retesting_date', frappe.datetime.obj_to_str(retesting_date));

        }
    },
    custom_supplier_status: function (frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (!row.custom_supplier_status) {
            return;
        }
        frappe.call({
            method: "medo_compliance.controller.purchase_order.get_ssl_details",
            args: { "ssl_name": row.custom_supplier_status },
            callback: function(r) {
                if (!r.message) return;
                let ssl = r.message;
                frappe.model.set_value(cdt, cdn, "manufacturer", ssl.custom_manufacturer || "");
                frappe.model.set_value(cdt, cdn, "manufacturer_part_no", ssl.custom_external_article_number || "");
                frappe.model.set_value(cdt, cdn, "custom_supplier_article_name", ssl.custom_supplier_article_name || "");
            }
        });
    }
})

frappe.ui.form.on("Purchase Receipt", {
    refresh: function(frm) {
        frm.set_query("custom_supplier_status", "items", function(doc, cdt, cdn) {
            var row = locals[cdt][cdn];
            return {
                filters: {
                    "party": doc.supplier,
                    "based_on_value": row.item_code,
                    "custom_estatus_": "Approved",
                    "disabled": 0
                }
            };
        });
    }
});
