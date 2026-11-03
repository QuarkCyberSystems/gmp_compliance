import frappe

# The FAL intermediate-product label (Work Orders minutes §2 "Intermediate products"),
# rendered FROM a Label Print Ledger row + its printed_data snapshot. Dutch layout matching
# the approved mockups:
#   - Blend (MENGSEL VOOR TABLETTEREN): header product + batch totals, no per-container line.
#   - Cores (KERNEN, …):  CONTAINER x / y with per-bucket tablets + kg; rest container leaves
#     the quantities blank for the operator to write in.
# QR = batch number. Datum gereed / Standtijd tot are hand-filled (blank lines). The "(+ N
# maanden)" holding period and "(Oud …)" old article number come from the item master.
# Created if missing (UI-editable afterwards) and linked to the "Intermediate" Label Type.
PRINT_FORMAT_NAME = "Intermediate Label (FAL)"

INTERMEDIATE_LABEL_HTML = r"""
{%- set s = snapshot or {} -%}
{%- set stage = (doc.production_stage or s.get('production_stage') or '')|string -%}
{#- Printed stage text + container-line rules come from the stage's settings (Medo Settings >
    Production Stages), snapshotted at print time. Labels printed before those settings
    existed fall back to: container line only when split over >1 container and not a
    MENGSEL (blend) stage. -#}
{%- set cfg = s if s.get('print_container_line') is not none else (
      frappe.db.get_value('Production Stage',
        {'parent': 'Medo Settings', 'stage_name': stage},
        ['label_text as stage_label', 'print_container_line', 'print_container_qty'], as_dict=True)
      if stage else None) or {} -%}
{%- set stage_label = (cfg.get('stage_label') or stage)|string -%}
{%- if cfg.get('print_container_line') is not none -%}
  {%- set show_container = (cfg.get('print_container_line')|int) == 1 -%}
  {%- set show_qty = (cfg.get('print_container_qty')|int) == 1 -%}
{%- else -%}
  {%- set show_container = ((doc.total_count or 1)|int > 1) and not stage.upper().startswith('MENGSEL') -%}
  {%- set show_qty = true -%}
{%- endif -%}
{%- set stage_noun = stage_label.lower() -%}
{%- set old_art = s.get('old_article_number') -%}
{%- set total_tablets = s.get('total_tablets') -%}
{%- set total_kg = s.get('total_kg') -%}
{%- set holding_months = s.get('holding_months') -%}
{%- set tpb = s.get('tablets_per_bucket') -%}
{%- set kpb = s.get('kg_per_bucket') -%}
{%- set printed_name = frappe.db.get_value('User', doc.printed_by, 'full_name') if doc.printed_by else '' -%}
<div style="font-family:Arial,Helvetica,sans-serif;color:#000;width:105mm;padding:3mm;box-sizing:border-box;">
  <table style="width:100%;border-collapse:collapse;">
    <tr>
      <td style="vertical-align:top;width:78%;font-size:11pt;line-height:1.35;">
        <table style="border-collapse:collapse;font-size:11pt;">
          <tr>
            <td style="padding-right:6mm;white-space:nowrap;">PRODUCT</td>
            <td style="font-weight:bold;">{{ s.get('item_name') or doc.item_code or '' }}</td>
          </tr>
          {%- if total_tablets or total_kg %}
          <tr>
            <td></td>
            <td style="font-weight:bold;">
              {%- if total_tablets %}{{ fmt_eu_int(total_tablets) }} tabl.{% endif %}
              {%- if total_kg %}&nbsp;&nbsp;&nbsp;&nbsp;{{ fmt_eu_int(total_kg) }} kg{% endif %}
            </td>
          </tr>
          {%- endif %}
          <tr>
            <td style="padding-top:1mm;white-space:nowrap;">CHARGE Nr.</td>
            <td style="font-weight:bold;padding-top:1mm;">{{ doc.batch or '' }}</td>
          </tr>
          <tr>
            <td style="white-space:nowrap;">ARTIKEL Nr.</td>
            <td>
              <span style="font-weight:bold;">{{ doc.item_code or '' }}</span>
              {%- if old_art %}&nbsp;&nbsp;&nbsp;&nbsp;(Oud {{ old_art }}){% endif %}
            </td>
          </tr>
        </table>
      </td>
      <td style="vertical-align:top;text-align:right;width:22%;">
        <img src="{{ qr_data_url(doc.batch or doc.name) }}" style="width:22mm;height:22mm;"/>
      </td>
    </tr>
  </table>

  <div style="border-top:2px solid #000;margin:2mm 0;"></div>

  <div style="text-align:center;font-weight:bold;font-size:11pt;letter-spacing:.5px;min-height:5mm;">{{ stage_label }}</div>

  {%- if show_container %}
  <div style="font-size:11pt;margin-top:2mm;white-space:nowrap;">
    <span>CONTAINER</span>
    <span style="font-weight:bold;margin:0 3mm;">{{ doc.sequence }}</span>
    {%- if show_qty %}
    <span>(</span>
    {%- if not doc.is_rest_container %}
      <span>{{ fmt_eu_int(tpb) }}</span>
      <span style="margin:0 2mm;">{{ stage_noun }}</span>
      <span>{{ fmt_eu_dec(kpb) }} kg</span>
    {%- else %}
      <span style="display:inline-block;min-width:18mm;border-bottom:1px solid #999;">&nbsp;</span>
      <span style="margin:0 2mm;">{{ stage_noun }}</span>
      <span style="display:inline-block;min-width:12mm;border-bottom:1px solid #999;">&nbsp;</span> kg
    {%- endif %}
    <span>)</span>
    {%- endif %}
    <span style="margin-left:4mm;">van</span>
    <span style="font-weight:bold;margin-left:2mm;">{{ doc.total_count }}</span>
  </div>
  {%- endif %}

  <table style="width:100%;border-collapse:collapse;font-size:11pt;margin-top:3mm;">
    <tr>
      <td style="padding:1.5mm 0;width:55%;white-space:nowrap;">Datum gereed</td>
      <td style="border-bottom:1px solid #bbb;">&nbsp;</td>
    </tr>
    <tr>
      <td style="padding:1.5mm 0;white-space:nowrap;">Standtijd tot{% if holding_months %} (+ {{ holding_months }} maanden){% endif %}</td>
      <td style="border-bottom:1px solid #bbb;">&nbsp;</td>
    </tr>
  </table>

  <div style="border-top:2px solid #000;margin:3mm 0 1mm;"></div>

  <table style="width:100%;border-collapse:collapse;font-size:9pt;">
    <tr>
      <td style="text-align:left;">Label geprint door</td>
      <td style="text-align:center;font-weight:bold;">{{ user_initials(printed_name) }}</td>
      <td style="text-align:right;">{{ fmt_dmy_datetime_tz(doc.printed_on) }}</td>
    </tr>
  </table>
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
            "html": INTERMEDIATE_LABEL_HTML,
        }).insert(ignore_permissions=True)

    # Link it to the Intermediate label type so WO intermediate-label printing renders with it.
    if frappe.db.exists("Label Type", "Intermediate") and not frappe.db.get_value(
        "Label Type", "Intermediate", "print_format"
    ):
        frappe.db.set_value("Label Type", "Intermediate", "print_format", PRINT_FORMAT_NAME)
