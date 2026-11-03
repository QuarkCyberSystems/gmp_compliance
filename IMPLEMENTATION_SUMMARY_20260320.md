# Implementation Summary — Client UAT Feedback (argyro_comments.pdf)

**Date:** 2026-03-20

---

## DONE

### A. Manufacturer (2 items)
- **A1.** Hidden "Valid to Date of Certification" field (`custom_valid_to_date_of_certification` → `hidden: 1`)
- **A2.** Hidden "Current CEP/DMF" on Manufacturer via property setter (`Manufacturer-current_cepdmf-hidden`). Added `current_cepdmf` Data field to Supplier Status DocType in the certification section.

**Files:** `custom/manufacturer.json`, `doctype/supplier_status/supplier_status.json`

### B. Manufacturing Chain Table — Activity Bug Fix
- **B1.** Set `editable_grid: 0` to fix "selecting one activity selects all" bug with Table MultiSelect.

**File:** `doctype/manufacturer_chain_table/manufacturer_chain_table.json`

### C. Supplier Status — Field Changes (5 items)
- **C1.** Moved `custom_batch_counter` in field_order from after `column_break_rqtn` to after `custom_manufacturer_reduced_testing_evaluation_date`
- **C2.** Renamed "Vendor Unit (UoM)" → "Vendor UoM"
- **C3.** Renamed "Supplier Score" → "Manufacturer Score" + changed `Int` → `Float`
- **C4.** Renamed "Supplier Certification Type" → "Manufacturer Certification Type"
- **C5.** Added `read_only_depends_on: "eval:doc.custom_estatus_ != 'Approved'"` on Default for Purchase

**File:** `doctype/supplier_status/supplier_status.json`

### D. Address/Contact Refresh Bug Fix
- **D1.** Removed duplicate `frappe.contacts.render_address_and_contact(frm)` call and non-existent `frappe.contacts.contact(frm)` call. Added manufacturer address/contact re-fetch on form refresh.

**File:** `public/supplier_specific_item.js`

### E. Workflow — Activate "Supplier Status" Workflow
- **E1.** Replaced "Supplier Status Approval" (3 transitions) with old "Supplier Status" workflow (8 transitions: Submit, Approve, Block from Pending, Block from Approved, Expire(job) x2, Update x2). Set `workflow_state_field: "custom_estatus_"` — single source of truth, no sync needed. Updated hooks.py fixture filter.
- **E2.** Fixed `status_expired()` scheduler to use `frappe.db.set_value()` (bypasses workflow validation). Sets `docstatus: 2` for Expired state.

**Files:** `fixtures/workflow.json`, `controller/supplier_specific_item.py`, `hooks.py`

### F. Supplier Status — List View
- **F1.** Set `in_list_view: 1` on: Supplier Name, Manufacturer, Item Name, Status

**File:** `doctype/supplier_status/supplier_status.json`

### G. SSL Enforcement on PO & PR
- **G1.** Restructured `update_psi_bath_count()` with two-level filter: `custom_category == "Commercial"` first (R&D/IMP skip SSL entirely), then `has_batch_no` for batch counter increment.
- **G2.** Non-Approved SSL at PR time: allows receipt, sets `Batch.custom_status = "Blocked"`, shows orange warning instead of throwing error.

**File:** `controller/purchase_receipt.py`

### H. Batch Counter Reset — Configurable
- **H1.** Added `batch_counter_reset_frequency` Select field (Yearly / Semi-Annual) to Medo Settings.
- **H2.** New `reset_batch_counters()` scheduler job runs monthly, checks Medo Settings for frequency, resets on Jan 1 (Yearly) or Jan 1 + Jul 1 (Semi-Annual).

**Files:** `doctype/medo_settings/medo_settings.json`, `controller/supplier_specific_item.py`, `hooks.py`

### I. ISC Full Testing Checkbox
- **I1.** Added `full_testing` Check field ("Full Testing?") to Inventory Status Change DocType.

**File:** `doctype/inventory_status_change/inventory_status_change.json`

---

## BOM Changes (argyro_bom_comments.pdf — 23.03.26)

### 1. BOM Workflow
- **1a.** Added 3 missing transitions: Send Back (RA → Draft), Send Back (QP → Draft), Reject (QA from Draft → Rejected). Renamed Draft→Pending RA Review action from "Approve" to "Submit".
- **1b.** Released state `allow_edit` changed from "QP" to "System Manager" — prevents editing Released BOMs.
- **1c/1d.** Copy BOM: **No change needed** — Frappe's Menu → Duplicate already works.
- **1e.** E-signatures: **No change needed** — already implemented via `before_workflow_action` + Signature Log.

**File:** `fixtures/workflow.json`

### 2. BOM Print Format
- **2a.** "Storage Conditions" → "Storage Facilities"
- **2b.** Lot Size now shows UOM (e.g., "1000 Kg")
- **2c.** Shelf Life now shows "days" suffix
- **2d.** Removed "BOM Rev. Code" line
- **2e.** Material remarks now print below each material row (conditional)

**File:** `print_format/bom_print/bom_print.json`

---

### Pending Update Workflow State (added 2026-03-27)
- Added new "Pending Update" workflow state (doc_status: 1, allow_edit: QA Admin group)
- Added "Pending Update" option to `custom_estatus_` Select field
- Transitions: Approved → Request Update → Pending Update, Pending Update → Approve → Approved, Pending Update → Block → Blocked
- Removed old transitions: Approved → Update → Pending, Blocked → Update → Pending
- Set `allow_on_submit: 1` on all 44 data fields (required for field editing on submitted docs)

**Files:** `fixtures/workflow.json`, `doctype/supplier_status/supplier_status.json`

### BOM Workflow & Print Format (added 2026-03-27)
- Added 3 BOM workflow transitions: Send Back (RA→Draft, QP→Draft), Reject from Draft
- Renamed Draft→Pending RA action from "Approve" to "Submit"
- Changed Released state allow_edit to System Manager (read-only for regular users)
- Print format updated in DB: Storage Facilities, Lot Size+UOM, Shelf Life+days, removed BOM Rev Code, added per-material remarks

**Files:** `fixtures/workflow.json`, `print_format/bom_print/bom_print.json` (+ DB update)

---

## POST-DEPLOYMENT STEPS REQUIRED

### E3. Data Cleanup (one-time SQL after `bench migrate`)
```sql
-- Fix docstatus to match workflow states
UPDATE `tabSupplier Status` SET docstatus = 1
WHERE custom_estatus_ IN ('Open', 'Pending', 'Approved', 'Blocked') AND docstatus != 1;

UPDATE `tabSupplier Status` SET docstatus = 2
WHERE custom_estatus_ = 'Expired' AND docstatus != 2;

-- Deactivate old workflows
UPDATE `tabWorkflow` SET is_active = 0 WHERE name = 'Supplier Status Approval';
UPDATE `tabWorkflow` SET is_active = 0 WHERE name = 'Supplier Specific Item';
```

---

### G3. Default for Purchase — PO Auto-Populate
- **G3.** Modified `to_check_item_category()` to find the default SSL (`custom_dfault_for_purchase == 1`, Approved). When found, returns SSL data to the JS callback which auto-populates PO Item fields: `supplier_part_no`, `manufacturer`, `uom`.

**Files:** `controller/purchase_order.py`, `public/purchase_order.js`

---

## PENDING (Not Implemented)

### J. Reduced Testing Report
PDF item 15: Script Report showing batch counter progress.
- **Status:** Requirements need clarification (row granularity, filter parameters, threshold configuration, "Full Testing?" column source)
- **Files to create:** `medo_compliance/report/reduced_testing/` (4 files)

---

## Files Modified

| File | Changes |
|------|---------|
| `custom/manufacturer.json` | A1: hidden valid_to_date, A2: property setter for current_cepdmf |
| `doctype/supplier_status/supplier_status.json` | A2: added current_cepdmf field, C1-C5: field changes, F1: list view columns |
| `doctype/manufacturer_chain_table/manufacturer_chain_table.json` | B1: editable_grid → 0 |
| `doctype/inventory_status_change/inventory_status_change.json` | I1: full_testing checkbox |
| `doctype/medo_settings/medo_settings.json` | H1: batch_counter_reset_frequency field |
| `public/supplier_specific_item.js` | D1: address/contact refresh fix |
| `controller/supplier_specific_item.py` | E2: status_expired() fix, H2: reset_batch_counters() |
| `controller/purchase_receipt.py` | G1: two-level filter, G2: non-approved → batch Blocked |
| `controller/purchase_order.py` | G3: default SSL lookup returns data for auto-populate |
| `public/purchase_order.js` | G3: auto-populate supplier_part_no, manufacturer, uom from default SSL |
| `fixtures/workflow.json` | E1: replaced Supplier Status Approval with Supplier Status; BOM: added 3 transitions (Send Back ×2, Reject from Draft), renamed Draft action to Submit, Released allow_edit → System Manager |
| `print_format/bom_print/bom_print.json` | Renamed Storage Conditions→Storage Facilities, added UOM to Lot Size, added "days" to Shelf Life, removed BOM Rev Code, added per-material remarks |
| `hooks.py` | E1: workflow fixture filter, H2: monthly scheduler |
