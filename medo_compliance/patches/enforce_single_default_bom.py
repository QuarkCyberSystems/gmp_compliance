import frappe

RELEASED_STATE = "Released"


def execute():
    """Backfill the single-default-BOM invariant for existing data.

    Native ERPNext only maintains "one default BOM per item" on submit, but BOMs
    in this site are workflow-driven and never submitted, so historically every
    BOM kept is_default=1 (the field default) -- including drafts. Going forward
    medo_compliance.controller.bom.enforce_single_default_bom keeps this in check
    on save; this patch reconciles the rows that already exist.

    Policy (mirrors the runtime hook): the default is the item's Released BOM.
    If several Released BOMs are flagged default, keep one -- preferring the
    Item's current default_bom, else the newest Released BOM -- and clear the
    rest. Non-Released BOMs are never default. Items with no Released BOM get a
    null default_bom. Idempotent; safe to re-run.
    """
    items = {
        i for i in frappe.get_all(
            "BOM", filters={"docstatus": ["!=", 2]}, distinct=True, pluck="item"
        ) if i
    }
    for item in items:
        _reconcile_item(item)


def _reconcile_item(item):
    boms = frappe.get_all(
        "BOM",
        filters={"item": item, "docstatus": ["!=", 2]},
        fields=["name", "is_default", "workflow_state"],
        order_by="creation desc",
    )

    # Clear is_default on every non-Released BOM.
    for b in boms:
        if b.workflow_state != RELEASED_STATE and b.is_default:
            frappe.db.set_value("BOM", b.name, "is_default", 0)

    released = [b for b in boms if b.workflow_state == RELEASED_STATE]
    current_default = frappe.db.get_value("Item", item, "default_bom")

    if not released:
        if current_default:
            frappe.db.set_value("Item", item, "default_bom", None)
        return

    # Pick the winner: the item's current default if it is a Released BOM, else
    # an already-flagged Released default, else the newest Released BOM.
    released_names = [b.name for b in released]
    if current_default in released_names:
        winner = current_default
    else:
        flagged = [b.name for b in released if b.is_default]
        winner = flagged[0] if flagged else released_names[0]

    for b in released:
        target = 1 if b.name == winner else 0
        if b.is_default != target:
            frappe.db.set_value("BOM", b.name, "is_default", target)

    if current_default != winner:
        frappe.db.set_value("Item", item, "default_bom", winner)
