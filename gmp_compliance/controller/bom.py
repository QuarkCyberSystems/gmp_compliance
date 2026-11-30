import frappe
from frappe import _
from frappe.utils import now_datetime


# Workflow state entered -> (user field, datetime field) stamped on that transition.
SIGNATURE_FIELDS = {
	"Pending QP Review": ("custom_approved_user", "custom_approved_datetime"),
	"Released": ("custom_released_user", "custom_released_datetime"),
}


def stamp_workflow_signatures(doc, event):
	"""Record the Prepared / Approved / Released signatures server-side.

	These used to be stamped from bom.js on form refresh via frappe.db.set_value,
	which runs a full doc.save(): for Released that save is always rejected by
	prevent_edit_if_released, and in any case nothing is stamped unless someone
	reopens the form. Stamp them here instead, in the same save that performs the
	workflow transition, so the signature is the actual actor and time.
	"""
	if doc.is_new():
		doc.custom_prepared_user = doc.custom_prepared_user or frappe.session.user
		doc.custom_prepared__datetime = doc.custom_prepared__datetime or now_datetime()

	fields = SIGNATURE_FIELDS.get(doc.workflow_state)
	if not fields:
		return

	previous_state = None if doc.is_new() else frappe.db.get_value("BOM", doc.name, "workflow_state")
	if previous_state == doc.workflow_state:
		return

	user_field, datetime_field = fields
	doc.set(user_field, frappe.session.user)
	doc.set(datetime_field, now_datetime())


def prevent_edit_if_released(doc, event):
	"""Sync is_active with workflow state, and block edits on a Released BOM."""
	# Keep is_active in sync with workflow_state
	if doc.workflow_state == "Inactive" and doc.is_active:
		doc.is_active = 0
	elif doc.workflow_state == "Released" and not doc.is_active:
		doc.is_active = 1

	if doc.workflow_state != "Released":
		return

	db_doc = frappe.db.get_value("BOM", doc.name, ["workflow_state"], as_dict=True)
	if not db_doc or db_doc.workflow_state != "Released":
		# Just transitioned into Released — allow this save
		return

	frappe.throw(
		_("BOM {0} is Released and cannot be edited. Use the workflow 'Inactive' action to deactivate it, then create a new BOM.").format(
			frappe.bold(doc.name)
		),
		title=_("BOM is Released")
	)


# BOMs in these workflow states are retired: they no longer occupy the
# "one live BOM per batch size" slot, so they neither need to be unique nor
# block a replacement. Deactivating (or rejecting) is how a duplicate is
# resolved, and the documented flow (see prevent_edit_if_released) is
# "deactivate the old BOM, then create a new one" -- which requires the
# replacement to not collide with the retired original.
RETIRED_STATES = ("Inactive", "Rejected")


def validate_bom_uniqueness(doc, event):
	"""Ensure only one live BOM exists per (item, quantity, uom) combination.

	Retired BOMs (Inactive / Rejected) are exempt on both sides: a BOM being
	retired skips the check, and retired BOMs are never counted as conflicts."""
	if doc.workflow_state in RETIRED_STATES:
		return

	if not (doc.item and doc.quantity and doc.uom):
		return

	existing = frappe.db.get_value(
		"BOM",
		filters={
			"item": doc.item,
			"quantity": doc.quantity,
			"uom": doc.uom,
			"name": ["!=", doc.name or ""],
			"docstatus": ["!=", 2],
			"workflow_state": ["not in", RETIRED_STATES],
		},
		fieldname="name",
	)
	if existing:
		frappe.throw(
			_("A BOM already exists for Item {0} with Batch Size {1} {2}: {3}").format(
				frappe.bold(doc.item),
				frappe.bold(doc.quantity),
				frappe.bold(doc.uom),
				frappe.bold(existing),
			),
			title=_("Duplicate BOM"),
		)


FACTORIZING_ALLOWED_GROUPS = ("API", "Excipient")


def validate_factorizing_rows(doc, event):
	"""Guard the Factorizing checkbox on BOM lines.

	Factorization is API assay-adjustment compensated by a single designated
	excipient (see CustomWorkOrder.validate): every flagged API row has its
	required_qty re-derived from its batch assay, and the combined overage is
	absorbed by THE flagged Excipient row. Two rules follow:

	  * only API or Excipient lines may be flagged -- on any other item group
	    the flag does nothing downstream and only misleads;
	  * at most ONE Excipient line may be flagged. With several, the Work Order
	    subtracts the full API overage from EACH of them, double-compensating
	    the formula.

	public/bom.js mirrors this for instant feedback; this hook is the
	authoritative guard (Data Import and API writes land here too).
	"""
	flagged = [row for row in (doc.get("items") or []) if row.get("custom_factorizing") and row.item_code]
	if not flagged:
		return

	groups = dict(
		frappe.get_all(
			"Item",
			filters={"name": ["in", list({row.item_code for row in flagged})]},
			fields=["name", "item_group"],
			as_list=True,
		)
	)

	bad = [row for row in flagged if groups.get(row.item_code) not in FACTORIZING_ALLOWED_GROUPS]
	if bad:
		frappe.throw(
			_("Factorizing can only be checked on API or Excipient lines. Uncheck it on: {0}").format(
				", ".join(
					_("row {0}: {1} ({2})").format(row.idx, frappe.bold(row.item_code), groups.get(row.item_code))
					for row in bad
				)
			),
			title=_("Invalid Factorizing Line"),
		)

	excipients = [row for row in flagged if groups.get(row.item_code) == "Excipient"]
	if len(excipients) > 1:
		frappe.throw(
			_("Only one Excipient line can be marked Factorizing -- it is the line that absorbs the API assay adjustment. Currently checked: {0}").format(
				", ".join(_("row {0}: {1}").format(row.idx, frappe.bold(row.item_code)) for row in excipients)
			),
			title=_("Multiple Factorizing Excipients"),
		)

	if not excipients:
		# API flagged with no compensator: the assay adjustment would change the
		# batch total with nothing absorbing it. Warn, don't block -- existing
		# BOMs may be saved mid-edit before the excipient line is flagged.
		frappe.msgprint(
			_("Factorizing API lines have no compensating Excipient. Mark exactly one Excipient line as Factorizing, otherwise the assay adjustment will change the batch total."),
			indicator="orange",
			title=_("No Factorizing Excipient"),
		)


RELEASED_STATE = "Released"


def enforce_single_default_bom(doc, event):
    """Guarantee a single default BOM per item, driven by the workflow.

    Native ERPNext maintains the "one default BOM per item" invariant only in
    BOM.manage_default_bom(), which is called exclusively from the submit-time
    hooks (on_submit / on_cancel / on_update_after_submit). In this site BOMs
    are workflow-driven and never submitted -- every workflow state maps to
    docstatus 0 -- so that logic never fires and every BOM keeps is_default=1
    (the field's default value), including drafts. Reimplement the guarantee
    here, keyed off the workflow instead of docstatus:

      * A Released BOM is the active one, so releasing a BOM makes it the sole
        default for its item and points Item.default_bom at it.
      * A non-Released BOM (draft / pending / rejected / inactive) can never be
        the default; this also neutralises the is_default field default of 1 on
        freshly created drafts.
      * When the current default steps down (Released -> Inactive), the default
        is handed to the newest remaining Released BOM, or cleared if none.

    Runs on `validate`, before `prevent_edit_if_released` (a before_save hook)
    syncs is_active, so eligibility is keyed on workflow_state -- the reliable
    signal at this point in the save lifecycle -- not on is_active.
    """
    if not doc.item:
        return

    if doc.workflow_state == RELEASED_STATE:
        # The Released BOM becomes the sole default for its item.
        if not doc.is_default:
            doc.is_default = 1
        _clear_sibling_defaults(doc.item, keep=doc.name)
        _set_item_default(doc.item, doc.name)
        return

    # Non-Released BOMs are never default.
    if doc.is_default:
        doc.is_default = 0

    # If this BOM was the item's default and is now stepping down, hand the
    # default to the newest remaining Released BOM (or clear it entirely).
    if frappe.db.get_value("Item", doc.item, "default_bom") == doc.name:
        _promote_new_default(doc.item, exclude=doc.name)


def _clear_sibling_defaults(item, keep):
    """Uncheck is_default on every BOM of `item` except `keep`."""
    siblings = frappe.get_all(
        "BOM",
        filters={"item": item, "is_default": 1, "name": ["!=", keep or ""]},
        pluck="name",
    )
    for name in siblings:
        frappe.db.set_value("BOM", name, "is_default", 0)


def _set_item_default(item, bom_name):
    if frappe.db.get_value("Item", item, "default_bom") != bom_name:
        frappe.db.set_value("Item", item, "default_bom", bom_name)


def _promote_new_default(item, exclude):
    """Point the item's default at the newest remaining Released BOM, else clear."""
    candidate = frappe.get_all(
        "BOM",
        filters={"item": item, "workflow_state": RELEASED_STATE, "name": ["!=", exclude or ""]},
        order_by="creation desc",
        limit=1,
        pluck="name",
    )
    if candidate:
        _clear_sibling_defaults(item, keep=candidate[0])
        frappe.db.set_value("BOM", candidate[0], "is_default", 1)
        _set_item_default(item, candidate[0])
    else:
        frappe.db.set_value("Item", item, "default_bom", None)


@frappe.whitelist()
def set_as_default(bom):
    """Make a specific Released BOM the default for its item.

    Released BOMs are locked against form edits (see prevent_edit_if_released),
    so is_default cannot be toggled the usual way. This authorised action lets a
    user choose which Released BOM is the default when an item has several (e.g.
    different batch sizes), writing straight to the DB to bypass the edit lock.
    It mirrors the invariant enforced by enforce_single_default_bom. Note the
    choice holds until another BOM is released, which by policy becomes default.
    """
    frappe.only_for(["Manufacturing Manager", "System Manager"])

    info = frappe.db.get_value("BOM", bom, ["item", "workflow_state"], as_dict=True)
    if not info:
        frappe.throw(_("BOM {0} not found").format(frappe.bold(bom)))
    if info.workflow_state != RELEASED_STATE:
        frappe.throw(
            _("Only a Released BOM can be set as default. {0} is {1}.").format(
                frappe.bold(bom), frappe.bold(info.workflow_state or _("Draft"))
            ),
            title=_("BOM Not Released"),
        )

    _clear_sibling_defaults(info.item, keep=bom)
    frappe.db.set_value("BOM", bom, "is_default", 1)
    _set_item_default(info.item, bom)

    return {"item": info.item, "default_bom": bom}


def deactivate_bom():
    doc = frappe.get_all("BOM", filters={"is_active": 1, "workflow_state": "Released"}, fields=["name"])
    if doc:
        for i in doc:
            bom = frappe.get_doc("BOM", i.name)
            item = frappe.get_doc("Item", bom.item)
            if item.custom_category == "R&D":
                bom.is_active = 0
                bom.save()
                frappe.db.commit()
                
def set_bom_version(self, event):
    if self.name and "-" in self.name:
        self.custom_bom_version = self.name.split("-")[-1]
        self.save(ignore_permissions=True)
    
    
                

@frappe.whitelist()
def update_bom_workflow_state(item, category):
    # Permission check for API endpoint
    frappe.only_for(["Manufacturing Manager", "System Manager"])

    bom = frappe.get_all("BOM", filters={"item": item}, fields=["name"])
    if bom:
        for i in bom:
            bom = frappe.get_doc("BOM", i.name)
            if category == "R&D":
                bom.is_active = 0
                bom.save()
                frappe.db.commit()
                frappe.msgprint("BOM is deactivated")
            if category == "Commercial":
                bom.is_active = 1
                bom.save()
                frappe.db.commit()
                frappe.msgprint("BOM is activated")
                
                
@frappe.whitelist()
def get_item_group_items():
    """Get item groups allowed for BOM raw materials from Medo Settings."""
    settings = frappe.get_single("Medo Settings")
    if settings.bom_raw_material_item_groups:
        return [{"name": row.item_group} for row in settings.bom_raw_material_item_groups]
    return []


@frappe.whitelist()
def get_item_group_items1():
    """Get item groups allowed for BOM product (item to manufacture) from Medo Settings."""
    settings = frappe.get_single("Medo Settings")
    if settings.bom_product_item_groups:
        return [{"name": row.item_group} for row in settings.bom_product_item_groups]
    return []                
                
