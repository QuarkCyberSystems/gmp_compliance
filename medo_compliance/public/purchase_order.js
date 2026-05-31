frappe.ui.form.on("Purchase Order Item", {
	item_code: function (frm, cdt, cdn) {
        var row = locals[cdt][cdn];
        if (row.item_code && cur_frm.doc.supplier) {
            frappe.call({
                method: "medo_compliance.controller.purchase_order.to_check_item_category",
                args: {
                    "item_code": row.item_code,
                    "supplier": cur_frm.doc.supplier,
                },
                callback: function(r) {
                    if (r.message) {
                        var ssl = r.message;
                        frappe.model.set_value(cdt, cdn, "custom_supplier_status", ssl.name);
                        if (ssl.custom_external_article_number) {
                            frappe.model.set_value(cdt, cdn, "manufacturer_part_no", ssl.custom_external_article_number);
                        }
                        if (ssl.custom_supplier_article_name) {
                            frappe.model.set_value(cdt, cdn, "custom_supplier_article_name", ssl.custom_supplier_article_name);
                        }
                        if (ssl.custom_manufacturer) {
                            frappe.model.set_value(cdt, cdn, "manufacturer", ssl.custom_manufacturer);
                        }
                        if (ssl.custom_manufacturer_name) {
                            frappe.model.set_value(cdt, cdn, "custom_manufacturer_name", ssl.custom_manufacturer_name);
                        }
                        if (ssl.custom_vendor_unit_uom) {
                            frappe.model.set_value(cdt, cdn, "uom", ssl.custom_vendor_unit_uom);
                        }
                    }
                }
            });
        }
    },
    custom_supplier_status: function (frm, cdt, cdn) {
        var row = locals[cdt][cdn];
        if (!row.custom_supplier_status) {
            return;
        }
        frappe.call({
            method: "medo_compliance.controller.purchase_order.get_ssl_details",
            args: { "ssl_name": row.custom_supplier_status },
            callback: function(r) {
                if (!r.message) return;
                var ssl = r.message;
                frappe.model.set_value(cdt, cdn, "manufacturer", ssl.custom_manufacturer || "");
                frappe.model.set_value(cdt, cdn, "custom_manufacturer_name", ssl.custom_manufacturer_name || "");
                frappe.model.set_value(cdt, cdn, "manufacturer_part_no", ssl.custom_external_article_number || "");
                frappe.model.set_value(cdt, cdn, "custom_supplier_article_name", ssl.custom_supplier_article_name || "");
            }
        });
    }
});

frappe.ui.form.on("Purchase Order", {
    onload: function(frm) {
        if (frm.is_new() && !frm.doc.custom_department) {
            frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "department")
                .then(r => {
                    if (r && r.message && r.message.department) {
                        frm.set_value("custom_department", r.message.department);
                    }
                });
        }
    },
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

        // Filter items by supplier for non-GMP items
        if (frm.doc.supplier) {
            frm.set_query("item_code", "items", function() {
                return {
                    query: "medo_compliance.controller.purchase_order.get_items_for_supplier",
                    filters: {
                        "supplier": frm.doc.supplier
                    }
                };
            });
        }
    }
});
