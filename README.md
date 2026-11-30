## GMP Compliance

GMP (Good Manufacturing Practice) compliance for pharmaceutical manufacturing on Frappe / ERPNext:
supplier and manufacturer qualification, batch quarantine and release, approval workflows with
e-signatures, assay-adjusted Work Orders, a controlled dispensing and weighing flow, and GMP labels.

> The repository is `gmp_compliance`; the Frappe app inside it is still named **`medo_compliance`**
> (module "Medo Compliance"). Use `medo_compliance` in every `bench` command.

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
bench --site <site> install-app medo_compliance
bench build --app medo_compliance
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
bench --site <site> execute medo_compliance.demo.masters.setup --kwargs "{'company': '<Company>'}"
bench --site <site> execute medo_compliance.demo.e2e.run --kwargs "{'company': '<Company>'}"
bench --site <site> execute medo_compliance.demo.checks.run --kwargs "{'company': '<Company>'}"
```

`e2e.run` goes through 7 stages: purchase, raw-material release, BOM, Work Order, dispensing and
weighing, manufacture, finished-goods release. `checks.run` runs 16 compliance checks
(qualification, guards, e-signatures and roles, reports, print formats). Use a test site: both create
documents.

### Documentation

See [`docs/`](docs/): user manual, architecture, GMP compliance design, API and security notes.

### License

MIT, see [LICENSE](LICENSE).
