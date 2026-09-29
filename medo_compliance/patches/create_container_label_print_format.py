import frappe

# A "Container Label" Print Format on the Label Print Ledger doctype, rendering each label
# FROM its ledger row (structured fields + the printed_data snapshot) with the LBL id as a
# scannable QR. This is the ledger-side equivalent of the container label printed from the
# Purchase Receipt. Created only if missing (UI-editable afterwards), then linked to the
# Receipt Crate label type so container-label printing uses it.
# Distinct name so it never collides with an existing Purchase-Receipt "Container Label"
# format (whose Jinja references PR fields and would not render against a ledger row).
PRINT_FORMAT_NAME = "Container Label (Ledger)"

# The label renders FROM the ledger row. `snapshot` is derived in-template from the row's own
# printed_data (its immutable source of truth) so the format renders standalone in EVERY path
# — the live container-label flow (get_label_print_html injects the same dict), the Print Format
# builder preview, and a desk Print/PDF — instead of erroring with "'snapshot' is undefined" in
# the standard paths that don't inject it. qr_data_url is likewise only injected by the live
# flow, so it's guarded: the QR prints on real labels and is simply omitted in a preview.
CONTAINER_LABEL_HTML = """
{%- set snapshot = (json.loads(doc.printed_data) if doc.printed_data else {}) or {} -%}
{%- set _qr = qr_data_url(doc.name) if qr_data_url is defined else None -%}
<div style="border:1px solid #000;border-radius:4px;padding:10px;width:90mm;font-family:Arial,Helvetica,sans-serif;">
  <div style="font-size:10px;text-transform:uppercase;letter-spacing:.5px;color:#777;">{{ doc.label_type }}</div>
  <div style="font-size:15px;font-weight:700;margin:2px 0;">{{ snapshot.get('item_name') or doc.item_code or '' }}</div>
  <div>Batch / Lot: <b>{{ doc.batch or '' }}</b></div>
  {% if snapshot.get('supplier') %}<div style="font-size:11px;">Supplier: {{ snapshot.get('supplier') }}</div>{% endif %}
  {% if not doc.is_rest_container %}<div style="font-size:13px;font-weight:600;">{{ doc.qty }} {{ doc.uom or '' }}</div>{% endif %}
  <div>Container {{ doc.sequence }} / {{ doc.total_count }}{% if doc.is_rest_container %} (rest){% endif %}</div>
  {% if snapshot.get('received_on') %}<div style="font-size:11px;color:#555;">Received: {{ snapshot.get('received_on') }}</div>{% endif %}
  {% if _qr %}<img src="{{ _qr }}" style="width:64px;height:64px;margin-top:6px;"/>{% endif %}
  <div style="font-size:9px;color:#999;">{{ doc.name }}</div>
</div>
""".strip()


def execute():
    if not frappe.db.exists("DocType", "Label Print Ledger"):
        return  # doctype not migrated yet

    if not frappe.db.exists("Print Format", PRINT_FORMAT_NAME):
        frappe.get_doc({
            "doctype": "Print Format",
            "name": PRINT_FORMAT_NAME,
            "doc_type": "Label Print Ledger",
            "module": "Medo Compliance",
            "standard": "No",
            "custom_format": 1,
            "print_format_type": "Jinja",
            "html": CONTAINER_LABEL_HTML,
        }).insert(ignore_permissions=True)

    # Link it to the Receipt Crate label type so container-label printing renders with it.
    if frappe.db.exists("Label Type", "Receipt Crate") and not frappe.db.get_value(
        "Label Type", "Receipt Crate", "print_format"
    ):
        frappe.db.set_value("Label Type", "Receipt Crate", "print_format", PRINT_FORMAT_NAME)
