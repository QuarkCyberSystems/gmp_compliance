"""Installer for the **GMP Compliance** desk workspace — a single cockpit over the app's GMP
features: dispensing/weighing, inventory-status (release) control, batch & supplier qualification,
labels and the e-signature audit trail.

Idempotent: re-running rebuilds the workspace and its KPI Number Cards in place. Every link/shortcut
is existence-checked first, so a renamed/absent doctype is skipped rather than rendered broken.

Run:  bench --site <site> execute medo_compliance.gmp_workspace.install
"""

import json

import frappe

WORKSPACE = "GMP Compliance"
MODULE = "Medo Compliance"

# KPI cards (live counts). Only fields verified to exist are used.
NUMBER_CARDS = [
    {
        # OPEN released WOs only -- still to do. Positive status list (Not Started / In Process)
        # cleanly excludes Completed, Closed, Stopped, Cancelled; docstatus=1 drops unsubmitted drafts.
        # Distinct name: ERPNext ships a standard "Open Work Orders" card that must not be overwritten.
        "label": "Open GMP Work Orders",
        "document_type": "Work Order",
        "color": "#2490ef",
        "filters": [
            # In Process WOs carry workflow_state "In Process" (native status sync), not "Released",
            # so both are needed or the card silently drops every WO that has started dispensing --
            # the exact WOs the "In Process" status entry below is meant to count.
            ["Work Order", "workflow_state", "in", ["Released", "In Process"]],
            ["Work Order", "docstatus", "=", 1],
            ["Work Order", "status", "in", ["Not Started", "In Process"]],
        ],
    },
    {
        "label": "Suppliers Pending Approval",
        "document_type": "Supplier Status",
        "color": "#fd7e14",
        # The Supplier Status workflow keeps its state in custom_estatus_ (workflow_state_field),
        # not workflow_state -- filtering on workflow_state always counted 0.
        "filters": [["Supplier Status", "custom_estatus_", "in", ["Open", "Pending", "Pending Update"]]],
    },
    {
        # QA release backlog: lots holding Quarantine stock (received or produced, not yet released).
        "label": "Batches Awaiting QC Release",
        "document_type": "Batch",
        "color": "#e03636",
        "method": "medo_compliance.controller.dashboard.batches_awaiting_release",
    },
    {
        # Shelf-life risk: lots with stock whose expiry or retest date is within 90 days.
        "label": "Expiry / Retest Due ≤ 90 days",
        "document_type": "Batch",
        "color": "#7c4dff",
        "method": "medo_compliance.controller.dashboard.batches_expiring_or_retest_due",
    },
    {
        "label": "Draft Status Changes",
        "document_type": "Inventory Status Change",
        "color": "#e0a800",
        "filters": [["Inventory Status Change", "docstatus", "=", 0]],
    },
    {
        "label": "E-Signatures Captured",
        "document_type": "Signature Log",
        "color": "#28a745",
        "filters": [],
    },
]

# Big shortcut tiles (the operator's front doors). (label, link_to, type)
SHORTCUTS = [
    ("Dispensing Queue", "dispensing-queue", "Page", "Blue"),
    ("Inventory Status Balance", "Inventory Status Balance", "Report", "Green"),
    ("Batch", "Batch", "DocType", "Grey"),
    ("Signature Log", "Signature Log", "DocType", "Purple"),
]

# Link sections. (card_label, [(link_label, link_to, link_type)])
CARDS = [
    ("Production", [
        ("Work Order", "Work Order", "DocType"),
        ("Job Card", "Job Card", "DocType"),
        ("Stock Entry", "Stock Entry", "DocType"),
    ]),
    ("Dispensing & Weighing", [
        ("Dispensing Queue", "dispensing-queue", "Page"),
        ("Work Order Stock Demand", "Work Order Stock Demand", "Report"),
    ]),
    ("Batch & Release", [
        ("Batch", "Batch", "DocType"),
        ("Batch Audit Trail", "Batch Audit Trail", "DocType"),
        ("Inventory Status Change", "Inventory Status Change", "DocType"),
        ("Quality Status", "Quality Status", "DocType"),
    ]),
    ("Inventory Status (GMP)", [
        ("Inventory Status Balance", "Inventory Status Balance", "Report"),
        ("Inventory Status Change Report", "Inventory Status Change Report", "Report"),
        ("Inventory Status Transition Rule", "Inventory Status Transition Rule", "DocType"),
        ("Inventory Status Table", "Inventory Status Table", "DocType"),
    ]),
    ("Supplier Qualification", [
        ("Supplier Status", "Supplier Status", "DocType"),
        ("Supplier Document", "Supplier Document", "DocType"),
        ("Manufacturer", "Manufacturer", "DocType"),
        ("Manufacturer Chain", "Manufacturer Chain", "DocType"),
        ("Certification Type", "Certification Type", "DocType"),
    ]),
    ("Specifications & Testing", [
        ("Pharmacopoeia Specification", "Pharmacopoeia Specification", "DocType"),
        ("Reduced Testing", "Reduced Testing", "Report"),
        ("Storage Conditions", "Storage Conditions", "DocType"),
        ("Storage Locations", "Storage Locations", "DocType"),
    ]),
    ("Labels & Audit", [
        ("Label Print Ledger", "Label Print Ledger", "DocType"),
        ("Label Type", "Label Type", "DocType"),
        ("Signature Log", "Signature Log", "DocType"),
    ]),
    ("Configuration", [
        ("Medo Settings", "Medo Settings", "DocType"),
        ("Narcotic Approver List", "Narcotic Approver List", "DocType"),
        ("Block Reason", "Block Reason", "DocType"),
    ]),
]

_DOCTYPE_FOR = {"DocType": "DocType", "Report": "Report", "Page": "Page"}


def _exists(link_type, link_to):
    if link_type == "DocType":
        meta = frappe.db.get_value("DocType", link_to, ["name", "istable"], as_dict=True)
        # Child-table doctypes (istable) have no standalone list view -- a link to one resolves to a
        # missing page ("Page <x> not found"), so skip them. Singles route to their form and are fine.
        return bool(meta) and not meta.istable
    return bool(frappe.db.exists(_DOCTYPE_FOR.get(link_type, "DocType"), link_to))


def _block(btype, data):
    # Content block ids only need to be unique within the workspace; a stable counter is fine.
    _block.n += 1
    return {"id": f"gmpblk{_block.n}", "type": btype, "data": data}


_block.n = 0


def _install_number_cards():
    """Create/refresh the KPI Number Cards. Returns the list of created card names (in order)."""
    names = []
    for c in NUMBER_CARDS:
        if not frappe.db.exists("DocType", c["document_type"]):
            continue
        existing = frappe.db.exists("Number Card", {"label": c["label"]})
        if existing and frappe.db.get_value("Number Card", existing, "is_standard") and \
                frappe.db.get_value("Number Card", existing, "module") != MODULE:
            # Another app's standard card with the same label -- never overwrite it.
            frappe.throw(f"Number Card {existing} belongs to another app; rename the GMP card.")
        doc = frappe.get_doc("Number Card", existing) if existing else frappe.new_doc("Number Card")
        doc.update({
            "label": c["label"],
            "document_type": c["document_type"],
            "is_public": 1,
            "show_percentage_stats": 0,
            "color": c.get("color"),
            # Counts, not money: a new card defaults currency to the company's, and the widget then
            # renders any value as currency (e.g. "1.00 AED").
            "currency": None,
        })
        if c.get("method"):
            # Custom card: the value comes from a whitelisted method (controller/dashboard.py);
            # document_type still gates who may see it.
            doc.update({"type": "Custom", "method": c["method"], "module": MODULE})
        else:
            doc.update({"type": "Document Type", "function": "Count",
                        "filters_json": json.dumps(c["filters"])})
        doc.save(ignore_permissions=True)
        names.append(doc.name)
    return names


def install():
    if not frappe.db.exists("Module Def", MODULE):
        frappe.throw(f"Module {MODULE} not found")

    card_names = _install_number_cards()

    ws = (frappe.get_doc("Workspace", WORKSPACE)
          if frappe.db.exists("Workspace", WORKSPACE) else frappe.new_doc("Workspace"))
    ws.name = WORKSPACE
    ws.title = WORKSPACE
    ws.label = WORKSPACE
    ws.module = MODULE
    ws.public = 1
    ws.is_hidden = 0
    ws.icon = "shield"
    ws.type = "Workspace"  # v16: mandatory
    ws.sequence_id = 1.0
    ws.set("links", [])
    ws.set("shortcuts", [])
    ws.set("number_cards", [])
    ws.set("charts", [])

    content = [_block("header", {"text": "<span class=\"h4\"><b>GMP Compliance</b></span>", "col": 12})]

    # KPI row
    for n in card_names:
        ws.append("number_cards", {"label": n, "number_card_name": n})
        content.append(_block("number_card", {"number_card_name": n, "col": 4}))
    if card_names:
        content.append(_block("spacer", {"col": 12}))

    # Shortcut tiles
    content.append(_block("header", {"text": "<span class=\"h4\"><b>Quick Access</b></span>", "col": 12}))
    for label, link_to, stype, color in SHORTCUTS:
        if not _exists(stype, link_to):
            continue
        ws.append("shortcuts", {
            "label": label, "type": stype, "link_to": link_to, "color": color,
            "doc_view": "List" if stype == "DocType" else "",
        })
        content.append(_block("shortcut", {"shortcut_name": label, "col": 3}))
    content.append(_block("spacer", {"col": 12}))

    # Link-section cards (only those with ≥1 valid link)
    valid_cards = []
    for card_label, links in CARDS:
        good = [(ll, lt, lk) for (ll, lt, lk) in links if _exists(lk, lt)]
        if not good:
            continue
        valid_cards.append(card_label)
        ws.append("links", {"type": "Card Break", "label": card_label, "link_count": len(good)})
        for link_label, link_to, link_type in good:
            ws.append("links", {
                "type": "Link", "label": link_label, "link_to": link_to,
                "link_type": link_type, "is_query_report": 1 if link_type == "Report" else 0,
                "onboard": 0, "hidden": 0,
            })

    # Arrange cards 3-per-row under section headers
    sections = [
        ("Operations", ["Production", "Dispensing & Weighing", "Batch & Release", "Inventory Status (GMP)"]),
        ("Quality & Suppliers", ["Supplier Qualification", "Specifications & Testing", "Labels & Audit"]),
        ("Configuration", ["Configuration"]),
    ]
    for header, cards in sections:
        shown = [c for c in cards if c in valid_cards]
        if not shown:
            continue
        content.append(_block("header", {"text": f"<span class=\"h4\"><b>{header}</b></span>", "col": 12}))
        for c in shown:
            content.append(_block("card", {"card_name": c, "col": 4}))

    ws.content = json.dumps(content)
    ws.flags.ignore_permissions = True
    ws.save(ignore_permissions=True)
    frappe.db.commit()
    return {
        "workspace": ws.name,
        "number_cards": card_names,
        "shortcuts": [s.label for s in ws.shortcuts],
        "cards": valid_cards,
        "links": len([l for l in ws.links if l.type == "Link"]),
    }
