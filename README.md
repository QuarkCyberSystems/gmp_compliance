## GMP Compliance

GMP (Good Manufacturing Practice) compliance for pharmaceutical manufacturing on Frappe / ERPNext:
supplier and manufacturer qualification, batch quarantine and release, approval workflows with
e-signatures, assay-adjusted Work Orders, a controlled dispensing and weighing flow, and GMP labels.

> Formerly `medo_compliance`. Renamed to `gmp_compliance` (module "GMP Compliance") in November 2026;
> sites that still run `medo_compliance` stay on the old repository.

### Compatibility

| | Version |
|---|---|
| Frappe | v16 (tested on 16.61.0) |
| ERPNext | v16 (tested on 16.61.0) |
| HRMS | required: the app links Department to HRMS's *Department Approver* |
| Python | 3.10+ |

### Installation

```bash
cd ~/frappe-bench
bench get-app https://github.com/QuarkCyberSystems/gmp_compliance.git
bench --site <site> install-app hrms          # if not installed yet
```

Finish the ERPNext setup wizard on the site first (company, fiscal year, root supplier groups), then:

```bash
bench --site <site> install-app gmp_compliance
bench build --app gmp_compliance
```

On install the app runs its patches once (Label Types, label print formats, dispensing route,
Inventory Status dimension), creates the Workflow States and Actions its workflows use, and turns on
*Stock Settings > Activate Serial / Batch No for Item*, which batch tracking needs on v16.

To upgrade an existing site: `bench update --pull` or `git pull`, then `bench --site <site> migrate`.

### What it covers

- **Supplier and manufacturer qualification**: Supplier Status per item (Open, Approved, Blocked, Expired),
  Manufacturer and Manufacturer Chain, supplier documents and certifications, reduced-testing tracking.
  Purchase Orders are checked against qualified suppliers.
- **Purchase Order approval**: Department, Logistics, Purchasing Manager and Final approval steps.
- **Batch status**: every batch carries an Inventory Status (Quarantine, Released, Conditional Released,
  Rejected...) as an inventory dimension. Inventory Status Change moves stock between statuses under
  transition rules, with a batch audit trail.
- **BOM approval**: Draft, RA review, QP review, Released. Work Orders accept Released BOMs only.
- **Work Orders**: Draft, Firmed, Released, with batch and assay on required items. Quantities are
  adjusted for the batch's assay (an under-potent API raises the API and lowers the filler).
- **Dispensing and weighing**: Pick List with FEFO from Released batches only, then Stores, Weighing
  Staging, Weighing Room, weighing against the required quantity with tolerances, and returns.
- **Labels**: receipt crate, batch release, weighing, intermediate, sample and shipping labels with QR
  codes, logged in the Label Print Ledger.
- **E-signatures and roles**: signature log on GMP transitions, narcotic approver list.
- **Reports**: Inventory Status Balance, Inventory Status Change Report, Reduced Testing, Weighing
  Report, Work Order Stock Demand.

### Demo and checks

A complete production run on test masters, from purchase to finished-goods release:

```bash
bench --site <site> execute gmp_compliance.demo.masters.setup --kwargs "{'company': '<Company>'}"
bench --site <site> execute gmp_compliance.demo.e2e.run --kwargs "{'company': '<Company>'}"
bench --site <site> execute gmp_compliance.demo.checks.run --kwargs "{'company': '<Company>'}"
```

`e2e.run` goes through 7 stages: purchase, raw-material release, BOM, Work Order, dispensing and
weighing, manufacture, finished-goods release. `checks.run` runs 16 compliance checks
(qualification, guards, e-signatures and roles, reports, print formats). Use a test site: both create
documents.

### Tests

```bash
cd ~/frappe-bench/sites
../env/bin/python -m pytest ../apps/gmp_compliance/gmp_compliance/tests --site <test-site>
```

Needs pytest in the bench env (`bench setup requirements --dev`, or `uv pip install pytest`) and a
site with the setup wizard done and `gmp_compliance` installed. The fixtures create their own masters.

- `tests/unit`: batch expiry and retest scheduler, batch-date guard, e-signatures, item rename,
  batch series, minimum-stock alert, repack containers, planned-lot prefill, and the Inventory
  Status transition rules. Each test is rolled back.
- `tests/integration`: one production run stage by stage, from Quarantine receipt to
  finished-goods release, asserting each stage. These documents stay on the site.

### Documentation

See [`docs/`](docs/): user manual, architecture, GMP compliance design, API and security notes.

### License

MIT, see [LICENSE](LICENSE).
