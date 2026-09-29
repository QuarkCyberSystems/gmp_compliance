# Inventory Status as a Stock-Ledger Dimension — Implementation Plan

**Status:** Phases 1–5 + GMP consolidation done (2026-06-12/13) on UAT. Enforce is LIVE.
`Batch Status Balance` retired and deleted; status lives solely in the stock-ledger dimension.
**Why:** see [GMP_COMPLIANCE_DESIGN.md](GMP_COMPLIANCE_DESIGN.md) §3. The legacy `Batch Status Balance`
parallel ledger drifts from real stock. This redesign makes inventory status a native ERPNext
**Inventory Dimension** so status quantity lives *inside* the Stock Ledger.

## Architecture
- Inventory Dimension **"Inventory Status"** (master doctype `Inventory Status`, 5 values:
  Quarantine / Released / Blocked / Rejected / Conditional Released), `apply_to_all_doctypes`,
  `validate_negative_stock=1`, `mandatory_depends_on="doc.custom_is_gmp"`.
- Status becomes a column on every Stock Ledger Entry (`inventory_status`). One batch can hold qty
  in multiple statuses (separate SLE rows). Transfers/consumption/cancels carry status natively.
- **GMP-scoped:** `Item.custom_is_gmp` (from `Medo Settings.gmp_item_groups`) fetched onto stock
  lines; non-GMP items are exempt (status stays empty, negative-stock guard only fires on tagged rows).

## Key findings (constrain the design)
1. `mandatory_depends_on` is **client-side only** (absent from Frappe server validation) → a
   **server-side guard** is required for GMP integrity; the mandatory flag is UX only.
2. Empty `from`-status on a GMP **outgoing** line manufactures phantom stock (drains a null-status
   bucket negative). The guard must require a from-status on GMP outgoing movements.
3. Inventory Dimension `condition` field is a **no-op** in this ERPNext v15 (`get_evaluated_inventory_dimension`
   appends the row in both branches). Applying a dimension to **"Serial and Batch Entry"** does nothing
   (ignored); value flows to SLE only from the **line-item** row. Hence `apply_to_all_doctypes` at line level.
4. This site tracks batches via **Serial and Batch Bundles** — SLE.`batch_no` is often null; per-batch
   reads must resolve through bundle entries (see `api/api.py get_batch_status_balances`).

## Status field by direction (exact)
| Voucher / line | Direction | Field | GMP default |
|---|---|---|---|
| Purchase Receipt Item | incoming | `inventory_status` (bare) | entry status (Quarantine); **Blocked** if SSL not approved |
| Stock Entry Detail — receipt / FG (`t_warehouse`) | incoming | `to_inventory_status` | Quarantine |
| Stock Entry Detail — Manufacture consumption (`s_warehouse`, raw) | outgoing | `inventory_status` (from) | Released |
| Stock Entry Detail — transfer (both whs) | both | `inventory_status` = `to_inventory_status` | current status |
| Delivery Note Item | outgoing | `inventory_status` (from) | Released |

## Enforcement staging (critical)
`Medo Settings.inventory_status_enforcement` = **Off / Warn / Enforce** (default **Warn**).
- **Warn** (Phase 2): guard `msgprint`s but does not block — so movements of not-yet-migrated
  ("Unclassified") stock keep working.
- **Enforce** (after Phase 5 migration classifies all stock): guard throws.

## Phases
- **Phase 1 — Foundation (DONE).** Idempotent patch `patches/setup_inventory_status_dimension.py`:
  Inventory Status master, `Item.custom_is_gmp` (+ backfill, + `controller/item.py set_is_gmp_flag`
  hook), fetch fields on PR Item / Stock Entry Detail / Delivery Note Item, the Inventory Dimension.
  Batch form dashboard panel "Inventory Status Balances" reads the ledger (`api/api.py`).
- **Phase 2 — Intake wiring + server-side guard (THIS).** New `controller/inventory_status.py`
  (`is_gmp_item`, `entry_status`, `enforcement_mode`, `guard_stock_doc`); default status on PR /
  Stock Entry receipt+FG+consumption lines; guard wired on Stock Entry / Purchase Receipt / Delivery
  Note `validate` (Warn). `Medo Settings.inventory_status_enforcement` field.
- **Phase 3 — ISC rewrite (DONE).** `inventory_status_change.py on_submit` builds + submits a
  Material Transfer Stock Entry (same warehouse, `inventory_status`→`to_inventory_status`) and links
  it on `ISC.stock_entry`; `on_cancel` cancels it. `get_table` reads current balances from the SLE
  dimension (bundle-aware); blank/"Unclassified" source skips the transition-rule matrix (first-time
  classification of legacy stock). `guard_stock_doc`/defaulting skip ISC-generated entries
  (flag `from_inventory_status_change`). `get_released_qty` (WO release gate) repointed to the ledger.
  Proven: receive 16 Q → ISC release 15/block 1 → ledger split + get_released_qty=15 → cancel reverts.
- **GMP consolidation (DONE).** Single source = `Medo Settings.gmp_item_groups`, ancestor-aware, via
  `controller/inventory_status.py` (`gmp_item_groups`/`is_gmp_item`). Trickles to `Item Group.custom_is_gmp`
  + `Item.custom_is_gmp` on Medo Settings save (authoritative). All readers (PO/PR/item/dimension) repointed.
  List set to 5 parents (Raw Material, Semi Finished, Finished Product, Packaging Materials, Non-BOM Materials);
  117 items GMP, R&D excluded.
- **Phase 4 — Repoint remaining reads (DONE).** `work_order_stock_demand` report now sums the SLE
  dimension by item+status (was Batch Status Balance). The reduced-testing report does not read
  Batch Status Balance. Dashboard / ISC grid / WO release gate were repointed in earlier phases.
  Remaining Batch Status Balance references are all WRITES (5 mutation hooks + the R&D-conversion
  block in item.py) → retired in Phase 5, plus tests → updated in Phase 6.
- **Phase 5 — Migrate + consolidate (CHECKPOINT, destructive).** Convert Batch Status Balance rows →
  opening status-tagged stock; consolidate masters to `Inventory Status` (retire `Batch Status`,
  `Inventory State`); retire Batch Status Balance + its 5 mutation hooks; reroute the expiry/retest
  scheduler through reclassification; flip enforcement to **Enforce**.
- **Phase 6 — Regression + docs.** Full flow (receive → ISC split → WO release gate → consume).

## Verification & rollback
Each phase proven on throwaway GMP + non-GMP batches (rolled back). DB backup `20260612_181135`
taken before Phase 1. Phase 2 is additive (hooks + a Warn-default flag) → zero blocking; reversible
by removing the hook lines / setting enforcement Off.
