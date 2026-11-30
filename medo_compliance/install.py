import json
import os

import frappe

from frappe.modules.patch_handler import get_patches_from_app

from medo_compliance.patches.create_wo_workflow_states import WO_WORKFLOW_STATES

# Indicator colour for a state no other source styles, matched on the state's first word.
STYLE_BY_WORD = {
	"Approved": "Success",
	"Released": "Primary",
	"Completed": "Success",
	"Closed": "Inverse",
	"Rejected": "Danger",
	"Blocked": "Danger",
	"Stopped": "Danger",
	"Expired": "Danger",
	"Inactive": "Danger",
	"Pending": "Warning",
	"In": "Info",
}


def after_sync():
	"""Bring a freshly installed site to the state a migrated one is in.

	Frappe marks every patch as done on install without running it, but our patches are what
	seed the masters the app needs (Label Types, print formats, Dispensing Route, the Inventory
	Status dimension, the batch switch...). They are written to be re-runnable, so a fresh site
	runs them once here, in patches.txt order, after the fixtures they build on are imported.
	"""
	for patch in get_patches_from_app("medo_compliance"):
		frappe.get_attr(f"{patch.split(maxsplit=1)[0]}.execute")()
	ensure_workflow_masters()


def ensure_workflow_masters():
	"""Create the Workflow State and Workflow Action Master records our workflows use.

	Importing the Workflow fixture does not create these masters, and a fresh install skips
	the patches that used to, so a new site gets workflows whose states and actions do not
	exist ("Could not find Workflow State ..." on the first transition). Reads the fixture
	itself, so a state added to it later is created on the next migrate. Idempotent.
	"""
	path = os.path.join(os.path.dirname(__file__), "fixtures", "workflow.json")
	with open(path) as f:
		workflows = json.load(f)

	states, actions = set(), set()
	for workflow in workflows:
		states.update(row["state"] for row in workflow.get("states", []))
		for row in workflow.get("transitions", []):
			states.update((row["state"], row["next_state"]))
			actions.add(row["action"])

	for state in sorted(states):
		if not frappe.db.exists("Workflow State", state):
			style = WO_WORKFLOW_STATES.get(state) or STYLE_BY_WORD.get(state.split()[0], "")
			frappe.get_doc(
				{"doctype": "Workflow State", "workflow_state_name": state, "style": style}
			).insert(ignore_permissions=True)

	for action in sorted(actions):
		if not frappe.db.exists("Workflow Action Master", action):
			frappe.get_doc(
				{"doctype": "Workflow Action Master", "workflow_action_name": action}
			).insert(ignore_permissions=True)
