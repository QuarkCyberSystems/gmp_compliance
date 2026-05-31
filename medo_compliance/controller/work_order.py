import frappe


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def released_bom_query(doctype, txt, searchfield, start, page_len, filters):
	"""BOM link query for Work Order: active BOMs in the 'Released' workflow state.
	Mirrors erpnext.controllers.queries.bom but does not require docstatus=1, since
	BOMs in this site stay at docstatus 0 and use the BOM workflow instead."""
	item = (filters or {}).get("item")
	conditions = ["b.is_active = 1", "b.docstatus < 2",
		"(b.workflow_state = 'Released' or b.workflow_state is null or b.workflow_state = '')"]
	values = {"txt": "%" + (txt or "") + "%", "start": start or 0, "page_len": page_len or 20}
	if item:
		conditions.append("b.item = %(item)s")
		values["item"] = item
	conditions.append("b.`{0}` like %(txt)s".format(searchfield or "name"))

	return frappe.db.sql(
		"""select b.name, b.item
		from `tabBOM` b
		where {conditions}
		order by b.idx desc, b.name
		limit %(page_len)s offset %(start)s""".format(conditions=" and ".join(conditions)),
		values,
	)


@frappe.whitelist()
def create_dispense_entry(work_order):
    # Permission check for API endpoint
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])

    # Validate work order exists
    if not frappe.db.exists("Work Order", work_order):
        frappe.throw("Work Order {0} does not exist".format(work_order))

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