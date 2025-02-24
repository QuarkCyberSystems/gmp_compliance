import frappe


@frappe.whitelist()
def update_batch_workflow_state(item, category):
    batch = frappe.get_all("Batch", filters={"item": item}, fields=["name"])
    if batch:
        for i in batch:
            batch_doc = frappe.get_doc("Batch", i.name)
            if category == "Commercial":
                batch_doc.custom_status = "Quarantine"
                batch_doc.save()
                frappe.db.commit()
        frappe.msgprint("All the Existing Stock Quarantined")