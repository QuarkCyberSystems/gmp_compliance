"""Label Tracker — the single gateway through which every label is printed.

Mirrors the AS-IS Priority "Label Print Log": each printed label is one immutable
(submitted) Label Print Ledger record with a unique id, a label type, the source document,
a sequence (x of y), and a per-container quantity. The ledger doubles as the container
registry (the label id is the container's identity, resolved by scanning) and provides the
fully-auditable reprint control the spec requires: a set cannot be reprinted without a
reason, and reprinting supersedes the previous set.
"""

import frappe
from frappe import _
from frappe.utils import escape_html, flt, now_datetime

PRINT_ROLES = [
    "Manufacturing User", "Manufacturing Manager",
    "Stock User", "Stock Manager", "System Manager",
]


def _active_labels(reference_doctype, reference_name, label_type, batch, container_inventory_status=None,
                   production_stage=None):
    """The current Active label set for a (reference, label_type, batch) as
    [{name, sequence}]. Batch matching is normalized in Python (NULL and '' both mean
    batchless) so rows stored with a NULL batch still participate in reprint control.
    When a container_inventory_status is given, the set is also scoped to it -- so one
    source doc that sets multiple statuses (e.g. release 15 + block 1) produces
    independent sets, not a false reprint collision. Likewise a production_stage scopes
    the set to that stage: printing KERNEN labels after MENGSEL labels is a new set, not a
    reprint that would supersede the (still valid) MENGSEL labels."""
    filters = {
        "reference_doctype": reference_doctype,
        "reference_name": reference_name,
        "label_type": label_type,
        "status": "Active",
        "docstatus": 1,
    }
    if container_inventory_status:
        filters["container_inventory_status"] = container_inventory_status
    if production_stage:
        filters["production_stage"] = production_stage
    rows = frappe.get_all("Label Print Ledger", filters=filters, fields=["name", "sequence", "batch"])
    want = batch or ""
    return [{"name": r.name, "sequence": r.sequence} for r in rows if (r.batch or "") == want]


@frappe.whitelist()
def print_labels(reference_doctype, reference_name, label_type, count, batch=None,
                 item_code=None, work_order=None, qty_per=None, uom=None,
                 print_format=None, reprint_reason=None, mark_rest=1, data=None,
                 container_inventory_status=None, production_stage=None):
    """Create + submit a label set: one Label Print Ledger record per label, numbered
    1..count. Returns the created label ids + the print format to render.

    `mark_rest` (default on) gives the container semantics — the last label is flagged as the
    rest container with no quantity (full pails + 1 rest pail). Set it off for plain copies
    (e.g. a weighing label printed 3x), where every copy carries the same quantity.

    Reprint control: if an Active set already exists for the same (reference, label_type,
    batch), a `reprint_reason` is mandatory and the prior set is marked Superseded — the spec's
    'no multiple prints; reprint needs a reason; fully auditable' rule, enforced here for every
    label type in one place."""
    frappe.only_for(PRINT_ROLES)

    count = int(count or 0)
    mark_rest = int(mark_rest or 0)
    if count < 1:
        frappe.throw(_("Label count must be at least 1."))
    lt = frappe.db.get_value("Label Type", label_type, ["disabled", "print_format"], as_dict=True)
    if not lt:
        frappe.throw(_("Label Type {0} does not exist.").format(label_type))
    if lt.disabled:
        frappe.throw(_("Label Type {0} is disabled.").format(label_type))

    existing = _active_labels(reference_doctype, reference_name, label_type, batch, container_inventory_status,
                              production_stage)
    superseded_by_seq = {}
    if existing:
        if not reprint_reason:
            frappe.throw(
                _("Labels of type {0} have already been printed for {1}. Provide a reprint reason to reprint.")
                .format(frappe.bold(label_type), frappe.bold(reference_name)),
                title=_("Reprint Reason Required"),
            )
        for row in existing:
            frappe.db.set_value("Label Print Ledger", row["name"], "status", "Superseded")
            superseded_by_seq.setdefault(row["sequence"], row["name"])

    pf = print_format or lt.print_format
    # The snapshot of values printed on the label — stored on every row so each label is an
    # immutable, self-contained record and is rendered FROM the ledger, not from live data.
    if isinstance(data, str):
        data_json = data
    elif data:
        data_json = frappe.as_json(data)
    else:
        data_json = None
    now = now_datetime()
    created = []
    for i in range(1, count + 1):
        is_rest = bool(mark_rest) and (i == count and count > 1)
        doc = frappe.new_doc("Label Print Ledger")
        doc.update({
            "label_type": label_type,
            "print_format": pf,
            "status": "Active",
            "reference_doctype": reference_doctype,
            "reference_name": reference_name,
            "work_order": work_order,
            "batch": batch,
            "item_code": item_code,
            "uom": uom,
            "sequence": i,
            "total_count": count,
            "is_rest_container": 1 if is_rest else 0,
            "qty": None if is_rest else (flt(qty_per) or None),
            "printed_by": frappe.session.user,
            "printed_on": now,
            "printed_data": data_json,
            "container_inventory_status": container_inventory_status,
            "production_stage": production_stage,
            "reprint_reason": reprint_reason if existing else None,
            # per-row lineage: this label supersedes the old label with the SAME sequence
            # (falls back to the set's first row when counts differ)
            "supersedes": (superseded_by_seq.get(i) or existing[0]["name"]) if existing else None,
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        created.append(doc.name)

    return {"labels": created, "print_format": pf, "count": count, "reprinted": bool(existing)}


@frappe.whitelist()
def reprint_labels(reference_doctype, reference_name, label_type, count, reprint_reason,
                   batch=None, item_code=None, work_order=None, qty_per=None, uom=None,
                   print_format=None, mark_rest=1, data=None, production_stage=None,
                   container_inventory_status=None):
    """Reprint a label set — a reprint reason is mandatory; the prior set is superseded."""
    if not reprint_reason:
        frappe.throw(_("A reprint reason is required to reprint labels."))
    return print_labels(
        reference_doctype, reference_name, label_type, count, batch=batch,
        item_code=item_code, work_order=work_order, qty_per=qty_per, uom=uom,
        print_format=print_format, reprint_reason=reprint_reason, mark_rest=mark_rest, data=data,
        production_stage=production_stage, container_inventory_status=container_inventory_status,
    )


def cancel_label_sets(reference_doctype, reference_name):
    """Mark every Active label of a source document Cancelled — wired into the source doc's
    on_cancel so a cancelled document doesn't leave live (scannable) container labels behind.
    The dispensing scan rejects non-Active labels (validate_dispense_scan)."""
    for nm in frappe.get_all(
        "Label Print Ledger",
        filters={"reference_doctype": reference_doctype, "reference_name": reference_name,
                 "status": "Active", "docstatus": 1},
        pluck="name",
    ):
        frappe.db.set_value("Label Print Ledger", nm, "status", "Cancelled")


def cancel_labels_for_work_order(work_order):
    """Cancel every Active label carrying this Work Order — output labels (Intermediate /
    Shipping / Sample) and weighing labels alike, whichever document each set references."""
    for nm in frappe.get_all(
        "Label Print Ledger",
        filters={"work_order": work_order, "status": "Active", "docstatus": 1},
        pluck="name",
    ):
        frappe.db.set_value("Label Print Ledger", nm, "status", "Cancelled")


@frappe.whitelist()
def has_active_labels(reference_doctype, reference_name, label_type, batch=None, production_stage=None):
    """True if an Active label set already exists for this (reference, label_type, batch[,
    production_stage]) — i.e. printing again is a reprint and a reason will be required. Lets
    the UI prompt for the reason up front instead of failing the print."""
    return bool(_active_labels(reference_doctype, reference_name, label_type, batch,
                               production_stage=production_stage))


@frappe.whitelist()
def active_label_stages(reference_doctype, reference_name, label_type, batch=None):
    """Production stages that already have an Active label set for this reference — the WO
    label dialog asks for a reprint reason only when one of these stages is picked."""
    filters = {
        "reference_doctype": reference_doctype, "reference_name": reference_name,
        "label_type": label_type, "status": "Active", "docstatus": 1,
    }
    rows = frappe.get_all("Label Print Ledger", filters=filters, fields=["production_stage", "batch"])
    want = batch or ""
    return sorted({r.production_stage for r in rows if r.production_stage and (r.batch or "") == want})


@frappe.whitelist()
def resolve_label(code):
    """Scan resolution — the container-identity lookup the dispensing scan calls.

    Given a scanned code, return identity + status:
      - a Label Print Ledger id (LBL-#####) -> that container's full record;
      - otherwise a Batch/lot label -> batch-level identity.
    """
    frappe.only_for(PRINT_ROLES)
    if not code:
        return {}

    if frappe.db.exists("Label Print Ledger", code):
        d = frappe.db.get_value(
            "Label Print Ledger", code,
            ["name", "label_type", "status", "reference_doctype", "reference_name",
             "work_order", "batch", "item_code", "sequence", "total_count",
             "is_rest_container", "qty", "uom", "container_inventory_status",
             "printed_by", "printed_on"],
            as_dict=True,
        )
        d["resolved_as"] = "label"
        return d

    if frappe.db.exists("Batch", code):
        b = frappe.db.get_value("Batch", code, ["name as batch", "item as item_code"], as_dict=True)
        b["resolved_as"] = "batch"
        return b

    return {"resolved_as": "unknown", "code": code}


@frappe.whitelist()
def validate_dispense_scan(code, item_code=None):
    """The dispensing scan gate: resolve a scanned container/batch code and decide whether it
    may be dispensed for `item_code`. The resolved material must match, and -- if the label
    carries a per-container status (set by an Inventory Status Change) -- that status must be
    usable for production (Released / Conditional Released, or Quarantine for flagged items).
    Returns {ok, batch, status, message}."""
    from medo_compliance.controller.inventory_status import usable_statuses

    info = resolve_label(code)
    if not info or info.get("resolved_as") == "unknown":
        return {"ok": False, "message": _("Unrecognised label or batch: {0}").format(code)}

    # A superseded (reprinted) or cancelled label is no longer the container's identity —
    # only the CURRENT label may be dispensed against.
    if info.get("resolved_as") == "label" and (info.get("status") or "Active") != "Active":
        return {
            "ok": False, "batch": info.get("batch"), "status": info.get("status"),
            "message": _("This label is {0} — it has been replaced or cancelled. Scan the container's current label.").format(
                info.get("status")),
        }

    batch = info.get("batch")
    resolved_item = info.get("item_code") or (
        frappe.db.get_value("Batch", batch, "item") if batch else None
    )
    if item_code and resolved_item and resolved_item != item_code:
        return {
            "ok": False, "batch": batch,
            "message": _("Wrong material: this container is {0}, expected {1}.").format(
                resolved_item, item_code
            ),
        }

    status = info.get("container_inventory_status")
    if status and status not in usable_statuses(item_code or resolved_item):
        return {
            "ok": False, "batch": batch, "status": status,
            "message": _("This container is {0} and cannot be dispensed for production.").format(status),
        }

    return {"ok": True, "batch": batch, "status": status, "message": _("OK")}


# ---------------------------------------------------------------------------
# Rendering — labels are rendered FROM the ledger row (its structured fields +
# the printed_data snapshot), so what prints is exactly what was recorded.
# ---------------------------------------------------------------------------

# Output product labels (placed on produced pails) encode the BATCH in the QR -- per spec
# "QR code represents the batch number". The container/status labels that are scanned to
# identify a specific drum/status encode the unique LBL id instead.
OUTPUT_LABEL_TYPES = {"Intermediate", "Shipping", "Sample"}


def _qr_value(doc):
    return (doc.batch or doc.name) if doc.label_type in OUTPUT_LABEL_TYPES else doc.name


def _default_label_html(doc, snapshot):
    """A built-in label layout used until a Label Type has its own (FAL) print format.
    Renders from the ledger row. QR = batch for output labels, else the LBL id (scannable)."""
    from medo_compliance.controller.print_helpers import qr_data_url

    item_name = snapshot.get("item_name") or (
        frappe.db.get_value("Item", doc.item_code, "item_name") if doc.item_code else None
    ) or doc.item_code or ""
    qty_line = "" if doc.is_rest_container else (f"{flt(doc.qty)} {doc.uom or ''}".strip())
    stage = f'<div style="font-size:11px;color:#555;">Stage: {escape_html(doc.production_stage)}</div>' if doc.production_stage else ""
    rows = "".join(
        f'<div style="font-size:11px;color:#555;">{escape_html(str(k))}: {escape_html(str(v))}</div>'
        for k, v in (snapshot or {}).items()
        if k not in ("item_name",) and v not in (None, "")
    )
    rows = stage + rows
    qr = qr_data_url(_qr_value(doc))
    return f"""
    <div class="mc-label">
      <div class="lt">{escape_html(doc.label_type or "")}</div>
      <div class="nm">{escape_html(item_name)}</div>
      <div>Batch: <b>{escape_html(doc.batch or "")}</b></div>
      <div class="qty">{escape_html(qty_line)}</div>
      <div>Container {doc.sequence} / {doc.total_count}{" (rest)" if doc.is_rest_container else ""}</div>
      {rows}
      <img class="qr" src="{qr}"/>
      <div class="id">{escape_html(doc.name)}</div>
    </div>"""


def _wrap_print_page(label_htmls):
    body = "".join(f'<div class="mc-label-page">{h}</div>' for h in label_htmls)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Labels</title>
    <style>
      body {{ font-family: Arial, Helvetica, sans-serif; margin:0; }}
      .mc-label-page {{ padding: 6mm; }}
      .mc-label {{ border:1px solid #000; border-radius:4px; padding:10px; width:90mm; }}
      .mc-label .lt {{ font-size:10px; text-transform:uppercase; color:#777; letter-spacing:.5px; }}
      .mc-label .nm {{ font-size:15px; font-weight:700; margin:2px 0; }}
      .mc-label .qty {{ font-size:13px; font-weight:600; }}
      .mc-label .qr {{ width:64px; height:64px; margin-top:6px; }}
      .mc-label .id {{ font-size:9px; color:#999; }}
      @media print {{ .mc-label-page {{ page-break-after: always; }} .no-print {{ display:none; }} }}
    </style></head>
    <body onload="window.print()">
      <div class="no-print" style="padding:8px;"><button onclick="window.print()">Print</button></div>
      {body}
    </body></html>"""


@frappe.whitelist()
def get_label_print_html(label_names):
    """Printable HTML for a set of labels, rendered FROM their ledger rows. Uses each label
    type's print format when one is configured (FAL artwork); otherwise the built-in layout.
    Returns one print page containing all the labels (one per physical label)."""
    import json

    frappe.only_for(PRINT_ROLES)
    names = json.loads(label_names) if isinstance(label_names, str) else (label_names or [])
    parts = []
    for nm in names:
        if not frappe.db.exists("Label Print Ledger", nm):
            continue
        doc = frappe.get_doc("Label Print Ledger", nm)
        snapshot = {}
        if doc.printed_data:
            try:
                snapshot = json.loads(doc.printed_data)
            except Exception:
                snapshot = {}
        rendered = None
        if doc.print_format and frappe.db.exists("Print Format", doc.print_format):
            # A Jinja Print Format on the Label Print Ledger renders this label FROM the row.
            # Guard the doc_type: a format built for another doctype (e.g. a Purchase Receipt
            # "Container Label") references that doctype's fields and would error here.
            pf = frappe.db.get_value("Print Format", doc.print_format, ["html", "doc_type"], as_dict=True)
            if pf and pf.html and pf.doc_type == "Label Print Ledger":
                from medo_compliance.controller.print_helpers import (
                    qr_data_url, fmt_nl_date, fmt_nl_datetime, fmt_eu_int, fmt_eu_dec,
                    user_initials, fmt_mm_yy, fmt_dmy, fmt_dmy_datetime_tz,
                )
                rendered = frappe.render_template(
                    pf.html,
                    {
                        "doc": doc, "snapshot": snapshot, "qr_data_url": qr_data_url,
                        "fmt_nl_date": fmt_nl_date, "fmt_nl_datetime": fmt_nl_datetime,
                        "fmt_eu_int": fmt_eu_int, "fmt_eu_dec": fmt_eu_dec, "user_initials": user_initials,
                        "fmt_mm_yy": fmt_mm_yy, "fmt_dmy": fmt_dmy, "fmt_dmy_datetime_tz": fmt_dmy_datetime_tz,
                    },
                )
        parts.append(rendered if rendered else _default_label_html(doc, snapshot))
    return _wrap_print_page(parts)
