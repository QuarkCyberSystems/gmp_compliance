# GMP Compliance Design Review — medo_compliance

**Date:** 2026-06-12
**Scope:** `apps/medo_compliance` (+ `apps/medochemie` weighing module, `apps/weighing_scale` prototype)
**Frame of reference:** EU GMP (Annex 11 — computerised systems, Annex 16 — QP release), 21 CFR Part 11, ALCOA+ data integrity.
**Authoritative specs:** FAL workshop minutes — Inventory & Warehouses (23.09.2024), Release of Batches (02.10.2024), Work Orders Master Data (16.09.2024), plus UAT feedback 18.03.26 / 30.03.26 / 03.06.26.

---

## 1. Executive summary

The app implements a credible **GMP decision and gating layer** on top of ERPNext Manufacturing/Stock:

- A purpose-built **inventory-status model** (Batch Status / Batch Status Balance / Inventory Status Change / Inventory Status Transition Rule) that supports the spec's core requirement: splitting one batch's quantity across multiple statuses per warehouse.
- **Supplier qualification gating** (approved Supplier Status required to order/receive GMP materials; unapproved → batch Blocked) with batch counters and a Reduced Testing report.
- A **role-based transition matrix** (QC / QP per item group) enforced server-side.
- **Workflows** for BOM, Work Order, Supplier Status, and tiered Purchase Order approval.
- **Password re-authentication** on the most sensitive edits (Batch, ISC submit, BOM workflow).

The principal weaknesses are **data-integrity and architectural**, not feature coverage:

1. **The Batch Status Balance is a parallel ledger** maintained by ad-hoc hooks; it is not derived from the Stock Ledger and **drifts from real stock** (transfers ignored, warehouse-agnostic decrements, cancel wipes splits). This is the single most important design issue.
2. **There is no actual test-result management** — "testing" is a manual checkbox plus sampling master data; no specifications/limits, observed values, pass/fail, or CoA.
3. **E-signature and audit-trail controls are partial and client-side**, so they are bypassable and not Part 11 / Annex 11 defensible as-is.
4. **Two parallel weighing/dispensing implementations** that don't share data, with an unshipped scale backend; narcotics double-signature, campaign dispensing, true batch genealogy, Master Batch Record, and most GMP labels are scaffolding or absent.

The two questions you raised are answered directly in §3 (multi-status per batch) and §4 (testing logic).

---

## 2. What we have — current architecture

### 2.1 Compliance data model (the status triad)
| Doctype | Role | Notes |
|---|---|---|
| **Batch Status** | Controlled vocabulary of statuses | `status_name` only. Seeded: Released, Quarantine, Blocked, Rejected, Conditional Released. |
| **Batch Status Balance** | Source-of-truth rows `(batch_no, warehouse, status, qty)` | Standalone doctype, not child, not submittable. Read by `get_released_qty`. |
| **Inventory Status Change (ISC)** | Submittable transaction that moves qty between statuses | `ISC{YY}{#####}`; child grid + e-signature tab + password gate. |
| **Inventory Status Table** | Child grid of ISC | One row per source `(warehouse, current_status, qty)`; 5 target columns (quarantine/released/conditional_released/blocked/rejected). |
| **Inventory Status Transition Rule** | RBAC matrix `(from, to, role, item_group, active)` | 36 seeded fixtures; ancestor-aware item-group matching. |

### 2.2 Supplier qualification & purchasing
- **Supplier Status** (approved-supplier list) with `custom_estatus_` and a **Supplier Status** workflow.
- PO `validate` (`controller/purchase_order.py:check_psi`) blocks GMP-item POs without an Approved Supplier Status; item picker filtered to approved SSLs.
- PR `before_submit` (`controller/purchase_receipt.py`) increments the batch counter when approved; **sets the received Batch to Blocked when not approved** (matches spec).
- Batch-counter yearly/semi-annual reset scheduler (`controller/supplier_specific_item.py`, monthly job).

### 2.3 Manufacturing flow
- **Work Order** workflow: Draft → Firmed → QC to release → To Release (submit) → Released; default Released-BOM selection; factorizing math for API/excipient; post-submit released-lot selection (recent change).
- **Dispensing Entry** created per required-item line from the WO.
- **Weighing module** (`apps/medochemie/weighing_module`): Job Card "Start Weighing" → modal → WebSocket scale client (`ws://localhost:8765`) → records `weighted_qty`, prints Weighing Label.

### 2.4 Records, signatures, scheduler
- **Signature Log** + password re-auth on Batch save, ISC submit, BOM workflow actions.
- Daily scheduler: expiry → Rejected (+"Expired" remark), retest overdue → Quarantine; batch enable/disable by status.

---

## 3. ⭐ Managing multiple inventory statuses for one batch

**This is the right question — and the model already supports the requirement, but the implementation has integrity gaps.**

### 3.1 How it works today
The spec (Release of Batches, 02.10.2024, line 105): *"for one batch with qty = 16 kg, the user can release 15 kg but block 1 kg."*

The model represents this as **multiple `Batch Status Balance` rows**, one per `(batch_no, warehouse, status)`, whose `qty` values sum to the batch total. A 16 kg batch becomes e.g.:

```
BATCH-X | WH-Main | Quarantine | 16     ← initial
   │  Inventory Status Change (ISC): from Quarantine, release 15, block 1
   ▼
BATCH-X | WH-Main | Quarantine        | 0
BATCH-X | WH-Main | Released          | 15
BATCH-X | WH-Main | Blocked           | 1
```

The **ISC** is the controlled transaction:
1. `get_table()` loads one grid row per existing balance bucket (warehouse + current status + available qty).
2. The user enters target quantities across the 5 status columns.
3. `validate()` rejects negatives and `moved > available` per row (partial moves allowed — remainder stays in source).
4. `before_submit` enforces the **transition-rule matrix** (role × item-group × from→to, ancestor-aware) and records the e-signature.
5. `on_submit` decrements the source status and increments each target status in `Batch Status Balance`.

`get_released_qty(batch, warehouse)` (consumed by the Work Order release gate) simply sums the Released balance rows.

**Verdict: the per-batch / per-warehouse / per-status qty-split model is sound and matches the spec.** Bins are modeled as leaf warehouses in the ERPNext warehouse tree (confirmed), so "Warehouse | Bin" granularity is satisfied — *not* a gap.

### 3.2 The critical problem — it is a parallel ledger that drifts
`Batch Status Balance` is **not derived from the ERPNext Stock Ledger**. It is maintained by hand-written hooks, and several paths break qty conservation between the status ledger and real stock:

| Drift source | File | Effect |
|---|---|---|
| Warehouse-agnostic manufacture decrement | `controller/stock_entry.py:reduce_batch_status_balance_qty` | Decrements *all* Released rows for the batch ignoring warehouse; can go negative on cancel. |
| PR cancel wipe | `controller/purchase_receipt.py:reduce_..._during_cancel` | Brute-forces *every* balance row for the batch to 0 — destroys ISC-driven splits. |
| **Transfers not handled** | (none) | A Material Transfer of Released stock to another warehouse does **not** move the Released balance → warehouse dimension drifts immediately. |
| Scheduler moves bypass ISC | `controller/batch.py:batch_status_change` | Expiry/retest moves write balances directly — no rule check, no signature, no audit. |
| No concurrency guard | `inventory_status_change.py` | Grid qty is a snapshot from `get_table`; two concurrent ISCs can double-spend the same stock. |
| No DB uniqueness on `(batch,warehouse,status)` | balance doctype | Integrity depends on code always finding the right row. |
| `Batch.custom_status` scalar vs balance rows | `custom/batch.json` | A single scalar status cannot represent a split and is not kept in sync with the rows. |

### 3.3 Recommended target design
Two viable directions — pick based on appetite for rework:

**Option A (recommended, robust): make status a dimension of real stock, not a side ledger.**
- Drive status off ERPNext's native batch/stock primitives. Either (i) status-specific warehouses (Quarantine/Released/Blocked sub-warehouses under each physical location, with ISC creating *Stock Entries* to move qty between them), or (ii) a custom field on the Serial-and-Batch Bundle ledger entries.
- Status quantity is then always reconciled with the Stock Ledger by construction; transfers, consumption, and cancels are handled by ERPNext.
- ISC becomes a thin doc that *generates the stock movement* + captures signature/rule-check, instead of maintaining its own numbers.
- Trade-off: larger migration; status-warehouses multiply the warehouse tree.

**Option B (lower effort, hardening the current model):**
- Add a DB unique constraint on `(batch_no, warehouse, status)`.
- Re-validate available qty against live balances inside `on_submit` (not the grid snapshot); lock the batch rows during submit to prevent double-spend.
- Handle **warehouse transfers** (Stock Entry "Material Transfer") by moving the corresponding status balance.
- Make decrements/cancels **warehouse- and status-scoped**, and forbid negative balances.
- Route the **scheduler** expiry/retest changes through the same `update_status_balance` + audit path (and ideally a system-generated ISC) so they are rule-checked and logged.
- Add a periodic **reconciliation report**: `Σ Batch Status Balance.qty` vs `Bin/Stock Ledger` qty per batch+warehouse, flagging drift.
- Retire the scalar `Batch.custom_status` or make it a read-only derived summary.

Either way, the **single source of truth must be reconciled with the Stock Ledger** — that is the core fix.

### 3.4 Housekeeping
Legacy/duplicate doctypes appear superseded and should be removed to avoid confusion: **Inventory Status qcs**, **Inventory Status**, **Inventory State** (all near-duplicates of the active triad).

---

## 4. ⭐ Where is the "full testing" logic applied?

**Short answer: there is a *testing-decision flag* and a *reduced-testing report*, but there is no *test-result management*.** "Full testing" here means "did this receipt need full QC vs reduced QC", not captured analytical results.

### 4.1 What exists
- **`full_testing` checkbox** on Inventory Status Change (`inventory_status_change.json`) — a manual `Check`, **not computed**. The spec wants it derived from the Supplier Status / approved-supplier list; today a user ticks it by hand.
- **Reduced Testing report** (`report/reduced_testing/`) — lists received batches (by date range) for manufacturers with `custom_reduced_testing_applied`, showing the SSL batch counter and whatever `full_testing` flag the latest ISC carries. Threshold is **hardcoded to 10**, not "one batch per year".
- **Supplier qualification gating** (§2.2) — the real, working control: approved SSL required to order/receive; unapproved → batch Blocked.
- **Sampling master data** on Item (identification/pulled/reference/external sample quantities) + **FAL Incoming Inspection & Sampling** print formats.

### 4.2 What is missing (gaps)
- **No automated reduced→full decision.** The rule "reduced testing = one batch per year per batch counter" and "flip to full testing on a yearly threshold" is not implemented; the report only displays the counter.
- **`full_testing` is not auto-derived** from Supplier Status — manual and forgeable.
- **No actual QC results.** No doctype captures specifications-with-limits, observed parameter values, pass/fail, or Certificate of Analysis. Stub doctypes (`pharmacopoeia_specification`, `quality_status`, `manufacturer_quality_status`) are single-field labels with empty controllers. ERPNext's standard **Quality Inspection** is present but uncustomised (one remark field) and **not linked** to the Blocked/Released batch-status workflow.
- **Sampling is never deducted from stock.** `qc_samples_qty` (ISC and Batch) and the Item sampling fields are display/master data only; no Stock Entry removes sampled quantity from inventory.

### 4.3 Recommendation
- Auto-compute `full_testing` from Supplier Status + batch counter + reset period; make the threshold configurable in Medo Settings (not hardcoded 10).
- Decide whether QC result capture belongs in this system. If yes, adopt/extend ERPNext **Quality Inspection**: specifications with parameters/limits per item, readings, pass/fail, attach CoA, and **wire QI result → batch status** (fail → Blocked/Rejected; pass → eligible for QP release). If results stay in an external LIMS, define the integration and at minimum capture the disposition + CoA reference on the batch.
- Generate a sampling **Stock Entry (Material Issue)** so sampled quantity leaves sellable/usable stock.

---

## 5. Gaps by area (consolidated)

### 5.1 Data integrity / Part 11 / Annex 11 (highest risk)
- **E-signatures enforced client-side only.** `validate_password` is a separate endpoint; server `save`/`submit` don't verify a signature exists → bypassable via API/console. Re-auth is single-component (password only), not Part 11 §11.200 dual-component.
- **Signature Log is writable AND deletable by role "All"** — signature records can be edited/deleted by any user. Direct §11.10(c)/(e) violation.
- **`track_changes` is off on the core GMP records** (Batch status fields, ISC, Inventory Status Table, Batch Status Balance, Dispensing Entry, Signature Log). Most status/quality changes leave no field-level version history.
- **`Batch Audit Trail` child table is dead and editable** — no code writes it; as editable `Data` it is not tamper-evident.
- **Lifecycle bypasses**: `db.set_value` / `ignore_permissions=True` / raw SQL mutate GMP data outside validation+versioning+signature (PR sets Batch Blocked via `db.set_value`; BOM approver/release identity written from the browser via `bom.js` `db.set_value`; scheduler status moves; `update_modified=False` suppresses the "when changed" signal).
- **Deletion not restricted** on ISC / Batch Status Balance / Dispensing Entry.
- **Signature Log attribution incomplete** — `job_title`/`department` never populated.

### 5.2 Workflow / segregation of duties
- **`allow_self_approval = 1` on every transition of every workflow** — maker can be checker everywhere. Largest SoD finding.
- **Supplier Status workflow is single-role** ("QA Admin group" owns every transition) — no separation between submitting and approving supplier qualification.
- **BOM never reaches docstatus 1** even when "Released" (workflow keeps it at 0); editability guarded only by an app hook, not a DB submit lock.
- **No transition rules for Rejected / Conditional Released** in the ISC matrix, yet those statuses are reachable via scheduler/`db.set_value` — so they bypass the RBAC engine entirely.
- **System Manager bypasses all `only_for` gates** and holds delete on ISC/Signature Log — broad super-user is a Part 11 concern.

### 5.3 Manufacturing / dispensing / weighing
- **Two disconnected subsystems**: medo_compliance **Dispensing Entry** vs medochemie **weighing module** (the latter reads `Work Order.required_items`, not Dispensing Entry). They don't share data.
- **Scale backend unshipped**: the modal is a WebSocket *client* to `ws://localhost:8765` with no server in the repo; a separate `apps/weighing_scale` prototype models serial scales but is unwired.
- **Tolerance check is advisory** (hardcoded 1%, operator can override out-of-tolerance).
- **Narcotics double-signature: not implemented** — only an orphaned `Narcotic Approver List` child table (free-text approver, no User link), an unused `custom_narcotic` flag, and an uncalled approver-lookup API.
- **Campaign / multi-WO dispensing: not implemented.**
- **Weighing completion does not transition the Job Card or create the consumption Stock Entry** — only a reminder message.

### 5.4 Records / traceability / printouts
- **No Master Batch Record** — the "Work Order Print" dispensing sheet is the closest artifact (no operation steps, in-process checks, signatures, yield reconciliation).
- **Batch genealogy / where-used is reconstruct-by-hand** — links exist (FG batch → WO → SO, RM batch → vendor lot) but there's no genealogy tree or one-click trace report.
- **Missing labels** vs spec: intermediate, shipping, sample-container, raw-material container (only Weighing Label exists).
- **Status-change / disposal reports** (Rejected/Released raw-material report; disposal workflow for Rejected/Expired) not built.

### 5.5 Correctness bugs already identified (Work Order audit, 2026-06-12)
Tracked separately; P0 crashers (batch `timedelta(None)`, factorizing div-by-zero) fixed. Open: excipient over-subtraction with multiple excipients, BOM re-fetch wiping custom state, `set_qty_from_bom` clobbering qty, FEFO advisory-only, and standard Start/Pick List bypassing the QC-release gate.

---

## 6. Recommended roadmap (prioritised)

**P0 — Data integrity (do first; these are audit-failing as-is)**
1. Lock down Signature Log perms (no `All` write/delete; restrict delete on ISC/Balance/Dispensing).
2. Enforce e-signature **server-side** (bind the password event to the record action; reject submit without it).
3. Enable `track_changes` on Batch, ISC, Inventory Status Table, Batch Status Balance, Dispensing Entry, Signature Log; populate the Batch Audit Trail (or drop it for native Version).
4. Disable `allow_self_approval` on QC/QP/approval transitions; split the Supplier Status workflow into maker/checker roles.

**P1 — Inventory status integrity (§3.3)**
5. Reconcile Batch Status Balance with the Stock Ledger (Option A target; Option B hardening as interim): handle transfers, scope decrements by warehouse+status, forbid negatives, add uniqueness + concurrency guard, route scheduler moves through the audited path, add a drift-reconciliation report.

**P2 — Testing & QC (§4.3)**
6. Auto-derive `full_testing`; make the reduced-testing threshold configurable; implement the reduced→full decision rule.
7. Decide on QC result management (extend Quality Inspection vs LIMS integration) and wire result → batch status; issue sampling stock.

**P3 — Manufacturing/weighing & records**
8. Unify Dispensing Entry and the weighing module on one data model; ship/define the scale backend; make tolerance enforcement configurable.
9. Implement narcotics double-signature (User-linked, password, witnessed) wired to dispensing; add campaign dispensing if required.
10. Build the Master Batch Record, batch genealogy/trace report, and the missing labels and status-change/disposal reports.

**P4 — Housekeeping**
11. Remove legacy duplicates (Inventory Status qcs / Inventory Status / Inventory State; the duplicate Narcotic Approver List; the orphaned weighing_scale prototype or promote it).

---

## 7. Open questions for FAL / business
- Should batch *status* be backed by real stock movements (status-warehouses) or remain a separate ledger that we reconcile? (Drives §3.3 A vs B.)
- Is QC analytical result capture in scope for ERPNext, or does it live in an external LIMS (integration only)?
- Confirm the reduced→full testing rule precisely (per year? per counter threshold? per item-group?).
- Confirm narcotics dispensing requirements (who signs, what is witnessed, regulatory citation).
- Are status changes to Rejected / Conditional Released meant to go through ISC (and therefore need transition rules), or only via automated lifecycle?
