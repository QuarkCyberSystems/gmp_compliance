"""Reshape the WORK ORDER workflow to the documented lifecycle (2024-09-16 workshop minutes +
2026-06-03 testing note): Draft -> Firmed -> Released -> In Process -> Completed, plus the terminal
Stopped / Closed. The material-availability / QC step is done OUTSIDE ERP, so the old "QC to release"
and "To Release" states are dropped.

Draft/Firmed/Released are manual approvals (roles). In Process / Completed / Stopped / Closed are
ENGINE-driven -- ERPNext's native status sets them automatically, and CustomWorkOrder.update_status
mirrors them onto workflow_state. So they are workflow STATES with no manual transition.

install() applies this to the live Workflow record, backfills existing WOs' workflow_state to match
their real status, and rewrites the fixture so the app ships the same definition. Idempotent.

Run: standalone runner -> from medo_compliance.wo_workflow import install; install()
"""

import json

import frappe

WF_NAME = "WORK ORDER"

# (state, doc_status, allow_edit)
STATES = [
    ("Draft", "0", "Logistics"),
    ("Firmed", "0", "Logistics"),
    ("Released", "1", "Production Manager"),
    ("In Process", "1", "Production Manager"),
    ("Completed", "1", "Production Manager"),
    ("Stopped", "1", "Production Manager"),
    ("Closed", "1", "Production Manager"),
]

# (from_state, action, next_state, allowed_role) -- only the manual approval part.
# Doc alignment (workshop minutes §Workflow):
#   (b) "Logistics user group PLANS the WO for production - Firmed" -> the action reads
#       "Plan for Production", not a generic "Approve".
#   (d) "PRODUCTION USER GROUP releases the WO for production - Released" -> both the
#       production floor (Manufacturing User) and Production Manager may release; one
#       transition row per allowed role.
TRANSITIONS = [
    ("Draft", "Plan for Production", "Firmed", "Logistics"),
    ("Firmed", "Release", "Released", "Production Manager"),
    ("Firmed", "Release", "Released", "Manufacturing User"),
]

# Native WO status -> workflow_state (once submitted). Also used by the backfill.
STATUS_TO_WORKFLOW = {
    "Not Started": "Released", "In Process": "In Process", "Completed": "Completed",
    "Stopped": "Stopped", "Closed": "Closed",
}

# Badge colour for each state's Workflow State master (only applied when we create it).
STATE_STYLES = {
    "Draft": "", "Firmed": "Info", "Released": "Primary",
    "In Process": "Warning", "Completed": "Success", "Stopped": "Danger", "Closed": "Inactive",
}

_REMOVED_STATES = ["QC to release", "To Release"]


def _ensure_masters():
    """The Workflow `state`/`action` fields link to the Workflow State / Workflow Action Master
    lists -- create any that don't exist yet, else saving the Workflow fails link validation."""
    for state, _doc_status, _allow_edit in STATES:
        if not frappe.db.exists("Workflow State", state):
            frappe.get_doc({
                "doctype": "Workflow State", "workflow_state_name": state,
                "style": STATE_STYLES.get(state, ""),
            }).insert(ignore_permissions=True)
    for _src, action, _nxt, _allowed in TRANSITIONS:
        if not frappe.db.exists("Workflow Action Master", action):
            frappe.get_doc({
                "doctype": "Workflow Action Master", "workflow_action_name": action,
            }).insert(ignore_permissions=True)


def _apply_live():
    """Rewrite the live Workflow record's states + transitions to the target."""
    wf = frappe.get_doc("Workflow", WF_NAME)
    wf.set("states", [])
    for state, doc_status, allow_edit in STATES:
        wf.append("states", {"state": state, "doc_status": doc_status, "allow_edit": allow_edit})
    wf.set("transitions", [])
    for src, action, nxt, allowed in TRANSITIONS:
        wf.append("transitions", {
            "state": src, "action": action, "next_state": nxt,
            "allowed": allowed, "allow_self_approval": 1,
        })
    wf.is_active = 1
    wf.workflow_state_field = "workflow_state"
    wf.save(ignore_permissions=True)


def _backfill():
    """Advance existing WOs' workflow_state to reflect reality.
    - submitted (docstatus 1): map native status -> workflow_state (Released/In Process/Completed/…)
    - draft (docstatus 0) left in a now-removed state: fall back to Firmed (surviving pre-release)."""
    changed = 0
    for wo in frappe.get_all("Work Order", filters={"docstatus": 1},
                             fields=["name", "status", "workflow_state"]):
        target = STATUS_TO_WORKFLOW.get(wo.status)
        if target and wo.workflow_state != target:
            frappe.db.set_value("Work Order", wo.name, "workflow_state", target, update_modified=False)
            changed += 1
    for name in frappe.get_all("Work Order",
                               filters={"docstatus": 0, "workflow_state": ["in", _REMOVED_STATES]},
                               pluck="name"):
        frappe.db.set_value("Work Order", name, "workflow_state", "Firmed", update_modified=False)
        changed += 1
    # Drafts carrying a submitted-only state (e.g. a WO duplicated from a Released one copies
    # its workflow_state) fall back to Draft -- a docstatus-0 doc can only be Draft/Firmed.
    for name in frappe.get_all("Work Order",
                               filters={"docstatus": 0, "workflow_state": ["not in", ["Draft", "Firmed"]]},
                               pluck="name"):
        frappe.db.set_value("Work Order", name, "workflow_state", "Draft", update_modified=False)
        changed += 1
    return changed


def _write_fixture():
    """Mirror the definition into fixtures/workflow.json so the app ships it (other workflows kept)."""
    path = frappe.get_app_path("medo_compliance", "fixtures", "workflow.json")
    data = json.loads(open(path).read())
    for wf in data:
        if wf.get("document_type") != "Work Order":
            continue
        wf["states"] = [{
            "state": s, "doc_status": d, "allow_edit": a, "is_optional_state": 0,
            "avoid_status_override": 0, "message": None, "next_action_email_template": None,
            "update_field": None, "update_value": None, "workflow_builder_id": None,
            "parent": WF_NAME, "parentfield": "states", "parenttype": "Workflow",
        } for (s, d, a) in STATES]
        wf["transitions"] = [{
            "state": src, "action": action, "next_state": nxt, "allowed": allowed,
            "allow_self_approval": 1, "condition": None, "workflow_builder_id": None,
            "parent": WF_NAME, "parentfield": "transitions", "parenttype": "Workflow",
        } for (src, action, nxt, allowed) in TRANSITIONS]
    with open(path, "w") as f:
        f.write(frappe.as_json(data))


def install():
    _ensure_masters()
    _apply_live()
    changed = _backfill()
    _write_fixture()
    frappe.db.commit()
    return {"workflow": WF_NAME, "states": [s[0] for s in STATES], "backfilled": changed}
