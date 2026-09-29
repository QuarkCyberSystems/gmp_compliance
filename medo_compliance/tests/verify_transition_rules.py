"""Manual verification for Inventory Status Transition Rule enforcement.

Run with:
    bench --site <site> execute medo_compliance.tests.verify_transition_rules.run

Builds in-memory Inventory Status Change documents (nothing is inserted or
submitted) and checks that validate() / validate_transition_rules() allow and
block the right combinations from the client's transition matrix.
"""

import frappe
from frappe.utils import flt

results = []


def check(label, fn, expect_throw):
    try:
        fn()
        outcome = "no-throw"
    except frappe.ValidationError as e:
        outcome = f"throw: {e}"
    ok = outcome.startswith("throw:") == expect_throw
    results.append(f"{'PASS' if ok else 'FAIL'} | {label} | {outcome[:120]}")
    return ok


def make_isc(item, rows):
    return frappe.get_doc(
        {
            "doctype": "Inventory Status Change",
            "batch_no": None,
            "item": item,
            "table_tixd": rows,
        }
    )


def get_item_in_group(groups):
    return frappe.db.get_value("Item", {"item_group": ["in", groups]}, ["name", "item_group"])


def run():
    api_item = get_item_in_group(["API"])
    semi_item = get_item_in_group(
        ["Semi-finished Blend Fixed BS", "Semi-finished Fixed BS", "Semi-finished Range BS"]
    )
    if not api_item or not semi_item:
        print("Missing test items:", "API item:", api_item, "| Semi-finished item:", semi_item)
        return

    original_get_roles = frappe.get_roles
    try:
        # --- as a QC user ---
        frappe.get_roles = lambda *a, **kw: ["QC", "All", "Guest"]

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 5}])
        check("QC: API Quarantine->Released allowed", doc.validate_transition_rules, expect_throw=False)

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "rejected": 5}])
        check("QC: API Quarantine->Rejected blocked (no rule)", doc.validate_transition_rules, expect_throw=True)

        doc = make_isc(api_item[0], [{"current_status": "Released", "qty": 10, "blocked": 5}])
        check("QC: API Released->Blocked blocked (no rule)", doc.validate_transition_rules, expect_throw=True)

        doc = make_isc(semi_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 5}])
        check(
            f"QC: Semi-finished ({semi_item[1]}) Quarantine->Released denied (QP only)",
            doc.validate_transition_rules,
            expect_throw=True,
        )

        # --- as a QP user ---
        frappe.get_roles = lambda *a, **kw: ["QP", "All", "Guest"]

        doc = make_isc(semi_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 5}])
        check(
            f"QP: Semi-finished ({semi_item[1]}) Quarantine->Released allowed via parent group",
            doc.validate_transition_rules,
            expect_throw=False,
        )

        doc = make_isc(semi_item[0], [{"current_status": "Quarantine", "qty": 10, "blocked": 10}])
        check("QP: Semi-finished Quarantine->Blocked allowed", doc.validate_transition_rules, expect_throw=False)

        # --- as a user with neither role ---
        frappe.get_roles = lambda *a, **kw: ["Stock User", "All", "Guest"]

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 5}])
        check("Stock User: API Quarantine->Released denied", doc.validate_transition_rules, expect_throw=True)

        # --- quantity validation (role independent) ---
        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 6, "blocked": 6}])
        check("Split move exceeding available qty blocked", doc.validate, expect_throw=True)

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 6, "blocked": 4}])
        doc.remarks = "4 kg blocked pending OOS investigation"
        check("Split move within available qty allowed", doc.validate, expect_throw=False)

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "released": -2}])
        check("Negative qty blocked", doc.validate, expect_throw=True)

        # --- mandatory remarks (Rejected / Blocked / Conditional Released) ---
        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "blocked": 5}])
        check("Move to Blocked without remarks blocked", doc.validate, expect_throw=True)

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "blocked": 5}])
        doc.remarks = "OOS investigation INV-123"
        check("Move to Blocked with remarks allowed", doc.validate, expect_throw=False)

        doc = make_isc(api_item[0], [{"current_status": "Quarantine", "qty": 10, "released": 5}])
        check("Move to Released without remarks allowed (not mandatory)", doc.validate, expect_throw=False)
    finally:
        frappe.get_roles = original_get_roles

    verify_quantity_population()
    verify_signature_and_dates()
    verify_expired_to_rejected()

    print("\n".join(results))
    failed = [r for r in results if r.startswith("FAIL")]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")


def verify_quantity_population():
    for ref_dt, label in (("Work Order", "produced"), ("Purchase Receipt", "received")):
        batch = frappe.db.get_value(
            "Batch", {"reference_doctype": ref_dt, "batch_qty": [">", 0]}, "name"
        ) or frappe.db.get_value("Batch", {"reference_doctype": ref_dt}, "name")
        if not batch:
            results.append(f"SKIP | quantities for {label} batch (none found)")
            continue

        doc = frappe.new_doc("Inventory Status Change")
        doc.batch_no = batch
        doc.set_reference_quantities()
        doc.set_customer_details()
        ok = doc.order_quantity is not None and flt(doc.produced_received_qty) >= 0
        results.append(
            f"{'PASS' if ok else 'FAIL'} | quantities for {label} batch {batch}: "
            f"order={doc.order_quantity} produced/received={doc.produced_received_qty} actual={doc.actual_qty}"
        )

    batch = frappe.db.get_value("Batch", {"custom_customer_name": ["is", "set"]}, "name")
    if batch:
        doc = frappe.new_doc("Inventory Status Change")
        doc.batch_no = batch
        doc.set_customer_details()
        ok = bool(doc.customer_number) and bool(doc.customer_name)
        results.append(
            f"{'PASS' if ok else 'FAIL'} | customer details from {batch}: "
            f"number={doc.customer_number} name={doc.customer_name}"
        )
    else:
        results.append("SKIP | customer details (no batch with customer found)")


def verify_signature_and_dates():
    doc = frappe.new_doc("Inventory Status Change")
    doc.set_signature_details()
    ok = doc.username == frappe.session.user and doc.signature_timestamp
    results.append(
        f"{'PASS' if ok else 'FAIL'} | e-signature details: user={doc.username} "
        f"full_name={doc.full_name} ts={doc.signature_timestamp}"
    )

    batch = frappe.db.get_value("Batch", {"disabled": 0}, "name")
    doc = frappe.new_doc("Inventory Status Change")
    doc.batch_no = batch
    doc.retesting_date = "2031-01-31"
    doc.update_batch_dates()
    new_val = str(frappe.db.get_value("Batch", batch, "custom_retesting_date"))
    frappe.db.rollback()
    ok = new_val == "2031-01-31"
    results.append(f"{'PASS' if ok else 'FAIL'} | date write-back to batch {batch}: retesting={new_val}")


def _ledger_status_qty(batch_no):
    """[(status_or_None, qty)] for a batch from the stock-ledger Inventory Status dimension."""
    return frappe.db.sql(
        """
        select nullif(status,'') status, sum(q) qty from (
            select sle.inventory_status status, sle.actual_qty q from `tabStock Ledger Entry` sle
            where sle.batch_no=%(b)s and sle.is_cancelled=0
            union all
            select sle.inventory_status status, sbe.qty q from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
            where sbe.batch_no=%(b)s and sle.is_cancelled=0 and (sle.batch_no is null or sle.batch_no='')
        ) t group by status having sum(q) > 0.0001
        """,
        {"b": batch_no}, as_dict=True,
    )


def verify_expired_to_rejected():
    """Lifecycle move now lands in the stock ledger (Batch Status Balance retired).
    Move a batch's stock to Rejected via system_reclassify, verify, then cancel the
    generated Stock Entries to restore (the reclassification commits, so we self-restore)."""
    from medo_compliance.controller.inventory_status import system_reclassify

    # a batch with classified (non-Rejected) on-hand ledger stock — direct-batch OR bundle-based
    cand = frappe.db.sql(
        """select batch, sum(q) qty from (
              select sle.batch_no batch, sle.actual_qty q from `tabStock Ledger Entry` sle
              where sle.batch_no is not null and sle.batch_no!='' and sle.is_cancelled=0
                and sle.inventory_status not in ('','Rejected')
              union all
              select sbe.batch_no batch, sbe.qty q from `tabStock Ledger Entry` sle
              join `tabSerial and Batch Entry` sbe on sbe.parent=sle.serial_and_batch_bundle
              where sle.is_cancelled=0 and (sle.batch_no is null or sle.batch_no='')
                and sle.inventory_status not in ('','Rejected')
           ) t group by batch having sum(q) > 0.0001 limit 1""",
        as_dict=True,
    )
    cand = [cand[0].batch] if cand else []
    if not cand:
        results.append("SKIP | expired->Rejected move (no classified, non-Rejected batch stock found)")
        return

    batch = cand[0]
    before = {r.status: flt(r.qty) for r in _ledger_status_qty(batch)}
    se_names = system_reclassify(batch, "Rejected")
    after = {r.status: flt(r.qty) for r in _ledger_status_qty(batch)}

    # restore original state
    for n in reversed(se_names or []):
        doc = frappe.get_doc("Stock Entry", n)
        if doc.docstatus == 1:
            doc.flags.from_inventory_status_change = True
            doc.cancel()
    frappe.db.commit()

    non_rejected_after = sum(q for s, q in after.items() if s != "Rejected")
    total_before, total_after = sum(before.values()), sum(after.values())
    ok = non_rejected_after < 0.0001 and abs(total_before - total_after) < 0.0001 and bool(se_names)
    results.append(
        f"{'PASS' if ok else 'FAIL'} | system_reclassify({batch}->Rejected) in ledger: "
        f"before={before} after={after} (restored via SE cancel)"
    )
