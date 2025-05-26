import frappe

@frappe.whitelist()
def get_batch_status_balances(batch_no):
    return frappe.get_all('Batch Status Balance',
        filters={'batch_no': batch_no},
        fields=['warehouse', 'status', 'qty', 'uom']
    )