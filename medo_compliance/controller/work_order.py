import frappe



@frappe.whitelist()
def create_dispense_entry(work_order):

    wo_doc = frappe.get_doc("Work Order", work_order)
    tab = wo_doc.required_items

    for i in range(0, len(tab)):
        if (tab[i].get("custom_dispensing_entry")):
            pass
        else:
            dispense_doc = frappe.new_doc("Dispensing Entry")
            dispense_doc.update({
                "item": tab[i].get("item_code"),
                "batch": tab[i].get("custom_batch"),
                "bom_original_qty": tab[i].get("custom_bom_original_qty"),
                "required_qty": tab[i].get("required_qty"),
                "work_order": wo_doc.name,
            })
            dispense_doc.save(ignore_permissions=True)
            tab[i].custom_dispensing_entry = dispense_doc.name
    wo_doc.save(ignore_permissions=True)
    frappe.msgprint("Dispensing Entry Created")