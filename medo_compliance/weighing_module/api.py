import frappe
from frappe import _
from frappe.utils import flt
import json

from frappe.model.document import Document
from frappe.model.docstatus import DocStatus
from frappe.auth import LoginManager

#class Api(Document):
    
    # Define a function to update the state based on the is_active checkbox
def update_batch_state(doc, method):
    # Check if is_active checkbox is checked
    if doc.is_active:
        # Update state to 'Release'
        doc.docstatus = 'Released'
    else:
        # Update state to 'Blocked'
        doc.docstatus = 'Blocked'

# Hook the function to the after_save event of the Batch document
def register_batch_hooks():

    #AttributeError: 'MariaDBDatabase' object has no attribute 'after_save'
    #frappe.db.after_save('Batch', update_batch_state)

    try:
        frappe.db.after_save('Batch', update_batch_state)
    except:
        frappe.log_error(frappe.get_traceback(), 'Error')

# Call the hook registration function
#register_batch_hooks()
      
@frappe.whitelist()
def get(name):

    try:
        # select t1.item_code, t1.name, t1.parent, t2.custom_narcotic from `tabBOM Weighted Items` AS t1 JOIN `tabItem` as t2 ON t1.item_code = t2.item_code WHERE t1.parent = 'PO-JOB00130';
        # select count(*) from `tabBOM Weighted Items` WHERE parent = 'PO-JOB00130';

        # BOM-DEMO_BATCH_PRODUCT-001
        values = {'parent': name}
        data = frappe.db.sql("""
            SELECT t1.*, t2.custom_narcotic
            FROM `tabBOM Weighed Items` AS t1 
            JOIN `tabItem` as t2 ON t1.item_code = t2.item_code
            WHERE t1.parent = %(parent)s
        """, values=values, as_dict=1)
        return data

    except Exception as e:
        frappe.log_error(frappe.get_traceback(), 'Error')
        return None
    #tabBOM Weighted Items| _0d1b51abf4a18627  |     

@frappe.whitelist()
def get_batches_by_item(item_code=None) :
    """ Return all batches belong to a particulat item """
    return frappe.db.get_list('Batch', filters={
            'item': ['=', item_code]
        })
	# SELECT name, item  FROM tabBatch WHERE item = 'nl_2949';


@frappe.whitelist()
def validate_batch(work_order=None) :
    """ Validate batch number """
    try :
        if not work_order:
            return None

        # Validate work_order exists
        if not frappe.db.exists("Work Order", work_order):
            frappe.throw(_("Work Order {0} does not exist").format(work_order))

        query = """
        SELECT
            se.name AS `Stock Entry`,
            sed.item_code AS `Item Code`,
            sbe.qty AS QTY,
            sed.uom AS UoM,
            sed.batch_no AS `Batch No`,
            sed.serial_no AS `Serial No`,
            sed.serial_and_batch_bundle AS `Batch Bundle`,
            sbe.warehouse AS Wrehouse
        FROM
            `tabStock Entry` se
        JOIN
            `tabStock Entry Detail` sed ON se.name = sed.parent
        JOIN
            `tabSerial and Batch Bundle` sbb ON sed.serial_and_batch_bundle = sbb.name
        JOIN
            `tabSerial and Batch Entry` sbe ON sbb.name = sbe.parent
        WHERE
            se.work_order = %(work_order)s
        """

        results = frappe.db.sql(query, {"work_order": work_order}, as_dict=True)

        return results

    except Exception as e:
        frappe.log_error(frappe.get_traceback(), 'Error')
        return None

# https://erpnext.medochemie.com/api/method/medochemie.weighting_module.api.get_batches_by_item?item_code=nl_2949

@frappe.whitelist()
def custom_get_item(item_code) :
    out = frappe._dict()
    out =frappe.db.get_list('Batch', filters={'item_code': ['=', item_code]}) or frappe._dict()

	#doc = frappe.get_cached_doc("Item", item_code)
    out.update(out.as_dict())

    return out

@frappe.whitelist()
def get_weighing_operations():
    """Operations configured in Medo Settings on which the 'Start Weighing' button appears.
    An empty list means 'not configured' -> the client falls back to the name heuristic."""
    return frappe.get_all(
        "Weighing Operation",
        filters={"parenttype": "Medo Settings", "parentfield": "weighing_operations"},
        pluck="operation",
    )


@frappe.whitelist()
def get_weighing_scales():
    """Active weighing scales with their capacity bounds, for the dispensing station's
    scale selector + capacity check (spec: the scale is selected by the quantities to be
    dispensed; if it can't accept the kg, the system errors and asks to change scale)."""
    # The scale master lived in the retired 'medochemie' app and was not moved with the console.
    # Without it the station skips the capacity check (see check_scale_capacity) instead of failing.
    if not frappe.db.exists("DocType", "Weighing Scale Configuration Entry"):
        return []
    return frappe.get_all(
        "Weighing Scale Configuration Entry",
        filters={"active": 1},
        fields=["name", "balance_name", "lower_bound", "upper_bound", "uom_in_display"],
        order_by="balance_name asc",
    )


@frappe.whitelist()
def get_narcotic_approver_users():
    users = frappe.get_all("Has Role", filters={"role": "Narcotic Approver"}, fields=["parent as user"])
    user_list = [user.user for user in users]
    return user_list


@frappe.whitelist()
def record_narcotic_signature(job_card_name=None, item_code=None, work_order=None, qty=None,
                              approver_user=None, password=None):
    """Second-operator electronic signature, required before a narcotic material may be
    dispensed (spec: the system identifies the material as narcotic; a second operator must
    confirm material/qty/WO and provide an e-signature before the first operator proceeds).

    The approver must hold the Narcotic Approver role, must NOT be the operator running the
    station, and must re-authenticate with their password. An auditable Signature Log entry
    is written as the e-signature."""
    from frappe.utils.password import check_password

    operator = frappe.session.user
    if approver_user == operator:
        frappe.throw(_("The narcotic approver must be a second operator, not the dispensing operator."))

    if approver_user not in get_narcotic_approver_users():
        frappe.throw(_("User {0} is not authorised to approve narcotic dispensing.").format(approver_user))

    # Re-authenticate the approver (the electronic signature). Raises on wrong password.
    try:
        check_password(approver_user, password)
    except frappe.AuthenticationError:
        frappe.throw(_("Invalid password for {0}. Signature not recorded.").format(approver_user))

    full_name = frappe.db.get_value("User", approver_user, "full_name")
    email = frappe.db.get_value("User", approver_user, "email") or approver_user
    emp = frappe.db.get_value(
        "Employee", {"user_id": approver_user}, ["designation", "department"], as_dict=True
    ) or frappe._dict()

    # Anchor the signature to the Job Card (legacy) or the Work Order (bypass -- no Job Card).
    ref_dt, ref_dn = ("Job Card", job_card_name) if job_card_name else ("Work Order", work_order)
    sig = frappe.new_doc("Signature Log")
    sig.update({
        "datetime_tthx": frappe.utils.now_datetime(),
        "user": approver_user,
        "full_name": full_name,
        "email": email,
        "job_title": emp.get("designation"),
        "department": emp.get("department"),
        "dt": ref_dt,
        "dn": ref_dn,
        "activity": _(
            "Narcotic dispensing approved: item {0}, qty {1}, Work Order {2}, dispensed by {3}."
        ).format(item_code, qty, work_order, operator),
    })
    sig.insert(ignore_permissions=True)
    return {"ok": True, "signature": sig.name, "approver_name": full_name or approver_user}

@frappe.whitelist()
def custom_get_bom(bom_name):

    values = {'parent': bom_name}
    # SELECT t1.name, t1.owner, t1.idx, t1.item_code, t1.item_name, t1.description, t1.qty, t1.uom, t2.custom_narcotic AS narcodic, t2.custom_flameable AS flameable 
    #   FROM `tabBOM Item` AS t1 
    #       JOIN `tabItem` AS t2 ON t1.item_code = t2.name  
    #           WHERE t1.parent = 'BOM-DEMO_BATCH_PRODUCT-001' AND t1.docstatus = 1;



    #data = frappe.db.sql("""
     #   SELECT t1.name, t1.owner, t1.idx, t1.item_code, t1.item_name, t1.description, t1.qty, t1.uom, t2.custom_narcotic AS narcodic, t2.custom_flameable AS flameable 
      #  FROM `tabBOM Item` AS t1  
       # JOIN `tabItem` as t2 ON t1.item_code = t2.item_code
       # WHERE t1.parent = %(parent)s AND t1.docstatus = 1;
    #""", values=values, as_dict=1)

    # t2.custom_flameable AS flameable 

    data = frappe.db.sql("""
        SELECT t1.name, t1.idx, t1.item_code, t1.item_name, t1.description, t1.qty, t1.uom, t2.custom_storage_location AS storage_abstract_location
        FROM `tabBOM Item` AS t1 
        JOIN `tabItem` AS t2 
                        ON t1.item_code = t2.item_code
        WHERE t1.parent = %(parent)s AND t1.docstatus = 1;
    """, values=values, as_dict=1)

    return data

@frappe.whitelist()
def execute_employee_peer_user(user_id):
    # Define your SQL query with a placeholder for the user ID
    sql_query = """
        SELECT t1.name, t1.first_name, t1.last_name, t1.user_id
        FROM `tabEmployee` AS t1
        JOIN `tabUser` AS t2 ON t1.user_id = t2.name
        WHERE user_id=%s
    """
    
    #sql_query = """SELECT t1.name, t1.first_name, t1.last_name FROM `tabEmployee` AS t1 WHERE t1.user_id=%s"""
    # Execute the SQL query with the provided user ID
    result = frappe.db.sql(sql_query, (user_id,), as_dict=True)
    return result

# REMOVED: execute_sql_query - Arbitrary SQL execution is a critical security vulnerability
# If you need specific queries, create dedicated whitelisted functions with parameterized queries


@frappe.whitelist()
def test():
    return 'this is test ...'

@frappe.whitelist()
def save_weighted_items(job_card_name, weighted_items_data=None):
    """Save weighted items to a job card"""
    # Permission check for API endpoint
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])

    response = {'success': False, 'message': '', 'job_card': None, 'error': None}

    try:
        # Validate job card exists
        if not frappe.db.exists("Job Card", job_card_name):
            frappe.throw(_("Job Card {0} does not exist").format(job_card_name))

        # Validate JSON data
        if not weighted_items_data:
            frappe.throw(_("weighted_items_data is required"))

        job_card = frappe.get_doc("Job Card", job_card_name)
        # Fetch existing child table entries associated with the job card
        existing_items = {item.item_code: item for item in job_card.custom_bom_list}
        
        try:
            obj_weighted_items_data = json.loads(weighted_items_data)
            if not isinstance(obj_weighted_items_data, list):
                frappe.throw(_("weighted_items_data must be a list"))
        except json.JSONDecodeError:
            frappe.throw(_("Invalid JSON in weighted_items_data"))


        #response['job_card'] = obj_weighted_items_data
        #response['success'] = True
        #return response
    
        for data in obj_weighted_items_data:
            existing_item =  existing_items.get(data.get('item_code'))
            
            if existing_item:
                # Update existing record
                existing_item.weighted_qty = data.get('weighted_qty')
                response['job_card'] = existing_item.as_dict()
                response['success'] = True
            else:
                # Insert new record
                child_table = job_card.custom_bom_list.append("weighted_items", {})
                child_table.item_code = data.get('item_code')
                child_table.item_name = data.get('item_name')
                child_table.qty = data.get('qty')
                child_table.weighted_qty = data.get('weighted_qty')
                response['job_card'] = child_table.as_dict()
                response['success'] = True
                
            try:
                # Save the parent document after each child entry operation
                job_card.save()
            except Exception as e:
                response['job_card'] = None
                response['success'] = False
                response['error'] = str(e)
                return response

        return response
    except Exception as e:
        frappe.log_error(frappe.get_traceback(), 'Error')
        response['error'] = frappe.get_traceback()
        return response


# ============================================================================
# Weighing Scale Integration APIs
# ============================================================================

def _bom_dispensing_tolerance(bom_no):
    """{item_code: dispensing tolerance %} for a BOM's materials that define one
    (BOM Item.custom_dispensing_toleranc). Callers apply the 1% default via .get(item, 1.0)."""
    out = {}
    if not bom_no:
        return out
    for bi in frappe.get_all(
        "BOM Item",
        filters={"parent": bom_no},
        fields=["item_code", "custom_dispensing_toleranc"],
    ):
        if bi.custom_dispensing_toleranc:
            out[bi.item_code] = flt(bi.custom_dispensing_toleranc)
    return out


def _wo_weighing_items(work_order, weighted_by_item=None):
    """Build the console's material list from a Work Order's required items: ONE entry per
    MATERIAL. A multi-batch split item (several required_items rows, one planned lot each)
    is aggregated -- required/transferred are summed across its rows and the plan is carried
    as `planned_lots` [{batch_no, qty}] for operator guidance. The console weighs a material
    in passes (one per drum) regardless of how the plan was split, so execution needs no
    per-row model; per-row accounting lives in transferred_qty attribution (work_order.py).
    `weighted_by_item` optionally supplies the Job Card's recorded weighed total per item
    (legacy path); the WO-anchored path relies on transferred_qty (Stock-Entry-backed)."""
    weighted_by_item = weighted_by_item or {}
    bom_tolerance = _bom_dispensing_tolerance(work_order.bom_no)

    # Materials are weighed out of the Weighing Room (route is_weighing_step stage) once move ②
    # has placed them there; fall back to the required-item source warehouse if no route configured.
    from medo_compliance.controller.dispensing import weighing_stage_warehouse
    weighing_wh = weighing_stage_warehouse()

    items, by_code = [], {}
    for item in work_order.required_items:
        entry = by_code.get(item.item_code)
        if entry is None:
            is_narcotic = frappe.db.get_value("Item", item.item_code, "custom_narcotic") or 0
            entry = {
                "item_code": item.item_code,
                "item_name": item.item_name,
                "qty": 0.0,
                "uom": item.stock_uom or frappe.db.get_value("Item", item.item_code, "stock_uom"),
                "tolerance": bom_tolerance.get(item.item_code, 1.0),
                "narcotic": int(is_narcotic),
                "warehouse": weighing_wh or item.source_warehouse,
                "transferred_qty": 0.0,
                "required_qty": 0.0,
                "weighted_qty": flt(weighted_by_item.get(item.item_code, 0)),
                # ledger precision for the client: the accept gate must judge the ROUNDED reading
                "qty_precision": _se_qty_precision(),
                # the WO's planned lots for this material (multi-batch split), for display
                "planned_lots": [],
            }
            by_code[item.item_code] = entry
            items.append(entry)
        entry["qty"] = flt(entry["qty"]) + flt(item.required_qty)
        entry["required_qty"] = flt(entry["required_qty"]) + flt(item.required_qty)
        # transferred_qty is per-row (batch-attributed); the material's progress is the sum
        entry["transferred_qty"] = flt(entry["transferred_qty"]) + flt(item.transferred_qty)
        if item.get("custom_batch"):
            entry["planned_lots"].append({"batch_no": item.custom_batch, "qty": flt(item.required_qty)})
    return items


@frappe.whitelist()
def get_weighing_items(job_card_name=None, work_order=None):
    """Materials to weigh for a Work Order.

    WO-anchored (Dispensing Queue bypass): pass `work_order` -- the list is built straight from
    the Work Order, no Job Card touched. Legacy (Job Card): pass `job_card_name` -- the WO's
    materials are mirrored into the Job Card's custom_bom_list (kept for resume state)."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])

    # WO-anchored path -- no Job Card involved.
    if work_order and not job_card_name:
        if not frappe.db.exists("Work Order", work_order):
            frappe.throw(_("Work Order {0} does not exist").format(work_order))
        return _wo_weighing_items(frappe.get_doc("Work Order", work_order))

    # Legacy Job Card path.
    if not frappe.db.exists("Job Card", job_card_name):
        frappe.throw(_("Job Card {0} does not exist").format(job_card_name))

    job_card = frappe.get_doc("Job Card", job_card_name)
    if not job_card.work_order:
        return []
    wo = frappe.get_doc("Work Order", job_card.work_order)

    # Mirror the WO materials into custom_bom_list (resume state) for any that are missing --
    # one line per MATERIAL (a multi-batch split's rows share one console line, so track the
    # appended code to not add a split item twice).
    existing_codes = {x.item_code for x in job_card.custom_bom_list}
    for item in wo.required_items:
        if item.item_code not in existing_codes:
            existing_codes.add(item.item_code)
            job_card.append("custom_bom_list", {
                "item_code": item.item_code,
                "item_name": item.item_name,
                "qty": item.required_qty,
                "uom": item.stock_uom or frappe.db.get_value("Item", item.item_code, "stock_uom"),
                "weighted_qty": 0,
            })
    if job_card.custom_bom_list:
        job_card.flags.ignore_validate_update_after_submit = True
        job_card.save()

    weighted_by_item = {x.item_code: x.weighted_qty for x in job_card.custom_bom_list}
    return _wo_weighing_items(wo, weighted_by_item)


@frappe.whitelist()
def get_batch_suggestions(item_code, warehouse=None, work_order=None):
    """Batches usable for dispensing, in FEFO order (earliest expiry first).

    When `work_order` is given and that WO has material reserved in the weighing room for this item
    (the normal dispensing-station flow -- it was Moved to Weighing first), ONLY those reserved
    batches are offered: the picker can't stray onto another WO's drum sitting in the shared room
    (which the weigh-out would otherwise happily consume), and whatever usable status was carried
    into the room (Released / Conditional Released) is honoured implicitly. Falls back to the
    physical usable-status stock in `warehouse` when there is no reservation -- e.g. a Job Card
    weighed directly, without the Move-to-Weighing step.

    `available_qty` is the usable qty (the WO's reserved share, or the item's usable-status qty in
    `warehouse`), not the batch's gross quantity."""
    from medo_compliance.controller.inventory_status import (
        releasable_qty, enforcement_mode, usable_statuses,
    )

    if not item_code:
        return []

    # Dispensing-station flow: offer only what THIS Work Order reserved in the weighing room.
    if work_order:
        from medo_compliance.controller.weighing_reservation import wo_reserved_batches
        reserved = wo_reserved_batches(work_order, item_code)
        if reserved:
            return [
                {"name": b["batch_no"], "expiry_date": b["expiry_date"],
                 "available_qty": b["qty"], "batch_qty": b["qty"]}
                for b in reserved
            ]

    # Fallback: physical usable-status stock in the warehouse. Use the item's usable statuses
    # (Released + Conditional Released, plus Quarantine for flagged items) -- the same policy the
    # consumption guard and the queue apply -- so Conditional-Released staged material, which the
    # queue already counts as ready, isn't hidden from the picker.
    statuses = usable_statuses(item_code)
    # Until enforcement is fully on, also show not-yet-classified legacy stock so the dropdown
    # doesn't go empty mid-migration. Blocked/Rejected are never shown.
    include_unclassified = enforcement_mode() != "Enforce"
    today = frappe.utils.nowdate()

    batches = frappe.get_all(
        "Batch",
        filters={"item": item_code, "disabled": 0},
        fields=["name", "expiry_date", "manufacturing_date"],
        order_by="expiry_date asc, manufacturing_date asc",
    )

    result = []
    for batch in batches:
        if batch.expiry_date and str(batch.expiry_date) < today:
            continue  # skip expired
        qty = releasable_qty(batch.name, warehouse, statuses, include_unclassified=include_unclassified)
        if qty > 0.0001:
            batch["available_qty"] = qty
            batch["batch_qty"] = qty  # key used by the dropdown label
            result.append(batch)
    return result


def _guard_over_dispense(work_order, item_code, weighted_qty):
    """Server-side GMP guard (the client tolerance bar is advisory only): a weigh must be
    positive and must not push the material's cumulative issued qty past the UPPER dispensing
    tolerance bound (required x (1 + tol%)). Blocks over-dispense reaching the API regardless
    of the UI."""
    if flt(weighted_qty) <= 0:
        frappe.throw(_("Weighed quantity must be greater than zero."))
    rows = frappe.get_all(
        "Work Order Item", filters={"parent": work_order, "item_code": item_code},
        fields=[{"SUM": "required_qty", "as": "req"}, {"SUM": "transferred_qty", "as": "trans"}],  # v16: no SQL-function strings
    ) or [{}]
    required = flt(rows[0].get("req"))
    already = flt(rows[0].get("trans"))
    if required <= 0:
        return
    tol = flt(_bom_dispensing_tolerance(frappe.db.get_value("Work Order", work_order, "bom_no")).get(item_code, 1.0))
    upper = required * (1 + tol / 100.0)
    if already + flt(weighted_qty) - upper > 1e-6:
        frappe.throw(_(
            "Over-dispense blocked for {0}: {1} already issued + {2} would exceed the upper "
            "tolerance bound {3} (required {4} +{5}%).").format(
            frappe.bold(item_code), flt(already), flt(weighted_qty), flt(upper), flt(required), tol))


@frappe.whitelist()
def save_weighed_item(job_card_name=None, item_code=None, batch_no=None, weighted_qty=None,
                      target_qty=None, tolerance_status="passed", scale_id=None, work_order=None):
    """Record one weighed material AND immediately dispense it (per-material flow): a 'Material
    Transfer for Manufacture' Stock Entry is posted for just this material (weighing room -> WIP),
    drawing down the Released inventory-status dimension and bumping the Work Order Item's
    transferred_qty so the material is locked from re-weighing.

    WO-anchored (bypass): pass `work_order` -- no Job Card is touched; the dispensed record lives
    entirely on the Stock Entry. Legacy: pass `job_card_name` -- the running weighed total is also
    accumulated on the Job Card's custom_bom_list. Returns the Stock Entry."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])

    # Round the scale reading to the Stock Entry qty precision UP FRONT: the entry consumes
    # flt(qty, precision), so freeing/recording the raw reading would leave a rounding sliver
    # ("negative stock of quantity -0.0001...") between the reservation and the consumption.
    weighted_qty = flt(weighted_qty, _se_qty_precision())

    # Resolve the Work Order (and whether we keep Job Card state).
    if work_order and not job_card_name:
        if not frappe.db.exists("Work Order", work_order):
            frappe.throw(_("Work Order {0} does not exist").format(work_order))
        wo_name = work_order
        job_card = None
    else:
        if not frappe.db.exists("Job Card", job_card_name):
            frappe.throw(_("Job Card {0} does not exist").format(job_card_name))
        job_card = frappe.get_doc("Job Card", job_card_name)
        wo_name = job_card.work_order

    _guard_over_dispense(wo_name, item_code, weighted_qty)

    if job_card is not None:
        # Legacy: accumulate the weighed qty across passes on the Job Card line (multi-batch weighs
        # one line drum-by-drum; each pass's own batch + qty is captured immutably on its Stock Entry).
        row = next((r for r in job_card.custom_bom_list if r.item_code == item_code), None)
        if not row:
            frappe.throw(_("Item {0} not found in Job Card").format(item_code))
        row.weighted_qty = flt(row.weighted_qty) + flt(weighted_qty)
        row.batch_no = batch_no
        job_card.flags.ignore_validate_update_after_submit = True
        job_card.save()

    # Dispense THIS pass now (its own per-batch stock movement + audit).
    se_name = _transfer_one_material(wo_name, item_code, weighted_qty, batch_no)

    # Authoritative cumulative dispensed = what has actually posted to WIP for this material (summed
    # across the WO item's rows). The console uses this to decide whether the material is complete.
    transferred = flt((frappe.db.get_all(
        "Work Order Item",
        filters={"parent": wo_name, "item_code": item_code},
        fields=[{"SUM": "transferred_qty", "as": "t"}],  # v16: no SQL-function strings
    ) or [{}])[0].get("t") or 0)
    return {"success": True, "error": None, "stock_entry": se_name,
            "weighted_qty": (flt(row.weighted_qty) if job_card is not None else transferred),
            "transferred_qty": transferred}


def _se_qty_precision():
    """Precision the stock ledger actually binds (Stock Entry Detail.transfer_qty; derived
    live from System Settings float_precision unless a property setter overrides it). Every
    quantity we free/record must be rounded to it FIRST -- otherwise the entry consumes a
    rounding sliver more than the reservation freed and dies on the negative-batch check.
    Single source of truth: medo_compliance.controller.qty_precision."""
    from medo_compliance.controller.qty_precision import ledger_precision
    return ledger_precision()


def _bindable_batch_qty(batch_no, warehouse, item_code):
    """The batch qty a stock movement can actually bind in `warehouse` as ERPNext's outward
    bundle validation sees it. get_batch_qty nets active Stock Reservation Entries only when
    item_code is passed (get_reserved_batches_for_sre filters on it), so called AFTER
    reduce_for_weighing it returns exactly the freed-plus-unreserved qty the dispense entry
    may consume."""
    from erpnext.stock.doctype.batch.batch import get_batch_qty

    return flt(get_batch_qty(batch_no=batch_no, warehouse=warehouse, item_code=item_code) or 0)


def _transfer_one_material(work_order, item_code, weighted_qty, batch_no):
    """Post a 'Material Transfer for Manufacture' Stock Entry for a single material with its
    actual weighed qty + dispensed batch. Returns the Stock Entry name, or None if the
    material is already fully transferred (make_stock_entry returns no pending row for it)."""
    from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry
    from medo_compliance.controller.inventory_status import dominant_usable_status

    if not work_order:
        frappe.throw(_("Work Order is required to dispense a material."))

    # SE-precision rounding first, so the freed reservation qty == the consumed qty exactly.
    weighted_qty = flt(weighted_qty, _se_qty_precision())

    se = frappe.get_doc(make_stock_entry(work_order, "Material Transfer for Manufacture"))
    match = [r for r in se.items if r.item_code == item_code]
    if not match:
        return None  # nothing pending -> already transferred

    row = match[0]
    row.qty = flt(weighted_qty)
    # ③: consume out of the Weighing Room (where move ② placed the material), not the original
    # required-item source warehouse. Destination stays the WO's wip_warehouse (set by make_stock_entry).
    from medo_compliance.controller.dispensing import weighing_stage_warehouse
    weighing_wh = weighing_stage_warehouse()
    if weighing_wh:
        row.s_warehouse = weighing_wh
    if batch_no:
        row.use_serial_batch_fields = 1
        row.batch_no = batch_no
        row.serial_and_batch_bundle = None
        status = dominant_usable_status(batch_no, row.s_warehouse, item_code) or "Released"
        row.inventory_status = status
        row.to_inventory_status = status

    # Physical check first: the weighed qty must exist in the weighing room for this batch.
    # Otherwise ERPNext fails with a raw inventory-dimension "Negative Stock" error (FAL #11).
    # A rounding sliver is left to the clamp below.
    if batch_no:
        from erpnext.stock.doctype.batch.batch import get_batch_qty
        from medo_compliance.controller.qty_precision import cover_eps as _cover
        in_room = flt(get_batch_qty(batch_no=batch_no, warehouse=row.s_warehouse) or 0)
        if flt(weighted_qty) - in_room > _cover(weighted_qty):
            frappe.throw(
                _("Only {0} {1} of batch {2} is in {3}, but {4} was weighed. Move more of this "
                  "material from staging, or weigh at most {0}.").format(
                    frappe.bold(flt(in_room, 3)), row.uom or row.stock_uom or "",
                    frappe.bold(batch_no), row.s_warehouse, frappe.bold(flt(weighted_qty, 3))),
                title=_("Not enough in the weighing room"),
            )

    # ③ Draw down this WO's weighing reservation by the weighed qty BEFORE consuming. The reserved
    # stock is otherwise invisible to the weigh -- ERPNext's batch auto-fetch nets out the
    # reservation, so a WO can't consume its OWN reserved material ("Available qty < Required Qty").
    # Bumping the per-batch delivered_qty first frees exactly the weighed qty (like a Delivery Note
    # draws down a Sales Order reservation). Atomic: rolls back with the move if it fails.
    from medo_compliance.controller.weighing_reservation import reduce_for_weighing
    reduce_for_weighing(work_order, item_code, batch_no, weighted_qty)

    # Rounding-sliver clamp (belt-and-braces on top of the up-front precision rounding): if the
    # drum's bindable qty is a residue short of the weigh (e.g. the moved qty itself was stored
    # at a coarser precision), consume exactly what is bindable rather than dying on ERPNext's
    # negative-batch check. A real overshoot is left to the stock validation.
    if batch_no:
        from medo_compliance.controller.qty_precision import cover_eps, ledger_floor
        bindable = _bindable_batch_qty(batch_no, row.s_warehouse, item_code)
        eps = cover_eps(weighted_qty)
        if bindable > 0 and flt(row.qty) > bindable and flt(row.qty) - bindable <= eps:
            row.qty = ledger_floor(bindable)  # floor: never past bindable
            row.transfer_qty = flt(row.qty) * flt(row.conversion_factor or 1)

    se.set("items", [row])

    # Per-material flow caveat: every weighed material is its OWN Material Transfer for Manufacture,
    # and ERPNext SUMS each SE's fg_completed_qty into the Work Order's
    # material_transferred_for_manufacturing. make_stock_entry defaults fg_completed_qty to
    # (qty - produced_qty) = the FULL WO qty during dispensing, so N materials would inflate it to
    # N x qty (and trip StockOverProductionError once it exceeds qty + overproduction allowance).
    # Cap it to the FG still un-transferred so the running total tops out at the WO qty: the first
    # material carries the qty, the rest carry 0 (0 is a valid fg_completed_qty for this purpose).
    wo_qty, mtfm = frappe.db.get_value(
        "Work Order", work_order, ["qty", "material_transferred_for_manufacturing"]
    )
    se.fg_completed_qty = max(0.0, flt(wo_qty) - flt(mtfm))

    se.insert(ignore_permissions=True)
    se.submit()

    # Manufacturing date = the date dispensing starts (spec): this weigh ③ posts a Material Transfer
    # for Manufacture, so (re)derive the finished-good batch's mfg / expiry from the FIRST such
    # dispense and propagate to the WO. Corrects the release-day placeholder set at batch creation.
    from medo_compliance.controller.dispensing import set_fg_batch_mfg_from_dispense
    set_fg_batch_mfg_from_dispense(work_order)
    return se.name


def _wo_all_within_lower_tolerance(wo):
    """List of item codes NOT yet issued to WIP up to their LOWER dispensing tolerance bound.
    A material is fully dispensed once transferred_qty reaches required x (1 - tol%) -- NOT the
    exact required qty (the weighed qty is a real scale reading within +/- tolerance)."""
    tolerance = _bom_dispensing_tolerance(wo.bom_no)
    pending = []
    for d in wo.required_items:
        tol = flt(tolerance.get(d.item_code, 1.0))
        lower_bound = flt(d.required_qty) * (1 - tol / 100.0)
        if flt(d.transferred_qty) + 1e-6 < lower_bound:
            pending.append(d.item_code)
    return pending


@frappe.whitelist()
def complete_weighing(job_card_name=None, start_time=None, end_time=None, work_order=None):
    """Finalize dispensing for a Work Order: with the per-material flow each Accept Weight already
    posted its own Material Transfer for Manufacture, so this only verifies every material has been
    issued to WIP within its lower tolerance bound.

    WO-anchored (bypass): pass `work_order` -- no Job Card is completed (there is none); dispensing
    completeness IS the finish gate (the operator then declares the produced qty). Legacy: pass
    `job_card_name` -- the weighing Job Card is stamped with the start/stop time and submitted."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])

    # WO-anchored path -- no Job Card.
    if work_order and not job_card_name:
        if not frappe.db.exists("Work Order", work_order):
            frappe.throw(_("Work Order {0} does not exist").format(work_order))
        wo = frappe.get_doc("Work Order", work_order)
        pending = _wo_all_within_lower_tolerance(wo)
        if pending:
            frappe.throw(_("Under-dispensed below tolerance — not yet issued to production: {0}").format(", ".join(pending)))
        frappe.msgprint(_("Weighing complete for Work Order {0} — declare the produced qty to finish.").format(wo.name))
        return {"success": True, "error": None, "job_card": None, "work_order": wo.name}

    # Legacy Job Card path.
    if not frappe.db.exists("Job Card", job_card_name):
        frappe.throw(_("Job Card {0} does not exist").format(job_card_name))

    job_card = frappe.get_doc("Job Card", job_card_name)
    if not job_card.work_order:
        frappe.throw(_("Job Card {0} is not linked to a Work Order.").format(job_card_name))

    unweighed = [r.item_code for r in job_card.custom_bom_list if not r.weighted_qty or r.weighted_qty <= 0]
    if unweighed:
        frappe.throw(_("The following items are not weighed: {0}").format(", ".join(unweighed)))

    wo = frappe.get_doc("Work Order", job_card.work_order)
    pending = _wo_all_within_lower_tolerance(wo)
    if pending:
        frappe.throw(_("Under-dispensed below tolerance — not yet issued to production: {0}").format(", ".join(pending)))

    # Complete the weighing Job Card itself: record the operation start/stop time and submit it so
    # it reads Completed (the material was already issued to WIP per-material above).
    _complete_job_card(job_card, start_time, end_time)

    frappe.msgprint(_("Weighing complete — Job Card {0} marked Completed for Work Order {1}.").format(
        job_card.name, wo.name))
    return {"success": True, "error": None, "job_card": job_card.name, "status": job_card.status}


def _complete_job_card(job_card, start_time=None, end_time=None):
    """Log the weighing operation's start/stop time on the Job Card and submit it, so the operation
    reads Completed. One time log spans the operation and completes its full qty -- ERPNext requires
    a non-empty time_logs table and total_completed_qty == for_quantity to submit, and derives
    actual_start_date / actual_end_date from the logs. Idempotent: a submitted card is left as-is.

    This mirrors the Job Card form's own 'Complete Job' path, so the same validations apply (e.g. a
    time-overlap against another card on the busy weighing workstation will surface as an error)."""
    from frappe.utils import now_datetime, get_datetime
    from erpnext.manufacturing.doctype.job_card.job_card import time_diff_in_minutes

    if job_card.docstatus == 2:
        frappe.throw(_("Job Card {0} is cancelled and cannot be completed.").format(job_card.name))
    if job_card.docstatus == 1:
        return  # already submitted -> already Completed

    end = get_datetime(end_time) if end_time else now_datetime()
    start = get_datetime(start_time) if start_time else end
    if start > end:
        frappe.throw(_("Weighing start time must be on or before the end time."))

    employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
    job_card.append("time_logs", {
        "from_time": start,
        "to_time": end,
        "completed_qty": flt(job_card.for_quantity),
        "time_in_mins": time_diff_in_minutes(end, start),
        "employee": employee,
    })
    job_card.submit()


@frappe.whitelist()
def print_weighing_label(job_card_name=None, item_code=None, batch_no=None, weighted_qty=None,
                         copies=3, reprint_reason=None, work_order=None, stock_entry=None):
    """Record + generate the dispensing/weighing label for a weighed material.

    Every print is recorded in the Label Print Ledger via the central gateway (one row per
    copy; default 3, per spec), so prints are auditable and reprints require a reason.

    Set identity: each weighed pass posts its OWN dispense Stock Entry, so when the client
    passes it, the label set references that Stock Entry — weighing a SECOND drum of the same
    batch is then a new set, not a false 'reprint' that would supersede the first drum's
    still-valid labels. Without a stock_entry the set anchors to the Work Order (bypass) or
    Job Card (legacy)."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])

    # Resolve the WO the weigh belongs to.
    if work_order and not job_card_name:
        if not frappe.db.exists("Work Order", work_order):
            frappe.throw(_("Work Order {0} does not exist").format(work_order))
        wo_name = work_order
        ref_doctype, ref_name = "Work Order", work_order
    else:
        if not frappe.db.exists("Job Card", job_card_name):
            frappe.throw(_("Job Card {0} does not exist").format(job_card_name))
        wo_name = frappe.db.get_value("Job Card", job_card_name, "work_order")
        ref_doctype, ref_name = "Job Card", job_card_name

    # Per-pass set identity: the dispense Stock Entry of this weighed container. When given,
    # the posted entry is the source of truth for WHAT was weighed, by whom and when -- the
    # console's on-screen state may already have moved on to the next material/drum.
    weighed_at = frappe.utils.now()
    weighed_by_user = frappe.session.user
    if stock_entry and frappe.db.exists("Stock Entry", stock_entry):
        ref_doctype, ref_name = "Stock Entry", stock_entry
        pass_row = _dispense_row(stock_entry, item_code)
        if pass_row:
            item_code = pass_row.item_code
            batch_no = pass_row.batch_no or batch_no
            weighted_qty = pass_row.qty
            weighed_at = str(pass_row.creation)
            weighed_by_user = pass_row.owner

    work_order_doc = frappe.get_doc("Work Order", wo_name) if wo_name else None
    item = frappe.get_doc("Item", item_code)

    # Processing Deadline (spec: weighing label field; FAL note "add to the raw material
    # master data. If not possible, then weigh date"): weigh date + the RM item's holding
    # time after dispensing (Item.custom_holding_time, days). None when the master data is
    # empty -- the label format then prints the weigh date instead (the doc's fallback).
    holding_days = frappe.utils.cint(item.get("custom_holding_time"))
    processing_deadline = (
        str(frappe.utils.add_days(frappe.utils.getdate(weighed_at), holding_days))
        if holding_days > 0 else None
    )

    # Snapshot of the values to print — stored on the ledger so the label is rendered FROM it.
    sf_old_article = (
        frappe.db.get_value("Item", work_order_doc.production_item, "custom_internal_article_number")
        if work_order_doc else None
    )
    snapshot = {
        "work_order": wo_name,
        "job_card": job_card_name,
        "stock_entry": stock_entry,
        "item_code": item_code,
        "item_name": item.item_name,
        "batch": batch_no,
        "weighed_qty": weighted_qty,
        "uom": item.stock_uom,
        "weighed_by": frappe.get_value("User", weighed_by_user, "full_name") or weighed_by_user,
        "weighed_at": weighed_at,
        "processing_deadline": processing_deadline,
        "production_item": work_order_doc.production_item if work_order_doc else None,
        "production_item_name": work_order_doc.item_name if work_order_doc else None,
        # Batchnummer of the semi-finished product (spec field on the weighing label)
        "fg_batch": work_order_doc.get("custom_assigned_batch") if work_order_doc else None,
        # WO-minutes mockup fields: old article numbers of both items + the supplier's lot
        "sf_old_article_number": sf_old_article,
        "rm_old_article_number": item.get("custom_internal_article_number"),
        "vendor_lot": frappe.db.get_value("Batch", batch_no, "custom_vendor_lot_no") if batch_no else None,
    }

    # Record the label set through the Label Tracker gateway (audited + reprint-controlled),
    # then render the labels FROM the ledger rows.
    from medo_compliance.controller.label_tracker import print_labels, get_label_print_html
    result = print_labels(
        reference_doctype=ref_doctype,
        reference_name=ref_name,
        label_type="Weighing",
        count=int(copies or 3),
        batch=batch_no,
        item_code=item_code,
        work_order=wo_name,
        qty_per=weighted_qty,
        uom=item.stock_uom,
        reprint_reason=reprint_reason,
        mark_rest=0,  # weighing labels are identical copies, not full+rest containers
        data=snapshot,
    )

    return {
        "labels": result.get("labels"),
        "print_html": get_label_print_html(result.get("labels")),
        "label_data": snapshot,
    }


def _dispense_row(stock_entry, item_code=None):
    """The weighed row of a per-pass dispense Stock Entry (one material per entry), with the
    entry's creator/creation as the weigher and weigh time."""
    rows = frappe.db.sql(
        """
        select sed.item_code, sed.batch_no, sed.qty, se.owner, se.creation
        from `tabStock Entry Detail` sed join `tabStock Entry` se on se.name = sed.parent
        where se.name = %s {item_cond}
        order by sed.idx limit 1
        """.format(item_cond="and sed.item_code = %s" if item_code else ""),
        (stock_entry, item_code) if item_code else (stock_entry,),
        as_dict=True,
    )
    return rows[0] if rows else None


@frappe.whitelist()
def print_wo_weighing_labels(work_order):
    """Print the weighing labels for every container weighed on a Work Order (FAL feedback
    #7: labels printed once the WO's weighing is complete).

    Each Accept Weight posted its own 'Material Transfer for Manufacture' from the Weighing
    Room to WIP; each such entry is one weighed container and gets its own label set, built
    from the posted entry. Containers already labelled (e.g. printed right after Accept
    Weight) are skipped, so this never creates a reprint."""
    frappe.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    if not frappe.db.exists("Work Order", work_order):
        frappe.throw(_("Work Order {0} does not exist").format(work_order))

    from medo_compliance.controller.dispensing import weighing_stage_warehouse
    from medo_compliance.controller.label_tracker import get_label_print_html, has_active_labels

    weighing_wh = weighing_stage_warehouse()
    wip_wh = frappe.db.get_value("Work Order", work_order, "wip_warehouse")
    passes = frappe.db.sql(
        """
        select se.name as stock_entry, sed.item_code, sed.batch_no
        from `tabStock Entry` se join `tabStock Entry Detail` sed on sed.parent = se.name
        where se.work_order = %s and se.docstatus = 1
          and se.purpose = 'Material Transfer for Manufacture'
          and sed.s_warehouse = %s and sed.t_warehouse = %s
        order by se.creation, sed.idx
        """,
        (work_order, weighing_wh, wip_wh),
        as_dict=True,
    )

    labels, printed, skipped = [], 0, 0
    for p in passes:
        if has_active_labels("Stock Entry", p.stock_entry, "Weighing", p.batch_no):
            skipped += 1
            continue
        res = print_weighing_label(work_order=work_order, stock_entry=p.stock_entry, item_code=p.item_code)
        labels.extend(res.get("labels") or [])
        printed += 1

    return {
        "printed": printed,
        "skipped": skipped,
        "labels": labels,
        "print_html": get_label_print_html(labels) if labels else None,
    }