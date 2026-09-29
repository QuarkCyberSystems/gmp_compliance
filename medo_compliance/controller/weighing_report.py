"""Weighing Report per Work Order (spec: a dispensing printout requested at weighing completion).

The data already exists -- it is just never printed. Weighing runs through the dispensing queue +
weighing station and SKIPS Job Cards (no time sheets), so the record is assembled entirely from:

  * the per-batch **Material Transfer for Manufacture** Stock Entries -- the immutable weigh-out
    records (which batch, how much, when, by whom). The first entry's timestamp is when weighing
    started, the last is when it ended, and the entry owners are the operators;
  * the Work Order's required items -- the target qty and the per-material dispensing tolerance
    (from the BOM).

`get_weighing_report(work_order)` returns the structured data; it is registered as a Jinja method
(hooks.py) so the "Weighing Report" Print Format on Work Order can render it, and whitelisted so a
button/preview can call it directly. `install()` creates/updates that Print Format idempotently.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, format_datetime, now_datetime


def _dispensing_tolerance(bom_no):
    """{item_code: dispensing tolerance %} for the BOM's materials that define one (else 1%)."""
    out = {}
    if not bom_no:
        return out
    for bi in frappe.get_all(
        "BOM Item",
        filters={"parent": bom_no, "custom_dispensing_toleranc": [">", 0]},
        fields=["item_code", "custom_dispensing_toleranc"],
    ):
        out[bi.item_code] = flt(bi.custom_dispensing_toleranc)
    return out


@frappe.whitelist()
def get_weighing_report(work_order):
    """Assemble the per-Work-Order weighing/dispensing record. Returns a dict with the WO header,
    a per-material table (required vs dispensed vs variance vs tolerance, plus each dispensed batch),
    and the weighing Job Card(s)."""
    wo = frappe.get_doc("Work Order", work_order)
    tol = _dispensing_tolerance(wo.bom_no)

    # Per-batch weigh-out records: each Accept in the weighing station posts one Material Transfer
    # for Manufacture, so these ARE the batch-level dispensing lines.
    passes = {}  # item_code -> [ {batch_no, qty, datetime, operator, stock_entry} ]
    ses = frappe.get_all(
        "Stock Entry",
        filters={"work_order": work_order, "purpose": "Material Transfer for Manufacture", "docstatus": 1},
        fields=["name", "posting_date", "posting_time", "owner"],
        order_by="posting_date asc, posting_time asc",
    )
    # The weighing session is derived ENTIRELY from these Stock Entries (the flow skips Job Cards /
    # time sheets): each Accept posts one, so the first entry's timestamp is when weighing started,
    # the last is when it ended, and the entry owners are the operators.
    session_dts = []
    operators = {}  # user -> full name (dedup, first-seen order)
    for se in ses:
        dt = get_datetime(f"{se.posting_date} {se.posting_time}")
        session_dts.append(dt)
        if se.owner not in operators:
            operators[se.owner] = frappe.db.get_value("User", se.owner, "full_name") or se.owner
        when = format_datetime(dt)
        for it in frappe.get_all(
            "Stock Entry Detail",
            filters={"parent": se.name},
            fields=["item_code", "item_name", "qty", "batch_no", "s_warehouse"],
        ):
            passes.setdefault(it.item_code, []).append({
                "batch_no": it.batch_no,
                "qty": flt(it.qty),
                "datetime": when,
                "operator": operators[se.owner],
                "stock_entry": se.name,
            })

    materials = []
    for r in wo.required_items:
        plist = passes.get(r.item_code, [])
        dispensed = sum(p["qty"] for p in plist)
        req = flt(r.required_qty)
        t = flt(tol.get(r.item_code, 1.0))
        lo, hi = req * (1 - t / 100.0), req * (1 + t / 100.0)
        materials.append({
            "item_code": r.item_code,
            "item_name": r.item_name,
            "uom": r.stock_uom,
            "required_qty": req,
            "tolerance": t,
            "lower": lo,
            "upper": hi,
            "dispensed_qty": dispensed,
            "variance": dispensed - req,
            "within_tolerance": bool(dispensed > 0 and dispensed + 1e-6 >= lo and dispensed - 1e-6 <= hi),
            "passes": plist,
        })

    # Weighing session span + operators, from the Stock Entries above (no Job Card involved).
    started = min(session_dts) if session_dts else None
    ended = max(session_dts) if session_dts else None
    duration_mins = round((ended - started).total_seconds() / 60.0, 1) if (started and ended) else 0.0
    session = {
        "started": format_datetime(started) if started else None,
        "ended": format_datetime(ended) if ended else None,
        "duration_mins": duration_mins,
        "operators": list(operators.values()),
        "entries": len(ses),
    }

    return {
        "work_order": wo.name,
        "production_item": wo.production_item,
        "item_name": wo.item_name,
        "assigned_batch": wo.get("custom_assigned_batch"),
        "qty": flt(wo.qty),
        "uom": wo.stock_uom,
        "bom_no": wo.bom_no,
        "manufacturing_date": wo.get("custom_manufacturing_date"),
        "expiry_date": wo.get("custom_expiry_date"),
        "planned_start_date": wo.planned_start_date,
        "status": wo.get("workflow_state") or wo.status,
        "materials": materials,
        "session": session,
        "printed_on": format_datetime(now_datetime()),
        "printed_by": frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user,
    }


# --- Print Format installer --------------------------------------------------------------------

PRINT_FORMAT_NAME = "Weighing Report"

_HTML = r"""
{%- set r = get_weighing_report(doc.name) -%}
<style>
    .wr-wrap { font-size: 12px; color: #1f2937; }
    .wr-title { font-size: 18px; font-weight: 700; letter-spacing: .5px; margin: 0 0 2px; }
    .wr-sub { color: #6b7280; margin: 0 0 12px; }
    .wr-hdr { width: 100%; border-collapse: collapse; margin-bottom: 14px; }
    .wr-hdr td { padding: 3px 6px; vertical-align: top; }
    .wr-hdr .k { color: #6b7280; width: 130px; }
    .wr-hdr .v { font-weight: 600; }
    table.wr { width: 100%; border-collapse: collapse; margin-bottom: 14px; }
    table.wr th, table.wr td { border: 1px solid #d1d5db; padding: 5px 7px; text-align: left; }
    table.wr th { background: #f3f4f6; font-size: 11px; text-transform: uppercase; letter-spacing: .3px; }
    table.wr td.num { text-align: right; font-variant-numeric: tabular-nums; }
    .wr-ok { color: #047857; font-weight: 600; }
    .wr-bad { color: #b91c1c; font-weight: 600; }
    .wr-batch { color: #4b5563; font-size: 11px; }
    .wr-sign { margin-top: 26px; width: 100%; border-collapse: collapse; }
    .wr-sign td { padding: 26px 6px 4px; border-bottom: 1px solid #9ca3af; width: 33%; }
    .wr-sign .lbl { border: none; padding: 3px 6px 0; color: #6b7280; font-size: 11px; }
    .wr-foot { margin-top: 10px; color: #9ca3af; font-size: 10px; }
</style>
<div class="wr-wrap">
    <div class="wr-title">WEIGHING / DISPENSING REPORT</div>
    <p class="wr-sub">Work Order {{ r.work_order }} &middot; {{ r.status }}</p>

    <table class="wr-hdr">
        <tr>
            <td class="k">Product</td><td class="v">{{ r.production_item }} — {{ r.item_name or "" }}</td>
            <td class="k">Batch No</td><td class="v">{{ r.assigned_batch or "—" }}</td>
        </tr>
        <tr>
            <td class="k">Order Qty</td><td class="v">{{ r.qty }} {{ r.uom or "" }}</td>
            <td class="k">BOM</td><td class="v">{{ r.bom_no or "—" }}</td>
        </tr>
        <tr>
            <td class="k">Mfg Date</td><td class="v">{{ r.manufacturing_date or "—" }}</td>
            <td class="k">Expiry Date</td><td class="v">{{ r.expiry_date or "—" }}</td>
        </tr>
    </table>

    <table class="wr">
        <thead>
            <tr>
                <th>Material</th>
                <th>Required</th>
                <th>Tol.</th>
                <th>Dispensed</th>
                <th>Variance</th>
                <th>Result</th>
                <th>Batches dispensed (qty &middot; time &middot; operator)</th>
            </tr>
        </thead>
        <tbody>
        {% for m in r.materials %}
            <tr>
                <td><b>{{ m.item_code }}</b><br><span class="wr-batch">{{ m.item_name or "" }}</span></td>
                <td class="num">{{ "%.3f"|format(m.required_qty) }} {{ m.uom or "" }}</td>
                <td class="num">&plusmn;{{ "%.2f"|format(m.tolerance) }}%</td>
                <td class="num">{{ "%.3f"|format(m.dispensed_qty) }}</td>
                <td class="num">{{ "%+.3f"|format(m.variance) }}</td>
                <td>{% if m.within_tolerance %}<span class="wr-ok">&#10003; In tol.</span>{% elif m.dispensed_qty > 0 %}<span class="wr-bad">&#9888; Out</span>{% else %}<span class="wr-bad">Not weighed</span>{% endif %}</td>
                <td>
                    {% for p in m.passes %}
                        <div class="wr-batch">{{ p.batch_no or "—" }} &middot; {{ "%.3f"|format(p.qty) }} &middot; {{ p.datetime }} &middot; {{ p.operator }}</div>
                    {% else %}
                        <span class="wr-batch">—</span>
                    {% endfor %}
                </td>
            </tr>
        {% endfor %}
        </tbody>
    </table>

    <table class="wr-hdr" style="margin-top:2px;">
        <tr>
            <td class="k">Weighing Start</td><td class="v">{{ r.session.started or "—" }}</td>
            <td class="k">Weighing End</td><td class="v">{{ r.session.ended or "—" }}</td>
        </tr>
        <tr>
            <td class="k">Duration</td><td class="v">{{ "%.0f"|format(r.session.duration_mins) }} min</td>
            <td class="k">Dispense Entries</td><td class="v">{{ r.session.entries }}</td>
        </tr>
        <tr>
            <td class="k">Operator(s)</td><td class="v" colspan="3">{{ r.session.operators|join(", ") if r.session.operators else "—" }}</td>
        </tr>
    </table>

    <table class="wr-sign">
        <tr><td></td><td></td><td></td></tr>
        <tr><td class="lbl">Dispensed by (Operator)</td><td class="lbl">Checked by (Supervisor)</td><td class="lbl">Approved by (QA)</td></tr>
    </table>

    <p class="wr-foot">Printed {{ r.printed_on }} by {{ r.printed_by }}. Each dispensed batch above is backed by a submitted Material Transfer for Manufacture Stock Entry.</p>
</div>
"""


def install():
    """Create/refresh the 'Weighing Report' Print Format on Work Order. Idempotent."""
    existing = frappe.db.exists("Print Format", PRINT_FORMAT_NAME)
    doc = frappe.get_doc("Print Format", PRINT_FORMAT_NAME) if existing else frappe.new_doc("Print Format")
    doc.update({
        "name": PRINT_FORMAT_NAME,
        "doc_type": "Work Order",
        "module": "Medo Compliance",
        "print_format_type": "Jinja",
        "standard": "No",
        "custom_format": 1,
        "print_format_builder": 0,
        "disabled": 0,
        "html": _HTML,
    })
    doc.flags.ignore_permissions = True
    doc.save()
    frappe.db.commit()
    return PRINT_FORMAT_NAME
