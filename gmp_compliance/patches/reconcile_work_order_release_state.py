import frappe


def execute():
    """The Work Order workflow now submits at 'Released' (the former 'To Release' became a
    draft, docstatus=0 state). Work Orders that were submitted while sitting in 'To Release'
    are docstatus=1 in the DB, which would now mismatch the state's docstatus=0 definition and
    could block transitions. They were submitted, so the docstatus=1 state is 'Released' --
    move them there. Idempotent; safe to re-run."""
    frappe.db.sql(
        """
        update `tabWork Order`
        set workflow_state = 'Released'
        where workflow_state = 'To Release' and docstatus = 1
        """
    )
