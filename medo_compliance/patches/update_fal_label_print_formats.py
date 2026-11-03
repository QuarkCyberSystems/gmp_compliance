import frappe

# FAL label artwork pass (2026-07-15, per the Inventory minutes Testing 18.03.26 container-label
# review + the Work Orders minutes label mockups):
#   1. "Container Label (Ledger)" (Receipt Crate) REBUILT: 15x10 cm, FAL Duiven address block,
#      "FAL LOT No." wording with the LOT in the QR (client decision: dual-code -- big QR = FAL
#      Lot No. per the doc, small QR = the LBL id the internal container scan resolves),
#      vendor lot, manufacturer, MNF/EXP (+MM/YY), Storage Facilities / Storage Conditions from
#      the item master, received + printed datetime (with timezone).
#   2. "Weighing Label (FAL)" created: Dutch dispensing label incl. Batchnummer of the
#      semi-finished product and the Processing Deadline (weigh date + Item holding time;
#      falls back to the weigh date per the doc).
#   3. "Shipping Label (FAL)" + "Sample Label (FAL)" created: QR = batch.
#
# Mockup-alignment pass (2026-07-16, client: mockups authoritative over the minutes text):
#   - Weighing: + SF ARTIKEL Nr. (+Oud), RM (Oud ...), LEVERANCIER (Batch.custom_vendor_lot_no).
#   - Shipping REBUILT to the English customer-facing mockup: PRODUCT / BATCH No. / SALES ORDER
#     No. (minutes: "rename Purchase Order to Sales Order"), CONTAINER x (tabs; kg) of y with
#     blank write-ins on the rest container, STORAGE CONDITIONS block, FAL logo + Nieuwgraaf
#     address footer + print date. The static IN QUARANTINE box and the Dutch PAIL wording were
#     dropped with the client's mockup-authoritative call.
#   - Sample: + (Oud ...) old article number per the mockup.
# All render FROM the Label Print Ledger row + its printed_data snapshot; injected helpers are
# guarded with `is defined` so the Print Format previews don't error.

CONTAINER_LABEL_NAME = "Container Label (Ledger)"
WEIGHING_LABEL_NAME = "Weighing Label (FAL)"
SHIPPING_LABEL_NAME = "Shipping Label (FAL)"
SAMPLE_LABEL_NAME = "Sample Label (FAL)"

_FOOTER = r"""
  <table style="width:100%;border-collapse:collapse;font-size:8pt;margin-top:2mm;border-top:1px solid #000;">
    <tr>
      <td style="text-align:left;padding-top:1mm;">Label geprint door</td>
      <td style="text-align:center;font-weight:bold;padding-top:1mm;">{{ user_initials(printed_name) if user_initials is defined else printed_name }}</td>
      <td style="text-align:right;padding-top:1mm;">{{ fmt_dmy_datetime_tz(doc.printed_on) if fmt_dmy_datetime_tz is defined else doc.printed_on }}</td>
    </tr>
  </table>
"""

CONTAINER_LABEL_HTML = (r"""
{%- set snapshot = (json.loads(doc.printed_data) if doc.printed_data else {}) or {} -%}
{%- set s = snapshot -%}
{%- set qr_lot = qr_data_url(doc.batch, box_size=5) if (qr_data_url is defined and doc.batch) else None -%}
{%- set qr_id = qr_data_url(doc.name, box_size=3) if qr_data_url is defined else None -%}
{%- set printed_name = frappe.db.get_value('User', doc.printed_by, 'full_name') if doc.printed_by else '' -%}
<div style="width:150mm;min-height:96mm;border:1px solid #000;padding:4mm;font-family:Arial,Helvetica,sans-serif;font-size:10pt;box-sizing:border-box;">
  <table style="width:100%;border-collapse:collapse;">
    <tr>
      <td style="vertical-align:top;">
        <div style="font-weight:bold;font-size:12pt;">FAL Duiven B.V.</div>
        <div style="font-size:8pt;line-height:1.3;">Dijkgraaf 30 &middot; 6921RL Duiven &middot; The Netherlands</div>
      </td>
      <td style="vertical-align:top;text-align:right;font-size:12pt;font-weight:bold;white-space:nowrap;">
        Container {{ doc.sequence }} van {{ doc.total_count }}
      </td>
    </tr>
  </table>
  <div style="border-top:2px solid #000;margin:2mm 0;"></div>
  <table style="width:100%;border-collapse:collapse;">
    <tr>
      <td style="vertical-align:top;width:70%;">
        <table style="border-collapse:collapse;font-size:10pt;line-height:1.5;">
          <tr><td style="white-space:nowrap;padding-right:5mm;">FAL Artikel Nr.</td>
              <td><b>{{ doc.item_code or '' }}</b>{% if s.get('old_article_number') %} &nbsp;(Oud {{ s.get('old_article_number') }}){% endif %}</td></tr>
          <tr><td style="padding-right:5mm;">Omschrijving</td>
              <td style="font-weight:bold;font-size:11pt;">{{ s.get('item_name') or '' }}</td></tr>
          <tr><td style="padding-right:5mm;">FAL LOT No.</td>
              <td style="font-weight:bold;font-size:14pt;">{{ doc.batch or '' }}</td></tr>
          <tr><td style="padding-right:5mm;">Leveranciers Lot</td>
              <td><b>{{ s.get('vendor_lot') or '' }}</b></td></tr>
          <tr><td style="padding-right:5mm;">Fabrikant</td>
              <td>{{ s.get('manufacturer_name') or '' }}</td></tr>
          <tr><td style="padding-right:5mm;">MNF</td>
              <td>{{ fmt_dmy(s.get('manufacturing_date')) if fmt_dmy is defined else s.get('manufacturing_date') or '' }}
                  {% if s.get('manufacturing_date') and fmt_mm_yy is defined %}&nbsp;({{ fmt_mm_yy(s.get('manufacturing_date')) }}){% endif %}</td></tr>
          <tr><td style="padding-right:5mm;">EXP</td>
              <td>{{ fmt_dmy(s.get('expiry_date')) if fmt_dmy is defined else s.get('expiry_date') or '' }}
                  {% if s.get('expiry_date') and fmt_mm_yy is defined %}&nbsp;({{ fmt_mm_yy(s.get('expiry_date')) }}){% endif %}</td></tr>
          <tr><td style="padding-right:5mm;">Inhoud</td>
              <td><b>{{ fmt_eu_dec(doc.qty) if fmt_eu_dec is defined else doc.qty }} {{ doc.uom or '' }}</b></td></tr>
          <tr><td style="padding-right:5mm;">Storage Facilities</td>
              <td>{{ s.get('storage_facilities') or '' }}</td></tr>
          <tr><td style="padding-right:5mm;">Storage Conditions</td>
              <td>{{ s.get('storage_conditions') or '' }}</td></tr>
          <tr><td style="padding-right:5mm;">Ontvangen</td>
              <td>{{ fmt_dmy(s.get('received_on')) if fmt_dmy is defined else s.get('received_on') or '' }}</td></tr>
        </table>
      </td>
      <td style="vertical-align:top;text-align:center;width:30%;">
        {% if qr_lot %}
          <img src="{{ qr_lot }}" style="width:30mm;height:30mm;"/>
          <div style="font-size:8pt;">FAL LOT No.</div>
        {% endif %}
        {% if qr_id %}
          <img src="{{ qr_id }}" style="width:16mm;height:16mm;margin-top:3mm;"/>
          <div style="font-size:7pt;color:#555;">Container ID {{ doc.name }}</div>
        {% endif %}
      </td>
    </tr>
  </table>
""" + _FOOTER + r"""
</div>
""").strip()

WEIGHING_LABEL_HTML = (r"""
{%- set snapshot = (json.loads(doc.printed_data) if doc.printed_data else {}) or {} -%}
{%- set s = snapshot -%}
{%- set qr_id = qr_data_url(doc.name) if qr_data_url is defined else None -%}
{#- Layout per the WO workshop minutes (20240916) image 1 "Dispensed raw materials":
    product (semi-finished) block with QR, rule, raw material block, AFGEWOGEN, rule,
    "door <weigher> op <weigh time>  print datum <print time>" footer.
    VERWERKEN VOOR (processing deadline) is the client's 15-07-2026 addition. -#}
<div style="width:105mm;border:1px solid #000;padding:3mm;font-family:Arial,Helvetica,sans-serif;font-size:10pt;box-sizing:border-box;">
  <table style="width:100%;border-collapse:collapse;">
    <tr>
      <td style="vertical-align:top;">
        <table style="border-collapse:collapse;font-size:10pt;line-height:1.45;">
          <tr><td style="white-space:nowrap;padding-right:4mm;">PRODUCT</td>
              <td colspan="2" style="font-weight:bold;">{{ s.get('production_item_name') or s.get('production_item') or '' }}</td></tr>
          <tr><td style="padding-right:4mm;">CHARGE Nr.</td>
              <td colspan="2" style="font-weight:bold;">{{ s.get('fg_batch') or '' }}</td></tr>
          <tr><td style="padding-right:4mm;">ARTIKEL Nr.</td>
              <td style="padding-right:4mm;">{{ s.get('production_item') or '' }}</td>
              <td>{% if s.get('sf_old_article_number') %}(Oud {{ s.get('sf_old_article_number') }}){% endif %}</td></tr>
        </table>
      </td>
      <td style="vertical-align:top;text-align:right;width:22mm;">
        {% if qr_id %}<img src="{{ qr_id }}" style="width:20mm;height:20mm;"/>{% endif %}
        <div style="font-size:6.5pt;color:#555;">{{ doc.name }}</div>
      </td>
    </tr>
  </table>
  <div style="border-top:2px solid #000;margin:1.5mm 0 1.5mm 0;"></div>
  <table style="width:100%;border-collapse:collapse;font-size:10pt;line-height:1.45;">
    <tr><td style="white-space:nowrap;padding-right:4mm;width:1%;">GRONDSTOF</td>
        <td colspan="3" style="font-weight:bold;">{{ s.get('item_name') or doc.item_code or '' }}</td></tr>
    <tr><td style="white-space:nowrap;padding-right:4mm;">ART. NUMMER</td>
        <td style="padding-right:4mm;">{{ doc.item_code or '' }}</td>
        <td colspan="2">{% if s.get('rm_old_article_number') %}(Oud {{ s.get('rm_old_article_number') }}){% endif %}</td></tr>
    <tr><td style="white-space:nowrap;padding-right:4mm;">LOT Nr. FAL</td>
        <td style="padding-right:4mm;">{{ doc.batch or s.get('batch') or '' }}</td>
        <td style="white-space:nowrap;padding-right:3mm;">{% if s.get('vendor_lot') %}LEVERANCIER{% endif %}</td>
        <td>{{ s.get('vendor_lot') or '' }}</td></tr>
    <tr><td colspan="4" style="height:2mm;"></td></tr>
    <tr><td style="white-space:nowrap;padding-right:4mm;">AFGEWOGEN</td>
        <td style="font-weight:bold;font-size:12pt;padding-right:4mm;">{{ fmt_eu_dec(s.get('weighed_qty'), 3) if fmt_eu_dec is defined else s.get('weighed_qty') }}</td>
        <td colspan="2" style="font-weight:bold;font-size:12pt;">{{ s.get('uom') or doc.uom or '' }}</td></tr>
    <tr><td style="white-space:nowrap;padding-right:4mm;">VERWERKEN V&Oacute;&Oacute;R</td>
        <td colspan="3">
          {%- if s.get('processing_deadline') -%}
            {{ fmt_dmy(s.get('processing_deadline')) if fmt_dmy is defined else s.get('processing_deadline') }}
          {%- else -%}
            {{ fmt_dmy(s.get('weighed_at')) if fmt_dmy is defined else s.get('weighed_at') }} (weegdatum)
          {%- endif -%}
        </td></tr>
  </table>
  <table style="width:100%;border-collapse:collapse;font-size:8pt;margin-top:2mm;border-top:2px solid #000;">
    <tr>
      <td style="padding-top:1mm;">door</td>
      <td style="padding-top:1mm;font-weight:bold;">{{ user_initials(s.get('weighed_by')) if user_initials is defined else s.get('weighed_by') or '' }}</td>
      <td style="padding-top:1mm;">op</td>
      <td style="padding-top:1mm;">{{ fmt_dmy_datetime_tz(s.get('weighed_at')) if fmt_dmy_datetime_tz is defined else s.get('weighed_at') or '' }}</td>
      <td style="padding-top:1mm;text-align:right;">print datum</td>
      <td style="padding-top:1mm;text-align:right;">{{ fmt_dmy_datetime_tz(doc.printed_on) if fmt_dmy_datetime_tz is defined else doc.printed_on }}</td>
    </tr>
  </table>
</div>
""").strip()

SHIPPING_LABEL_HTML = (r"""
{%- set snapshot = (json.loads(doc.printed_data) if doc.printed_data else {}) or {} -%}
{%- set s = snapshot -%}
{%- set qr_batch = qr_data_url(doc.batch or doc.name) if qr_data_url is defined else None -%}
{%- set tpb = s.get('tablets_per_bucket') -%}
{%- set kpb = s.get('kg_per_bucket') -%}
<div style="width:105mm;border:1px solid #000;padding:3mm;font-family:Arial,Helvetica,sans-serif;font-size:10pt;box-sizing:border-box;">
  <table style="width:100%;border-collapse:collapse;">
    <tr>
      <td style="vertical-align:top;">
        <table style="border-collapse:collapse;font-size:10.5pt;line-height:1.5;">
          <tr><td style="white-space:nowrap;padding-right:5mm;">PRODUCT</td>
              <td style="font-weight:bold;">{{ s.get('item_name') or doc.item_code or '' }}</td></tr>
          <tr><td style="padding-right:5mm;">BATCH No.</td>
              <td style="font-weight:bold;">{{ doc.batch or '' }}</td></tr>
          {#- Customer's PO number from the Sales Order (FAL, 12-10-2026); labels printed before the
              snapshot carried it look it up from the Sales Order. -#}
          {%- set customer_po = s.get('customer_po') or (frappe.db.get_value('Sales Order', s.get('sales_order'), 'po_no') if s.get('sales_order') else '') -%}
          <tr><td style="padding-right:5mm;white-space:nowrap;">PURCHASE ORDER No.</td>
              <td>{{ customer_po or '' }}</td></tr>
        </table>
      </td>
      <td style="vertical-align:top;text-align:right;width:24mm;">
        {% if qr_batch %}<img src="{{ qr_batch }}" style="width:22mm;height:22mm;"/>{% endif %}
      </td>
    </tr>
  </table>
  <div style="border-top:2.5px solid #000;margin:2.5mm 0;"></div>
  <div style="font-size:11.5pt;">
    <span>CONTAINER</span>
    <span style="font-weight:bold;margin:0 3mm;">{{ doc.sequence }}</span>
    <span>(</span>
    {%- if doc.is_rest_container %}
      <span style="display:inline-block;min-width:16mm;border-bottom:1px solid #999;">&nbsp;</span>
      <span>tabs;</span>
      <span style="display:inline-block;min-width:16mm;border-bottom:1px solid #999;">&nbsp;</span>
      <span>kg</span>
    {%- else %}
      <span style="font-weight:bold;">{{ '{:,.0f}'.format(tpb) if tpb else '' }}</span>
      <span style="margin:0 2mm;">tabs;</span>
      <span style="font-weight:bold;">{{ fmt_eu_dec(kpb) if (kpb and fmt_eu_dec is defined) else kpb or '' }}</span>
      <span>kg</span>
    {%- endif %}
    <span>)</span>
    <span style="margin-left:4mm;">of</span>
    <span style="font-weight:bold;margin-left:2mm;">{{ doc.total_count }}</span>
  </div>
  <div style="border-top:2.5px solid #000;margin:2.5mm 0;"></div>
  <table style="border-collapse:collapse;font-size:10.5pt;">
    <tr>
      <td style="white-space:nowrap;padding-right:6mm;vertical-align:top;">STORAGE CONDITIONS</td>
      <td style="font-weight:bold;white-space:pre-line;">{{ s.get('storage_conditions') or '' }}</td>
    </tr>
  </table>
  <div style="border-top:2.5px solid #000;margin:2.5mm 0 0;"></div>
  <table style="width:100%;border-collapse:collapse;font-size:8pt;margin-top:1.5mm;">
    <tr>
      <td style="width:16mm;text-align:center;vertical-align:top;">
        <img src="/assets/medo_compliance/images/fal_logo.jpg" style="width:12mm;height:12mm;object-fit:contain;"/>
        <div style="font-weight:bold;font-size:7.5pt;white-space:nowrap;">FAL Duiven BV</div>
      </td>
      <td style="vertical-align:top;line-height:1.4;padding-left:2mm;">
        Industrial Park Nieuwgraaf<br>
        Dijkgraaf 30, 6921RL Duiven, The Netherlands<br>
        T: +31 (0)26 312 0672 &#9679; customer.service@falduiven.com
      </td>
      <td style="vertical-align:bottom;text-align:right;white-space:nowrap;">
        print date<br>
        <b>{{ fmt_dmy_datetime_tz(doc.printed_on) if fmt_dmy_datetime_tz is defined else doc.printed_on }}</b>
      </td>
    </tr>
  </table>
</div>
""").strip()

SAMPLE_LABEL_HTML = (r"""
{%- set snapshot = (json.loads(doc.printed_data) if doc.printed_data else {}) or {} -%}
{%- set s = snapshot -%}
{%- set printed_name = frappe.db.get_value('User', doc.printed_by, 'full_name') if doc.printed_by else '' -%}
{#- Layout per the WO workshop minutes (20240916) section 3 "Sample containers for QC" mockup:
    product name as the title, CHARGE Nr., ARTIKEL Nr. (+ Oud), then the printed-by footer.
    FAL feedback 24-09-2026 #5: no "MONSTER" wording and no container count. -#}
<div style="width:90mm;border:1px solid #000;padding:3mm;font-family:Arial,Helvetica,sans-serif;font-size:10pt;box-sizing:border-box;">
  <div style="font-weight:bold;font-size:11pt;margin-bottom:1mm;">{{ s.get('item_name') or doc.item_code or '' }}</div>
  <table style="width:100%;border-collapse:collapse;font-size:10pt;line-height:1.45;">
    <tr><td style="white-space:nowrap;padding-right:4mm;width:28mm;">CHARGE Nr.</td>
        <td colspan="2" style="font-weight:bold;">{{ doc.batch or '' }}</td></tr>
    <tr><td style="padding-right:4mm;">ARTIKEL Nr.</td>
        <td>{{ doc.item_code or '' }}</td>
        <td style="text-align:right;">{% if s.get('old_article_number') %}(Oud {{ s.get('old_article_number') }}){% endif %}</td></tr>
  </table>
""" + _FOOTER.replace("border-top:1px solid #000", "border-top:2px solid #000") + r"""
</div>
""").strip()


def _create_or_update(name, html):
    if frappe.db.exists("Print Format", name):
        frappe.db.set_value("Print Format", name, "html", html)
    else:
        frappe.get_doc({
            "doctype": "Print Format",
            "name": name,
            "doc_type": "Label Print Ledger",
            "module": "Medo Compliance",
            "standard": "No",
            "custom_format": 1,
            "print_format_type": "Jinja",
            "html": html,
        }).insert(ignore_permissions=True)


def _link(label_type, print_format):
    if frappe.db.exists("Label Type", label_type):
        frappe.db.set_value("Label Type", label_type, "print_format", print_format)


def execute():
    if not frappe.db.exists("DocType", "Label Print Ledger"):
        return  # doctype not migrated yet

    _create_or_update(CONTAINER_LABEL_NAME, CONTAINER_LABEL_HTML)
    _link("Receipt Crate", CONTAINER_LABEL_NAME)

    _create_or_update(WEIGHING_LABEL_NAME, WEIGHING_LABEL_HTML)
    _link("Weighing", WEIGHING_LABEL_NAME)

    _create_or_update(SHIPPING_LABEL_NAME, SHIPPING_LABEL_HTML)
    _link("Shipping", SHIPPING_LABEL_NAME)

    _create_or_update(SAMPLE_LABEL_NAME, SAMPLE_LABEL_HTML)
    _link("Sample", SAMPLE_LABEL_NAME)
