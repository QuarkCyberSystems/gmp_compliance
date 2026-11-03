# Phase 5 — Migration off Batch Status Balance (RUNBOOK)

**Status:** EXECUTED on UAT 2026-06-13 (backup 20260613_113908). Companion to
[INVENTORY_STATUS_DIMENSION_PLAN.md](INVENTORY_STATUS_DIMENSION_PLAN.md).

## Execution outcome (UAT)
- **Step 1 classify:** `patches/migrate_batch_status_balance_to_ledger.py` — `run()` (BSB-based, 66 system
  Stock Entries) + `classify_remaining_to_quarantine()` (bulk default, batch+non-batch). Classified all
  REACHABLE stock. **~229K qty residue left Unclassified** = unreclassifiable UAT junk: ~185K stock in
  SLEs with NO batch linkage (can't reclassify without a batch) + ~42K serial items with thousands of
  serials. Accepted as throwaway UAT data; under Enforce those specific junk items can't move.
- **Steps 2–4 + Enforce:** done. Scheduler/`doc_active_and_deactive` rerouted through the ledger; 5 BSB
  write-hooks + R&D-block + custom_status dual-write retired; masters consolidated to `Inventory Status`;
  `Batch Status` + `Inventory State` + `Batch Status Balance` doctypes DELETED. Enforce LIVE.
- Full regression green: receive→auto-Quarantine→ISC release(15)→get_released_qty=15→scheduler expire→all
  Rejected→batch auto-disabled; GMP move without a from-status is blocked.

### Implementation note discovered during execution
A single reclassification Stock Entry must NOT span multiple SOURCE statuses (the per-dimension
negative-stock check trips). `inventory_status.emit_reclassification()` emits **one SE per source status
and commits between them**; both the ISC and the lifecycle scheduler use it.

### PRODUCTION go-live (no BSB migration needed)
Production has no legacy Batch Status Balance, so Step 1 does not apply. Load opening stock through the
normal flow (Purchase Receipt / Material Receipt) — intake classifies it to the item-group entry status
(Quarantine) automatically; QC then reclassifies via the ISC. Just deploy the app (patch creates the
dimension), set `Medo Settings.gmp_item_groups`, and set `inventory_status_enforcement = Enforce`.

---

## Original plan (for reference)

## Objective
Make the native stock ledger (Inventory Status dimension) the **sole** source of truth:
1. Classify all existing GMP stock in the ledger (today legacy stock is `inventory_status = NULL`
   = "Unclassified"; the intended split lives in the legacy `Batch Status Balance`).
2. Retire the `Batch Status Balance` write paths (5 hooks + the R&D-conversion block) and reroute
   the expiry/retest scheduler through the dimension.
3. Consolidate the three status masters to **Inventory Status**.
4. Flip enforcement `Warn → Enforce`.

## Guiding principle — real stock wins
`Batch Status Balance` may have drifted from actual stock (that drift is the whole reason for this
project). So migration treats the **Stock Ledger on-hand qty as the truth for totals**, and uses
`Batch Status Balance` only as the **desired status split**, reconciling and logging any mismatch.
We never fabricate stock; we only classify stock that actually exists.

---

## Pre-flight
1. Fresh DB backup (`bench --site … backup`), record the file name.
2. Optional: announce a short freeze on GMP stock transactions during the run.
3. Snapshot for the after-report: per GMP batch+warehouse, record actual on-hand (Bin), current
   ledger status balances, and `Batch Status Balance` rows. Save to a migration log.

---

## Step 1 — Classify existing stock (the migration patch)
New idempotent patch `patches/migrate_batch_status_balance_to_ledger.py`. For each **GMP** batch
with on-hand stock, per warehouse:

```
actual      = on-hand qty in the ledger for (batch, warehouse)            # truth for total
unclassified= ledger qty with inventory_status IS NULL for (batch, wh)    # what we can classify
desired     = { status: qty } from Batch Status Balance for (batch, wh)   # intended split
```

Build ONE system reclassification Stock Entry per batch (Material Transfer, source wh == target wh),
one row per desired status, moving `inventory_status = NULL → to_inventory_status = status`,
`qty = min(desired_qty, remaining_unclassified)`. Flag `from_inventory_status_change = True` so the
guard/defaulting skip it. `validate_negative_stock` guarantees we never classify more than exists.

Reconciliation, all **logged** to the migration log (no silent changes):
- **desired_total > unclassified** (BSB claims more than is on hand → drift): classify what exists,
  log the shortfall per status.
- **unclassified > desired_total** (more real stock than BSB accounted): leftover handling — see
  Decision A.
- **on-hand but no BSB row**: see Decision A (default classify).
- Already-classified qty (e.g. the few ISC reclassifications already done) is left as-is; only the
  NULL bucket is touched.

Output: a CSV/print log of every (batch, warehouse, status, moved, shortfall, leftover) for QA review.

## Step 2 — Reroute the expiry/retest scheduler
Rewrite `controller/batch.py`:
- `move_all_balances_to_status(batch, to_status)` → emit a system reclassification Stock Entry that
  moves the batch's current ledger statuses → `to_status` per warehouse (same mechanism as ISC),
  instead of editing Batch Status Balance.
- `batch_status_change` (expiry → Rejected + "Expired" remark; retest overdue → Quarantine) calls the
  rewritten helper. (Decision C: should these auto-moves bypass the transition-rule matrix? They are
  system-driven lifecycle events, so yes — but they should be audited via the Stock Entry + a remark.)
- `doc_active_and_deactive` → derive "disable batch" from the ledger (all on-hand qty in Rejected)
  rather than the scalar `Batch.custom_status`.

## Step 3 — Retire Batch Status Balance writes
- Remove hooks: `stock_entry.reduce_batch_status_balance_qty` / `increase_stock_during_cancel`
  (Manufacture consumption already carries `inventory_status=Released` via Phase 2 defaulting),
  `purchase_receipt.reduce_batch_status_balance_qty_during_cancel` (cancel reversal is handled by the
  stock ledger natively).
- `batch.set_lot_number`: drop the Batch Status Balance seeding (Phase 2 intake tags new stock); keep
  the vendor-lot / date copying.
- `controller/item.py` R&D-conversion block (lines ~52–77): remove the Batch Status Balance
  manipulation; the existing Stock Entry already moves real stock and the dimension follows it.
- `purchase_receipt.update_psi_bath_count`: drop the legacy `Batch.custom_status="Blocked"` dual-write
  (keep only the ledger `inventory_status="Blocked"`).
- Leave the `Batch Status Balance` **doctype + data in place, read-only** for one release (rollback
  safety); delete in a later cleanup once confident (Decision D).

## Step 4 — Consolidate status masters to "Inventory Status"
The dimension already uses `Inventory Status` (5 values). Repoint everything else off `Batch Status`:
- Change Link `options` from `Batch Status` → `Inventory Status` on: `Inventory Status Table.current_status`,
  `Inventory Status Transition Rule.from_status` / `.to_status`, `Item Group.custom_entry_status`,
  `Batch.custom_status`.
- Pre-check: every value currently referenced exists in `Inventory Status` (it does — identical names),
  so re-linking is safe and needs no data rewrite.
- Then delete the `Batch Status` and `Inventory State` master doctypes/records (Decision D).
- Re-export the transition-rule fixture if its linked doctype label changes.

## Step 5 — Flip enforcement
After Step 1 verification is clean: set `Medo Settings.inventory_status_enforcement = Enforce`
(Decision E: immediately, or soak in Warn for N days first). From then, GMP outgoing movements without
a status are blocked server-side.

---

## Verification (post-run)
- For every GMP batch+warehouse: `Σ ledger status balances == on-hand qty` and `Unclassified == 0`
  (or only the logged, accepted leftovers).
- `get_released_qty` per batch == old `Batch Status Balance` Released (within logged drift).
- Batch dashboard shows fully-classified stock; `work_order_stock_demand` available stock is non-zero
  where stock exists.
- Re-run `tests/verify_transition_rules` (after pointing it at the ledger) and a full receive → ISC →
  WO-release → consume regression on a test batch.
- Reconciliation report: list any batch where ledger total ≠ Bin qty (should be none).

## Rollback
`Batch Status Balance` data is only **read** during migration, never altered → it remains the intact
fallback. To roll back: cancel the system migration Stock Entries (reverts the ledger to NULL),
set enforcement back to `Warn`, and re-enable the retired hooks (git revert). DB backup from pre-flight
is the last resort.

---

## Decisions needed before running
- **A. Leftover / un-accounted stock** (on-hand with no BSB status, or on-hand > BSB total):
  default-classify to the item's entry status (**Quarantine**) and log? — recommended — or leave NULL
  and report for manual classification? (Leaving NULL means it can't move once Enforce is on.)
- **B. Scope:** migrate all GMP batches with on-hand stock (recommended), or only batches that have
  `Batch Status Balance` rows?
- **C. Scheduler auto-moves** (expiry→Rejected, retest→Quarantine): bypass the transition-rule matrix
  as system lifecycle events (recommended, still audited via Stock Entry + remark)?
- **D. Masters & doctype:** delete `Batch Status` + `Inventory State` and the `Batch Status Balance`
  doctype now, or keep them read-only for one release as rollback safety (recommended)?
- **E. Enforce timing:** flip to Enforce immediately after a clean verification, or soak in Warn for a
  defined period first?
