import frappe

# Workflow State master records referenced by the WORK ORDER workflow. Importing the
# Workflow fixture does NOT create these masters, so a state without its master renders
# "Workflow State <name> not found" when opening a Work Order. This creates any missing
# ones; idempotent and safe to re-run.
#
# NOTE: production completion is tracked by the standard Work Order `status` field
# (auto-set to "Completed" from produced_qty), NOT by workflow_state -- so the release
# lifecycle ends at "Released" and there is deliberately no "Completed" workflow state.
WO_WORKFLOW_STATES = {
    "Draft": "Danger",
    "Firmed": "Warning",
    "QC to release": "Warning",
    "To Release": "Info",
    "Released": "Primary",
}


def execute():
    for state, style in WO_WORKFLOW_STATES.items():
        if frappe.db.exists("Workflow State", state):
            continue
        doc = frappe.new_doc("Workflow State")
        doc.workflow_state_name = state
        doc.style = style
        doc.insert(ignore_permissions=True)
