# Pharma Production User Manual

**Medochemie / FAL Duiven — ERPNext with Medo Compliance**

*Scope: Stock, Purchasing, Manufacturing and the GMP compliance layer (apps `medo_compliance`, `medochemie`, `weighing_scale`).*
*Version: 2026-07-16 · Site: medochemie.quarkcyber.systems*

---

## Table of Contents

- **Part I — Introduction**
  - [1. About This Manual](#1-about-this-manual)
  - [2. System Overview](#2-system-overview)
  - [3. The Production Flow at a Glance](#3-the-production-flow-at-a-glance)
  - [4. Roles & Responsibilities](#4-roles--responsibilities)
- **Part II — Master Data**
  - [5. Item Groups](#5-item-groups)
  - [6. Items](#6-items)
  - [7. Supporting Masters](#7-supporting-masters)
  - [8. Warehouses & the Dispensing Route](#8-warehouses--the-dispensing-route)
- **Part III — Supplier & Manufacturer Qualification**
  - [9. Manufacturers & Manufacturer Chains](#9-manufacturers--manufacturer-chains)
  - [10. Supplier Status (Approved Supplier List)](#10-supplier-status-approved-supplier-list)
- **Part IV — Purchasing & Receiving**
  - [11. Purchase Orders](#11-purchase-orders)
  - [12. Goods Receipt (Purchase Receipt)](#12-goods-receipt-purchase-receipt)
- **Part V — Inventory Status & Batch Release (GMP)**
  - [13. The Inventory Status System](#13-the-inventory-status-system)
  - [14. Releasing a Batch: Inventory Status Change](#14-releasing-a-batch-inventory-status-change)
  - [15. Transition Rules](#15-transition-rules)
  - [16. Automatic Batch Lifecycle](#16-automatic-batch-lifecycle)
  - [17. Enforcement & Stock Movement Guards](#17-enforcement--stock-movement-guards)
- **Part VI — Manufacturing**
  - [18. Bills of Materials (BOM)](#18-bills-of-materials-bom)
  - [19. Work Orders](#19-work-orders)
  - [20. The Dispensing Queue](#20-the-dispensing-queue)
  - [21. The Weighing Console](#21-the-weighing-console)
  - [22. Finishing a Batch (Declared Yield)](#22-finishing-a-batch-declared-yield)
- **Part VII — Labels**
  - [23. The Label System](#23-the-label-system)
- **Part VIII — Signatures, Audit & Reports**
  - [24. Electronic Signatures & Audit Trail](#24-electronic-signatures--audit-trail)
  - [25. Reports](#25-reports)
- **Part IX — Administration**
  - [26. Medo Settings Reference](#26-medo-settings-reference)
  - [27. Manufacturing Settings](#27-manufacturing-settings)
  - [28. Scheduled Background Jobs](#28-scheduled-background-jobs)
  - [29. Reporting Problems (Application Issues)](#29-reporting-problems-application-issues)
- **Appendices**
  - [A. Role Matrix](#appendix-a-role-matrix)
  - [B. Status Transition Matrix](#appendix-b-status-transition-matrix)
  - [C. Common Error Messages](#appendix-c-common-error-messages)
  - [D. Glossary](#appendix-d-glossary)
  - [E. Known Behaviours & Caveats](#appendix-e-known-behaviours--caveats)

---

# Part I — Introduction

## 1. About This Manual

This manual describes how to run pharmaceutical production on the company's ERPNext system, extended with the **Medo Compliance** GMP layer. It covers the four areas the customisations focus on:

1. **Stock** — batch-managed inventory with a GMP inventory-status dimension, container tracking and audited labels.
2. **Purchasing** — supplier/manufacturer qualification, purchase approval, and GMP-gated ordering.
3. **Manufacturing** — Released-BOM control, Work Order lifecycle, the Dispensing Queue and the Weighing Console.
4. **GMP compliance** — electronic signatures, status transition rules, automatic expiry/retest handling, label reprint control and audit reports.

It is written for the people operating the system daily: warehouse staff, purchasers, QC/QP officers, production planners, dispensing/weighing operators and production managers. Standard ERPNext behaviour is only described where our customisations change it.

Throughout the manual:

> **Note** — supplementary information.

> ⚠️ **Warning** — something that will block you or has GMP significance.

Real data from the live system is used in examples (item **21200001 TRAZODONE 100MG TABLETS PIRAMAL**, API **41100103 TRAZODONE PIRAMAL**, Work Orders in the `WO-26-00xxx` series, batches like `26072005`).

## 2. System Overview

The system is standard **ERPNext** (Frappe framework) extended by three custom apps:

| App | What it adds |
|---|---|
| **medo_compliance** | The GMP layer: inventory-status dimension and release workflow, supplier qualification (Approved Supplier List), BOM/Work-Order workflows with e-signatures, the Dispensing Queue, label tracking, compliance reports, and the **GMP Compliance workspace**. |
| **medochemie** | The **Weighing Console** (weighing module), used at the weighing station, plus the weighing label print format. |
| **weighing_scale** | Scale hardware integration: a registry of configured balances and a small local bridge program that streams live weight from the serial scale to the browser. |

### 2.1 The GMP Compliance workspace

Your daily home base is the **GMP Compliance** workspace (Desk → GMP Compliance, shield icon). It shows:

![The GMP Compliance workspace](images/01-gmp-workspace.png)
*The GMP Compliance workspace — KPI cards, quick access shortcuts and link sections.*

**Four KPI cards**

| Card | Meaning |
|---|---|
| **Open Work Orders** (blue) | Submitted WOs currently Released or In Process. |
| **Suppliers Pending Approval** (orange) | Supplier Status records still Open/Pending. |
| **Draft Status Changes** (yellow) | Inventory Status Change documents not yet submitted — the QC/QP release backlog. |
| **E-Signatures Captured** (green) | Total Signature Log entries. |

**Quick access shortcuts**: Dispensing Queue · Inventory Status Balance report · Batch list · Signature Log.

**Link sections**: Production (Work Order, Job Card, Stock Entry) · Dispensing & Weighing (Dispensing Queue, Work Order Stock Demand) · Batch & Release (Batch, Inventory Status Change, Quality Status) · Inventory Status (reports + Transition Rules) · Supplier Qualification (Supplier Status, Manufacturer, Manufacturer Chain, Certification Type) · Specifications & Testing (Pharmacopoeia Specification, Reduced Testing report, Storage Conditions/Locations) · Labels & Audit (Label Print Ledger, Label Type, Signature Log) · Configuration (Medo Settings, Narcotic Approver List, Block Reason).

### 2.2 Companies on the site

Two companies exist: **MEDOCHEMIE** (abbr `M`) and **FAL Duiven** (abbr `FAL`). Purchasing defaults to FAL Duiven; the demo/production warehouse routing examples in this manual use the `- M` warehouses (see chapter 8).

## 3. The Production Flow at a Glance

```
 SUPPLIER QUALIFICATION            PURCHASING                    RECEIVING
┌─────────────────────┐    ┌───────────────────────┐    ┌───────────────────────────┐
│ Manufacturer /       │    │ Purchase Order         │    │ Purchase Receipt           │
│ Manufacturer Chain   │───▶│ · GMP items need an    │───▶│ · container details        │
│ Supplier Status (SSL)│    │   Approved SSL         │    │ · batch auto-created       │
│ Open→Pending→Approved│    │ · department approval  │    │ · stock enters QUARANTINE  │
└─────────────────────┘    │   workflow             │    │ · Receipt Crate labels     │
                           └───────────────────────┘    └────────────┬──────────────┘
                                                                      │
                            QC / QP RELEASE                           ▼
                           ┌──────────────────────────────────────────────────────┐
                           │ Inventory Status Change (ISC)                         │
                           │ Quarantine → Released (e-signed, rule-checked)        │
                           │ prints per-container "Batch Release" status labels    │
                           └────────────┬─────────────────────────────────────────┘
                                        │ Released stock
 MANUFACTURING                          ▼
┌──────────────┐   ┌──────────────┐   ┌─────────────────────────────────────────────┐
│ BOM           │   │ Work Order    │   │ DISPENSING (4-warehouse route)              │
│ Draft→RA→QP→  │──▶│ Draft→Firmed→ │──▶│ ① Pick List: Stores → Weighing Staging      │
│ RELEASED      │   │ RELEASED      │   │ ② Move to Weighing Room (scan container)    │
│ (e-signed)    │   │ (FG batch     │   │ ③ Weigh each material → WIP (tolerance,     │
└──────────────┘   │  auto-created)│   │    scale, narcotic double-sign, 3 labels)   │
                   └──────────────┘   │ ④ Return leftovers → Staging                │
                                       └────────────┬────────────────────────────────┘
                                                    ▼
                           ┌──────────────────────────────────────────────────────┐
                           │ FINISH: "Declare Produced Qty" → Manufacture entry    │
                           │ · consumes all dispensed material                     │
                           │ · shortfall = process loss · WO → Completed           │
                           │ · FG batch → QC/QP release via ISC again              │
                           └──────────────────────────────────────────────────────┘
```

Key principles baked into the system:

- **Nothing GMP moves without a status.** Every stock ledger entry of a GMP item carries an *Inventory Status* (Quarantine, Released, …). Production can only consume **Released** or **Conditional Released** stock.
- **Only Released BOMs can be produced**, and only Approved suppliers can be bought from.
- **Every regulated decision is e-signed** with your login password and recorded in the Signature Log.
- **Every label is tracked.** Labels are printed through a ledger; reprints need a reason and old labels are refused when scanned.

## 4. Roles & Responsibilities

| Role | Typical user | What they do in the system |
|---|---|---|
| **Purchase User** | Buyer | Creates Purchase Orders, submits for approval. |
| **Department Purchase Approver** | Department head | First PO approval step for their department. |
| **Logistics** | Supply-chain planner | Approves raw-material POs; plans Work Orders (Draft → Firmed); deactivates BOMs; receives minimum-stock alerts. |
| **Purchasing Manager / Purchase Manager** | Procurement management | Value-based PO approvals (> 500 / > 3000). |
| **Stock User / Stock Manager** | Warehouse | Purchase Receipts, container labels, pick lists, stock entries, item renames (Stock Manager). |
| **QA / QA Admin group** | Quality Assurance | BOM initiation (QA); Supplier Status approval workflow (QA Admin group). |
| **RA** | Regulatory Affairs | Reviews BOMs (first approval). |
| **QC** | Quality Control | Releases/quarantines raw-material batches via Inventory Status Change. |
| **QP** | Qualified Person | Final BOM approval; releases all batch types including semi-finished/finished goods. |
| **Quality Manager** | Quality management | Maintains the Inventory Status Transition Rule matrix. |
| **Production Manager** | Production management | Releases Work Orders (Firmed → Released). |
| **Manufacturing User / Manufacturing Manager** | Dispensing & weighing operators, production supervisors | Work the Dispensing Queue, weigh materials, print production labels, declare produced quantities. |
| **Narcotic Approver** | Authorised second operator | Provides the second e-signature when a narcotic item is weighed. |
| **System Manager** | IT/admin | Configuration (Medo Settings), master data, everything above. |

A more granular action-by-action matrix is in [Appendix A](#appendix-a-role-matrix).

---

# Part II — Master Data

## 5. Item Groups

Item Groups do more than categorise — they *configure* items. Custom fields on **Item Group**:

| Field | Effect |
|---|---|
| **Numbering Prefix** (`custom__numbering_prefix`) | Items in this group are auto-numbered `<prefix>#####`. This is why APIs are `411…`, excipients `412…`, semi-finished products `21…`, R&D items `88…`. |
| **Batch Numbering Series** (`custom_batch_numbering_series`) | If set, every item of this group is automatically batch-managed: *Has Batch No* and *Create New Batch* are forced on and the batch series is taken from here. Users cannot change batch settings per item. |
| **Batch Size Type** (Fixed / Range) | Governs Work Order quantities for produced items of this group (see 19.2). |
| **Entry status** (`custom_entry_status`) | The Inventory Status that fresh receipts of this group default to. Falls back to **Quarantine** when empty. |
| **Is GMP** (`custom_is_gmp`) | Read-only; maintained automatically from Medo Settings → GMP Item Groups (including all child groups). |

![Item Group form](images/02-item-group.png)
*The API Item Group — numbering prefix, batch numbering series and GMP configuration live here.*

Live groups include: **API** (31 items), **Excipient** (31), **Raw Material** (43), **Products** (46), **Finished Product**, **Semi Finished** (plus batch-size-typed variants "Fixed BS" / "Blend Fixed BS" / "Range BS"), **Auxiliaries**, **Packaging Materials**, **Non-BOM Materials**, and R&D groups.

> ⚠️ The GMP item-group list in **Medo Settings** is the single switch that decides which items get status tracking, supplier-approval gating and mandatory status fields. Keep it accurate.

## 6. Items

### 6.1 Creating an item

1. Open **Item → New**.
2. Choose the **Item Group** first — it determines the item code (numbering prefix) and batch behaviour.
3. Fill **Item Name [Pharmacopeia]** — the pharmacopoeial name (e.g. `TRAZODONE PIRAMAL`, `LACTOSE DCL15`).
4. Fill the custom compliance fields (below) and save.

The item code is generated automatically (e.g. `41100103`). The classic *Item Code* field is hidden.

![Item master](images/03-item.png)
*Item 41100103 TRAZODONE PIRAMAL — the API item master with the compliance fields described below.*

### 6.2 Custom fields you must maintain

| Section | Field | Purpose |
|---|---|---|
| Classification | **Category** (Commercial / R&D / IMP) | R&D items behave differently (see 6.4). |
| | **Specification** | Link to a Pharmacopoeia Specification (European, British, Japanese Pharmacopoeia, USP/NF, In-house). |
| Storage | **Storage Facilities** (Storage Locations: Main Warehouse, Vault, PGS, Flammable, Narcotic, Cold Store, Reject) | Printed on receiving/container labels; shown at weighing. |
| | **Storage Conditions** (e.g. "15 – 25 °C", "−20 °C") | Printed on labels. |
| Supplier | **Supplier**, **Manufacturer** | Defaults used for non-GMP purchasing. |
| Identity | **Previous Internal Article Number** | The old (Priority) article number; printed on labels as the "old part number". |
| Life | **Shelf Life (days)**, **Re-testing Period in Days** | Drive automatic expiry/retest dates on receipt and on finished batches. |
| | **Holding time after dispensing (days)** | Drives the **Processing Deadline** printed on weighing labels. |
| Planning | **Min WO Qty / Max WO Qty** | Work Order quantity limits and the minimum-stock alert threshold. |
| Sampling | Identification / External / Pooled sampling qty, Reference sample 1/2 qty | QC sampling quantities. |
| Production | **Is Manufactured / Produced** | Auto-set from Medo Settings → Produced Item Groups. |
| | **No. of tablets per bucket / Qty in kg per bucket** | Default quantity-per-container on Work Order output labels. |
| Compliance flags | **Is GMP Item** (read-only) | Auto-derived from the item group. |
| | **Allow Quarantine for Production** | Per-item exception: lets production consume Quarantine stock (e.g. Paroxetine). Use only with QA approval. |
| | **Narcotic** (`custom_narcotic`) | Forces a second-operator e-signature at every weighing of this item. |
| Hazard | **CAS No / Hazard Risk**, tablet strength, packaging | Technical data. |

### 6.3 Batch numbering

You do **not** configure batch series on the item — the Item Group's *Batch Numbering Series* is applied automatically on every save. Batch numbers follow the FAL convention **`YYMM x NNN`** (year, month, one *type digit*, sequence) agreed in the Inventory workshop (23.09.2024):

| Type digit (x) | Item family |
|---|---|
| 1 | Finished |
| 2 | Semi-finished |
| 3 | Packing |
| 4 | Raw Material |
| 5 | Consumables |
| 6 | Spare Parts |
| 7 | Non-BOM |
| 8 | R&D |

Live examples: `26072008` (26 = 2026, 07 = July, **2** = semi-finished, 008) and `26074003` (**4** = raw material).

### 6.4 R&D → Commercial conversion

R&D items (Category = R&D) cannot simply be renamed. On the Item form use the button **Change R&D to Commercial**:

1. The system blocks the change if open Work Orders reference the item (cancel/close them first).
2. Active BOMs of the item are deactivated (R&D BOMs are also auto-deactivated hourly).
3. All existing stock is moved to the **R&D Warehouse** configured in Medo Settings.
4. A new item is created under the Commercial numbering prefix (initially disabled) and the old item is disabled.

A companion button **Create Supplier Status** helps you create the ASL record for the new commercial item.

> **R&D stock cannot be shipped to customers.** Sales Orders, Delivery Notes and Sales Invoices refuse any line whose item is R&D (category, flag or R&D item group) or whose warehouse is the R&D warehouse — this hard block is always on, regardless of the inventory-status enforcement mode.

> ⚠️ Prerequisite: *Medo Settings → R&D Warehouse* must be set, otherwise you get *"Please Select R&D Warehouse using Medo Settings before R&D Stock Transfer"*.

### 6.5 Changing an item's group

Changing the Item Group of a saved item triggers a controlled **rename** into the new group's numbering series (requires **Stock Manager** or **System Manager**).

### 6.6 Minimum-stock alerts

A daily job projects each item's free stock two months ahead (on-hand minus production reservations minus open Work Order demand). If the projection falls to or below **Min WO Qty**, users with the **Logistics** role receive a *"Projected Minimum Stock Alert"* notification.

## 7. Supporting Masters

All are simple, centrally-maintained lists (System Manager unless noted):

| Master | Content (live values) | Used on |
|---|---|---|
| **Item Category** | Commercial, R&D, IMP, Kantoorbenodigdheden | Item.Category, BOM Category |
| **Item Family** | Active Pharmaceutical Ingredients, Excipients, Raw Materials, Semi-finished, Finished Products, Bulk Product, Packing Materials, Consumables, Spare Parts, Auxiliary materials, Critical / Non-Critical Non-BOM | Item classification |
| **Pharmacopoeia Specification** | European, British, Japanese Pharmacopoeia, USP/NF, In-house | Item.Specification |
| **Storage Conditions** | "15 – 25 deg C", "Below 50", "−20 °C", PGS 15–25° | Item, labels |
| **Storage Locations** | Main Warehouse, Vault, PGS, Flammable, Narcotic, Cold Store, Reject | Item.Storage Facilities, labels, weighing screen |
| **Quality Status** | Provisional, Conditional Approved, Approved, Pending Approval, Blocked, Inactive | Manufacturer / Manufacturer Chain qualification state |
| **Block Reason** | Expiration, Quality issues, Repeated non-conforming deliveries, Failed Audit, Rejected request for change from supplier, Service failure | Supplier Status blocking |
| **Certification Type** | (e.g. GMP certificate, CEP…) | Supplier Status → Manufacturer Certification Type |
| **Inventory Status** | Quarantine, Released, Conditional Released, Blocked, Rejected | The GMP status dimension (Part V) |
| **Production Stage** | Tableting, Packing, Mixing (maintained in Medo Settings) | Intermediate labels |
| **Narcotic Approver List** | Approver names + approve/reject | Narcotics governance |

## 8. Warehouses & the Dispensing Route

### 8.1 Warehouse structure

**MEDOCHEMIE (`- M`)** — functional warehouses under *All Warehouses - M*: `Stores - M`, `Work In Progress - M`, `Finished Goods - M`, `Goods In Transit - M`, `Rejected Goods - M`, `Retain Samples - M`, `Semi-finished - M`, `R&D - M`, plus the dispensing-area warehouses `Weighing Staging - M`, `Weighing Room - M`, `Receiving Zone`, `Production Out - M`, `Rejected Zone`, and a `Narcotic Zone` group.

**FAL Duiven (`- FAL`)** — Dutch-named areas: `FAL Magazijn 1/2`, `FAL Opiaten kluis magazijn/productie` (opiate vaults), `FAL Quarantaine magazijn`, `FAL Reject Area magazijn`, `FAL Productie Tijdelijke Opslag`, `Magazijn grondstoffen`, plus bin-level racks A–V (≈3,300 bins).

![Warehouse tree](images/04-warehouse-tree.png)
*The warehouse tree — functional warehouses per company, with the dispensing-area warehouses under MEDOCHEMIE.*

### 8.2 The dispensing route (configured, not hardcoded)

Material flows to production through an ordered chain of stages configured in **Medo Settings → Dispensing Route**:

| Step | Stage label | Warehouse | Flags |
|---|---|---|---|
| 10 | Materials Airlock | `Stores - M` | — |
| 20 | Weighing Staging | `Weighing Staging - M` | *Remainder target* — leftovers return here |
| 30 | Weighing Room | `Weighing Room - M` | *Weighing step* |
| 40 | Production Floor | `Production Out - M` | *Use WO WIP warehouse* — the actual target is each Work Order's WIP warehouse |

Adding a stage is a configuration change (add a row), not a code change.

### 8.3 Pick List exclusions

**Medo Settings → Pick List Excluded Warehouses** lists warehouses that Pick Lists must never propose stock from — the staging, weighing and WIP warehouses. This prevents the picker from "finding" material that is already inside the dispensing pipeline.

---

# Part III — Supplier & Manufacturer Qualification

## 9. Manufacturers & Manufacturer Chains

### 9.1 Manufacturer

Suppliers themselves are auto-numbered **`S#####`** (e.g. `S00027`) and carry attachable qualification documents; GMP-relevance is decided per item through the Supplier Status records below, not on the Supplier itself.

**Manufacturer** (auto-numbered `M#####`) is the qualified manufacturing site. Maintain:

- **Full Name, Country, Website, Current CEP/DMF**
- **Quality Status** (Provisional / Pending Approval / Approved / Conditional Approved / Blocked / Inactive)
- Qualification dates — each "next" date auto-fills as source date + *Manufacturer Validity (Years)* from Medo Settings (default **3 years**):
  - **Last Audit Date → Next Audit Date**
  - **Start / Expiry Date of Technical Agreement**
  - **Manufacturer Approval Date → Next Approval Date**
- **Reduced Testing Applied** + evaluation dates
- **Attach Document** table — each document with mandatory **Valid From / Valid To**

![Manufacturer form](images/05-manufacturer.png)
*A qualified Manufacturer — quality status, audit dates and technical-agreement validity.*

Automation to be aware of:

- Saving a Manufacturer **pushes its data onto every linked Supplier Status** (name, quality status, audit and agreement dates, reduced-testing fields) and onto Manufacturer Chain rows. You maintain the manufacturer once; the ASL follows.
- Daily reminders: attached documents expiring in **180 days**, reduced-testing evaluations due in **60 days**.

### 9.2 Manufacturer Chain

When a material passes through several sites (manufacture → intermediate manufacture → QC testing), model the chain as a **Manufacturer Chain** (`MC#####`): a header Quality Status plus one row per site with checkboxes **Manufacturing**, **Intermediate Manufacturing**, **QC Testing** and the material name. Site data (name, country, last audit, quality status) is fetched read-only from the Manufacturer master.

![Manufacturer Chain](images/06-manufacturer-chain.png)
*A Manufacturer Chain — one row per site with its activities in the chain.*

A Supplier Status must reference **either** a Manufacturer **or** a Manufacturer Chain — never both, never neither (*"Please select Manufacturer or Manufacturer Chain"*).

## 10. Supplier Status (Approved Supplier List)

The **Supplier Status** doctype (numbered `SSL######`) is the Approved Supplier List: one record per **(Supplier, Item, Manufacturer-or-Chain)** combination. Duplicates are blocked.

![Supplier Status](images/07-supplier-status.png)
*An Approved Supplier Status (SSL) — the qualified supplier-item-manufacturer combination.*

### 10.1 Key fields

| Field | Notes |
|---|---|
| **Supplier**, **Item** | The qualified combination. Item picker is limited to *Medo Settings → Supplier Status Item Groups*. |
| **Status** | Open / Pending / **Approved** / Blocked / Expired / Pending Update — driven by the workflow, not typed manually. |
| **Default for Purchase** | Only editable when Approved; the SSL that auto-fills Purchase Order lines. |
| **Supplier Article Number / Name, Vendor UoM** | The supplier's identifiers, copied onto PO/PR rows. |
| **Container Size** (e.g. "25 KG") | The standard drum/bag size. Used to compute **label counts** — how many container labels a released batch needs. Keep it numeric-parseable. |
| **Manufacturer** or **Manufacturer Chain** | Exactly one, see 9.2. Qualification dates sync from the Manufacturer master. |
| **Manufacturer Certification Type** + Valid to date | Certificates (multiselect: GMP, ISO, HACCP, Manufacturing License, Statement). |
| **Valid To Date of Written Confirmation** | API items only — drives the 60-day expiry notification to QA. |
| **Manufacturer Score / RAS Excipient Manufacturer Score** | Numeric qualification scores. |
| **Valid From / Valid To** | Valid To auto-fills as Valid From + *Supplier Status Validity (Years)* (default 3). |
| **Batch Counter** | Counts received batches for the reduced-testing regime (see 12.5). |
| **Reduced Testing Applied** + evaluation date | Reduced-testing status for this supplier-item. |
| **Blocking Reason** | Mandatory context when blocked (Block Reason master). |
| **Documents** table | Technical agreements etc., each with Valid From/To. |

Once the status is Approved, Blocked or Expired most fields become read-only — request an update through the workflow to change them.

### 10.2 Approval workflow

All transitions are performed by the **QA Admin group** role:

```
Open ──Submit──▶ Pending ──Approve──▶ APPROVED ──Block──▶ Blocked
                    │                     │                   │
                    └─Block──▶ Blocked    └─Request Update─┐  └─Request Update─┐
                                                           ▼                   ▼
                                                     Pending Update ──Approve──▶ Approved
                                                           └────────Block─────▶ Blocked
```

- Only **Approved** records are *enabled*; every other state is disabled and will not satisfy purchasing checks.
- **Expired** is set automatically by a daily job once *Valid To* passes: the record is cancelled, disabled, and its Blocking Reason set to "Expiration".
- Notifications: SSL expiry alert 90 days before Valid To; API *Written Confirmation* expiry 60 days (role QA); certification expiry 60 days (QA).

### 10.3 What approval unlocks

An **Approved, enabled** Supplier Status is the precondition for:

- selecting the GMP item on a Purchase Order for that supplier (item picker filter),
- submitting the PO at all (hard validation, see 11.2),
- receiving stock that is *not* forced to Blocked status (see 12.4),
- computing container-label counts at batch release (Container Size).

---

# Part IV — Purchasing & Receiving

## 11. Purchase Orders

### 11.1 Creating a PO

1. **Buying → Purchase Order → New**. Company defaults to **FAL Duiven**.
2. **Department** is mandatory and auto-fills from your Employee record — it routes the approval.
3. Add items. For **GMP items** the picker only offers items that have an **Approved Supplier Status** for the chosen supplier; non-GMP items must list the supplier on the Item master.
4. Selecting an item auto-fills the row from the *Default for Purchase* Approved SSL: Supplier Status link, Manufacturer Name, Supplier Article Number/Name, Vendor UoM. Manufacturer fields become read-only once an SSL is attached.
5. Save, then use the workflow action **Submit for Approval**.

![Purchase Order](images/08-purchase-order.png)
*An Approved Purchase Order — department, SSL-driven row data and the approval workflow state.*

### 11.2 The supplier-approval gate

On every save/submit the system re-checks each GMP line:

> ⚠️ *"{item}: no Approved Supplier Status exists for supplier {supplier}."* / *"Please create an Approved Supplier Status for GMP item '{item}' and supplier {supplier}."*

There is no override — qualify the supplier first (chapter 10).

### 11.3 Approval workflow

| From | Condition | Next state | Approver role |
|---|---|---|---|
| Draft | Department filled | Pending Department Approval | Purchase User submits |
| Pending Department Approval | all items are raw materials (GMP groups) | Pending Logistics Approval | Department Purchase Approver |
| | value > 500 | Pending Purchasing Manager Approval | Department Purchase Approver |
| | value ≤ 500 | **Approved** | Department Purchase Approver |
| Pending Logistics Approval | value ≤ 3000 | **Approved** | Logistics |
| | value > 3000 | Pending Final Approval | Logistics |
| Pending Purchasing Manager Approval | — | Approved / Rejected | Purchasing Manager |
| Pending Final Approval | — | Approved / Rejected | Purchase Manager |
| Rejected | — | Re-Open → Draft | — |

Department approvers are configured per **Department** (custom *Purchase Approvers* table). Approvers get email alerts.

## 12. Goods Receipt (Purchase Receipt)

### 12.1 Entering the receipt

1. **Buying → Purchase Receipt** (usually *Create > Purchase Receipt* from the PO).
2. Per item row fill:
   - **Vendor Lot No** — the supplier's lot number (traceability; printed on labels).
   - **Manufacturing Date** — **Expiry Date** and **Retesting Date** compute automatically from the item's Shelf Life / Re-testing Period.
   - **Assay Percent** — shown for API items; copied to the batch and used later for factorized Work Orders.
   - **No of Containers** and **No of Dataloggers Received per Lot**.
   - A new **batch number** is created automatically in the item group's series; the batch inherits vendor lot, dates and assay.
3. Header: **No of Dataloggers Received** and the **Received Containers per Lot** table (see 12.2).
4. Submit.

![Purchase Receipt](images/09-purchase-receipt.png)
*A submitted Purchase Receipt — vendor lot, dates and inventory status per line.*

### 12.2 Container details

The **Received Containers per Lot** table records the physical containers per batch: Batch No, **Number of Containers**, **Container Quantity** (qty per drum), with running totals. If you leave it empty, one row per batched item is auto-added at submit. This table drives the **container labels** and serves as fallback for container-size math at batch release.

![Received containers table](images/09b-purchase-receipt-containers.png)
*The Received Containers per Lot table — one row per batch with container count and quantity per drum.*

### 12.3 Dataloggers

If the Supplier master defines datalogger requirements ("N per Receiving" / "N per Lot"), a mismatch produces a warning: *"Number of Dataloggers received (x) does not match the number in Supplier Master record. Expected: y."* It does not block the receipt — investigate and annotate.

### 12.4 Inventory status at receipt

- Every GMP line's **Inventory Status** defaults to the item group's *entry status* — normally **Quarantine**. This is the status the stock ledger records the receipt under.
- **Supplier not Approved?** The receipt is allowed, but the line is forced to **Blocked**: *"Supplier Status for {item} is not Approved… Batch has been set to Blocked."*
- **No Supplier Status at all?** Hard stop: *"Please create a Supplier Status for this '{item}' item."*

### 12.5 Batch counter & reduced testing

Each received batch of a GMP item increments the Approved SSL's **Batch Counter**. Every 10th batch raises a *"Batch Threshold Reached"* notification — the trigger for a **full testing** cycle under the reduced-testing regime. Counters reset automatically (Yearly or Semi-Annual, per Medo Settings). The **Reduced Testing report** (chapter 25) shows the counters per received lot.

### 12.6 Container labels

On the submitted receipt press **Print Container Labels** (roles: Stock User/Stock Manager). One **Receipt Crate** label prints per container per lot through the audited Label Print Ledger (chapter 23), showing: FAL lot number (large QR), label id (small QR), vendor lot, manufacturer, MNF/EXP dates, storage facility/conditions and the old article number.

- Printing the same lot again requires a **reprint reason** and supersedes the old labels.
- Cancelling the Purchase Receipt cancels its labels — a cancelled label will be refused at every later scan.

### 12.7 Incoming inspection

Print formats **FAL Incoming Inspection Form** (Quality Inspection) and **FAL Incoming Inspection Form (PR)** (Purchase Receipt) support the paper inspection flow; Quality Inspection carries a **SCHOUWEN Remarks** field. The actual QC disposition is made in the **Inventory Status Change** document (Part V), not in Quality Inspection.

---

# Part V — Inventory Status & Batch Release (GMP)

## 13. The Inventory Status System

### 13.1 Concept

Batch status is not a field on the Batch — it is a **dimension of the stock ledger** ("Inventory Status"). Every stock movement of a GMP item carries a status, so:

- one batch can hold quantity in **several statuses at once** (e.g. 40 kg Released + 10 kg Quarantine QC sample),
- transfers, consumption and cancellations carry/reverse the status automatically,
- you can never move more of a status than actually exists in that warehouse (negative-stock protection per status bucket).

The five statuses:

| Status | Meaning | Colour |
|---|---|---|
| **Quarantine** | Awaiting QC disposition. Default entry status for receipts. | orange |
| **Released** | Free for production and dispatch. | green |
| **Conditional Released** | Released with conditions (e.g. Q-shipment). Usable in production. | blue |
| **Blocked** | Held — not usable. Requires remarks. | red |
| **Rejected** | Failed / expired. Not usable; a fully-rejected batch is disabled. | red |

Stock recorded before the dimension existed shows as **Unclassified** (blank) — classify it via an Inventory Status Change with a blank source (no rule check applies to first-time classification).

> **Note** — there is no "Expired" status. Expiry is handled as **Rejected** with the remark "Expired" (decision FAL workshop 02.10.2024).

### 13.2 What applies to whom

Status handling applies to **GMP items only** — items whose group (or any parent group) is listed in *Medo Settings → GMP Item Groups*. The read-only **Is GMP Item** flag on the Item shows the result. R&D and office supplies stay out of the regime.

### 13.3 Where you see statuses

- **Batch form** — an *Inventory Status Balances* dashboard section lists live warehouse × status × qty with colour pills.
- **Inventory Status Balance report** — filterable balances for all items/batches/warehouses (chapter 25).
- Stock documents — each row shows its *Inventory Status* (and *To/From Inventory Status* on transfers).

![Batch form](images/10-batch.png)
*A Batch record — manufacturer details, life dates and the live Inventory Status Balances dashboard.*

## 14. Releasing a Batch: Inventory Status Change

The **Inventory Status Change** (ISC, numbered `ISC{YY}{#####}`) is the QC/QP disposition document — the only user-facing way to move stock between statuses.

### 14.1 Procedure

1. Open **Inventory Status Change → New** (GMP workspace → Batch & Release).
2. Select the **Batch**. The header fetches item, vendor lot, dates and quantities (Order / Produced-Received / QC Samples / Actual qty).
3. The status grid loads one row per **warehouse × current status** with the live quantity.
4. In each row, type the quantity to move into the target-status columns — **Quarantine / Released / Conditional Released / Blocked / Rejected**. You may split (e.g. 45 kg → Released, 5 kg → Rejected).
5. **Remarks are mandatory** when anything moves to **Rejected, Blocked or Conditional Released**.
5. Tick **"Full Testing?"** when this batch underwent a full testing cycle under the reduced-testing regime — the flag feeds the **Reduced Testing report** (chapter 25).
6. Optionally correct the **Manufacturing / Expiry / Retesting dates** — edited values are written back to the Batch on submit.
7. **Submit**. You are prompted for your **password** (e-signature). The signature (name, job title, timestamp) is stamped into the document's *Electronic Signature* tab and recorded in the Signature Log.

![Inventory Status Change](images/11-isc.png)
*A submitted Inventory Status Change — the batch disposition document.*

![ISC status grid](images/11b-isc-grid.png)
*The status grid: one row per warehouse × current status; type quantities into the target-status columns.*

### 14.2 What the system checks at submit

| Check | Failure message |
|---|---|
| Live-ledger re-validation (stock may have moved since you opened the form) | *"Inventory has changed since this form was opened… Please reopen the batch and retry."* |
| Transition allowed for the item group (chapter 15) | *"…status change from X to Y is not permitted for item group G."* |
| You hold a permitted role | *"…This transition requires one of these roles: …"* |
| No negatives / no over-moves | *"…total quantity to move (x) is higher than the available…"* |
| Remarks where required | *"Remarks are mandatory when changing status to {status}"* |

### 14.3 What happens on submit

1. The status change is realised in the ledger as **reclassification Stock Entries** (same-warehouse material transfers carrying from-status → to-status), so the audit trail lives in the stock ledger itself.
2. **Batch Release labels** print automatically — one per container. The container count = quantity ÷ the ASL **Container Size** (fallback: the receipt's container quantity). Each label stores the **new status of that container** and its QR becomes the drum's scannable status token at dispensing.
3. Edited batch dates are saved to the Batch.

Cancelling an ISC reverses the reclassification entry and **cancels its labels** — superseded status labels will be refused at the weighing scan.

## 15. Transition Rules

Which from→to moves are possible, for which item groups, by which roles, is data — the **Inventory Status Transition Rule** (ISTR) list, maintained by **Quality Manager** / System Manager.

Current active matrix (39 rules):

| From → To | Item groups | Allowed roles |
|---|---|---|
| Quarantine → Released | API, Excipient, Auxiliaries, Packaging Materials, Non-BOM Materials | QC, QP |
| Quarantine → Released | Semi Finished, Finished | **QP only** |
| Quarantine → Blocked | same split as above | QC+QP / QP |
| Released → Quarantine | same split as above | QC+QP / QP |
| Released → Blocked | API | QC, QP |

Rules match the item group **or any of its parent groups**, so a rule on "Products" covers its subgroups.

![Transition rules](images/12-istr-list.png)
*The Inventory Status Transition Rule list — the data-driven from→to matrix per item group and role.*

> ⚠️ There are currently **no rules out of Blocked or Rejected**, and none *into* Rejected or Conditional Released. Those moves will be refused with *"Transition Not Allowed"* until a Quality Manager adds a rule. (Expiry-driven moves to Rejected are performed by the system scheduler, which bypasses the matrix — see 16.)

To add a rule: **Inventory Status Transition Rule → New** — From Status, To Status, Role, Item Group, Active. Duplicates and from=to are blocked.

## 16. Automatic Batch Lifecycle

A daily background job keeps batch dispositions honest:

| Trigger | Automatic action |
|---|---|
| **Expiry date passed** | All remaining stock of the batch (any status) is reclassified to **Rejected**; "Expired" is appended to the batch Remark. |
| **Retesting date passed** | All stock is reclassified back to **Quarantine** — QC must re-test and re-release. |
| **All stock Rejected** | The Batch record is disabled (re-enabled automatically if usable stock reappears). |

Advance warnings come from the notification rules **Retesting Date Expires Alert** and **Expiry Date Expires Alert** (days-before configurable per notification).

> **Disposing of Rejected stock** — per the Release-of-batches workshop decision, rejected/expired inventory leaves the plant through a **disposal stock entry** (*Material Issue*) whose outgoing rows carry *From Inventory Status = Rejected*. This is consumption, not a reclassification, so no transition rule is needed; the ledger's per-status balance check ensures you can only dispose of what is actually Rejected.

## 17. Enforcement & Stock Movement Guards

Two server-side guards check every Stock Entry, Purchase Receipt and Delivery Note:

1. **Status presence** — every GMP row must carry the direction-appropriate status: outgoing rows need *From Inventory Status*, incoming rows *To Inventory Status*, receipt/delivery rows *Inventory Status*. Message: *"Row #i: GMP item X requires …"*.
2. **Production consumption** — Stock Entries of purpose *Manufacture* or *Material Transfer for Manufacture* may only draw GMP material from **Released** or **Conditional Released** (plus **Quarantine** for items flagged *Allow Quarantine for Production*): *"…cannot be used for production from status X. Only Released or Conditional Released stock may be consumed…"*.

Both guards run in the mode set by **Medo Settings → Inventory Status Enforcement**:

| Mode | Behaviour |
|---|---|
| Off | No checks. |
| **Warn** (current default) | Orange warning; the document still saves. |
| Enforce | Hard block. Switch to Enforce once all legacy stock is classified. |

Independent of the mode, the ledger itself always prevents moving more of a status than exists (per item-warehouse-status bucket), and helpful defaults are applied automatically: receipts default to the entry status, manufacture consumption defaults to the status the stock actually holds in WIP; plain transfers ask the operator.

---

# Part VI — Manufacturing

## 18. Bills of Materials (BOM)

### 18.1 How BOMs work here

BOMs are **never submitted** — they stay in draft and are governed entirely by the **BOM workflow**. Only a BOM in workflow state **Released** can be produced. Live example: `BOM-21200001-007` is the 7th version of the TRAZODONE 100MG TABLETS recipe.

### 18.2 Creating a BOM

1. **Manufacturing → BOM → New**.
2. **Product** (the `item` field is relabelled *Product*): the picker is limited to the product item groups configured in Medo Settings; raw-material rows are limited to the configured raw-material groups. A *Commercial* BOM cannot include R&D items.
3. Fill the custom header fields: **Category** (Commercial / R&D), **Change Number**, **Remarks**, **No. of Containers** (drives output-label counts).
4. Per material row: quantity, plus **Sequence No**, **Dispensing Tolerance %** (the ± window the weighing station will allow — default 1 %), **Factorizing** (see 18.3), **Volume to Mass**, **Remarks**.
5. Save. Your user and timestamp are stamped as *Prepared* automatically.

![Released BOM](images/13-bom.png)
*A Released BOM (BOM-21200001-004) — edit-locked, with prepared/approved/released stamps.*

### 18.3 Factorizing (assay compensation)

For products whose API charge is corrected for assay, mark lines as **Factorizing**:

- Allowed **only on API or Excipient lines**.
- **Exactly one Excipient** line may be flagged — it absorbs the API adjustment. A second one is rejected: *"Only one Excipient line can be Factorizing — X (row n) is already checked."*
- On the Work Order the flagged API's required qty becomes `BOM qty × 100 / assay %` of the chosen batch, and the flagged Excipient's qty shrinks/grows by the same total so the batch size stays constant (see 19.3).

![BOM material rows](images/13b-bom-items.png)
*BOM material rows — sequence, quantities, and the Factorizing / Dispensing Tolerance columns.*

### 18.4 Approval workflow (all actions e-signed)

```
Draft ──Submit (QA)──▶ Pending RA Review ──Approve (RA)──▶ Pending QP Review ──Approve (QP)──▶ RELEASED
  ▲                        │ Send Back / Reject                │ Send Back / Reject                │
  └────────────────────────┴───────────────────────────────────┘                     Inactive (Logistics)
```

- **Every workflow action prompts for your password** and records a Signature Log entry naming the action.
- Approver/releaser and timestamps are stamped into *Approved User/Datetime* and *Released User/Datetime*.
- Notifications go to RA, then QP, then Logistics as the BOM advances; the owner is notified on rejection.

### 18.5 Released BOM rules

- A Released BOM is **edit-locked** (form disabled; server rejects changes): *"Use the workflow 'Inactive' action to deactivate it, then create a new BOM."* Changes require a new BOM version.
- **Uniqueness**: only one live BOM per (product, quantity, UoM) — Inactive/Rejected versions don't count.
- **Default BOM**: releasing a BOM makes it the item's default. When several Released BOMs exist (e.g. different batch sizes), use **Set as Default** on the desired BOM (password-signed; roles Manufacturing Manager / System Manager).
- **R&D auto-deactivation**: BOMs of R&D-category products are deactivated by an hourly job.

## 19. Work Orders

### 19.1 Creating a Work Order

1. **Manufacturing → Work Order → New** (or from the BOM).
2. **Production item** — limited to configured product groups. The **BOM** picker only offers **active, Released** BOMs; the default Released BOM is preselected.
3. Quantity — see batch-size rules below.
4. Save (state **Draft**).

On the live system Work Orders are numbered `WO-26-00NNN` and typically make 5–400 kg of semi-finished product (e.g. `WO-26-00380` for item `21300002`).

![Work Order](images/14-work-order.png)
*An In-Process Work Order — assigned FG batch, warehouses and auto-synced workflow state.*

### 19.2 Batch-size rules

The product's Item Group **Batch Size Type** governs quantity:

- **Fixed** — the WO quantity must equal the BOM quantity (the field is read-only; pick the BOM version with the right batch size).
- **Range** — the quantity must lie within the item's **Min WO Qty / Max WO Qty**.

### 19.3 Planning material batches on the WO

The *Required Items* table supports lot-level planning before release:

- **Planned batch** (`custom_batch`) per row — the picker offers only batches with sufficient **usable stock** (Released / Conditional Released) in the source warehouse, FEFO-ordered. Choosing a non-FEFO lot triggers an advisory nag.
- **Factorizing API rows** — picking a batch loads its **Assay %** and recalculates the required quantity (`BOM qty × 100 / assay`); the flagged Excipient row absorbs the delta. A factorized API row **must** have a batch and assay before release.
- **Multi-batch split** — when one lot can't cover a material, use the grid button **Add Batch Row** to split the line across several planned lots. The split must total the BOM quantity and every split row must name a batch — checked with a warning while drafting and **hard-blocked at release**.

![Required items with planned lots](images/14b-wo-required-items.png)
*The Required Items table — planned batches per material, with per-row transferred quantities.*

### 19.4 Work Order workflow

```
Draft ──Plan for Production (Logistics)──▶ Firmed ──Release (Production Manager / Manufacturing User)──▶ RELEASED
                                                                       │ (submits the Work Order)
                    automatic from here:  In Process ─▶ Completed  (+ Stopped / Closed)
```

- **Released** submits the document. From then on the workflow state mirrors the native status automatically: dispensing activity flips it to **In Process**; finishing to **Completed**.
- At release the system:
  - creates the **finished-goods batch** in the product's series and links it to the WO (*Assigned Batch*) — this is the batch printed on all production labels;
  - stamps the **Release Date**;
  - **skips Job Card creation** (dispensing is driven from the queue against the WO itself — Medo Settings *Weigh via Dispensing Queue*);
  - enforces the factorizing/multi-batch checks above.
- Native **Start**/**Finish** buttons are hidden; finishing is done via **Declare Produced Qty** (chapter 22).
- From Released onward you can print the **batch record** (the *Work Order Print* format), the output **labels** (chapter 22.3), and — once dispensing has happened — the per-WO **Weighing Report** (button on the WO form; also available as a filterable report, chapter 25).
- **Stop/Close/Cancel** releases all the WO's stock reservations; cancelling also **cancels all its labels**.

### 19.5 FG batch dates

The finished batch's **manufacturing date = the date of the first dispense** (first weighing transfer), expiry = manufacturing date + shelf life, retest = manufacturing date + retesting period. These correct themselves automatically as dispensing happens and are written back onto the WO.

## 20. The Dispensing Queue

**Desk → Dispensing Queue** (GMP workspace shortcut). Roles: Manufacturing User / Manufacturing Manager / System Manager. This one page runs the entire material flow from store to production floor. It refreshes every 30 s; an active weighing session survives a browser refresh (the session is kept in the URL).

![Dispensing Queue](images/15-dispensing-queue.png)
*The Dispensing Queue — status filters, WO cards with badge chips, Staging Stock and Campaign Weighing.*

### 20.1 The four moves

| Move | From → To | Done by | System effect |
|---|---|---|---|
| ① Pick / stage | `Stores - M` → `Weighing Staging - M` | Warehouse (Pick List) | Staged stock is **reserved for the WO** |
| ② Stage → weigh | Staging → `Weighing Room - M` | Dispensing operator (scan) | Reservation moves to the weighing room |
| ③ Weigh | Weighing Room → WO's WIP warehouse | Weighing operator (console) | Actual weighed qty issued to production |
| ④ Return leftover | Weighing Room → Staging | Dispensing operator | Remainder re-reserved in staging |

Live example (2026-07-16): 20 kg + 10 kg staged full containers → moved to the weighing room → 4.909 kg + 9.091 kg weighed into WIP → 5.091 kg + 10.909 kg returned to staging.

### 20.2 Move ① — Pick List to staging

From the Released WO create the **Pick List**. Our customisations make it GMP-safe:

- Auto-pick proposes only **Released / Conditional Released** lots, **planned lots first, then FEFO** (earliest expiry, non-expired). If a planned lot has no usable stock you get: *"Planned batch X … has no usable (Released) stock … picking FEFO instead."*
- The staging/weighing/WIP warehouses are **excluded** from picking.
- Completing the Pick List posts a plain **Material Transfer into Weighing Staging** (not into WIP), and the staged batches are **reserved for that Work Order** via Stock Reservation Entries. Move whole containers — remainders come back to staging later.

![Pick List](images/21-pick-list.png)
*A completed Pick List — usable lots picked FEFO, headed for the staging warehouse.*

### 20.3 Queue statuses

Each WO card shows a chip:

| Chip | Meaning | Next action |
|---|---|---|
| 🟢 **Ready to Dispense** | Everything reserved in staging | Move to weighing |
| 🔵 **In Weighing** | Everything reserved in the weighing room | Weigh |
| 🟣 **Reservable** | Free (unreserved) staging stock could cover it | Reserve it |
| 🟡 **Req. Weighing** | Partially in the weighing room | Continue moves ② |
| 🟠 **Req. Staging** | Material missing from staging | Create/complete Pick List |
| ♻ **Return Leftover** | Weighing done, leftovers still in the room | Move ④ |
| ✔ Weighed | All materials issued within tolerance | Declare produced qty |

A material counts as weighed once its transferred quantity reaches the requirement minus the dispensing tolerance.

![Dispensing Queue detail](images/16-dispensing-queue-detail.png)
*A Work Order's detail panel — the To Dispense → In Weighing → Weighed → Complete stepper, action buttons and per-material coverage.*

### 20.4 The Staging Stock panel (shared pool)

Staging stock that is not reserved to a WO is a **shared pool**. The panel shows total / reserved / free per item + batch (FEFO-ordered) and offers:

- **Reserve available stock →** — one-click FEFO reservation of free staging stock for a WO.
- **Reserve →** on a specific batch row — reserve that lot for a WO of your choice.
- **Unreserve** — release a WO's earmarked staging stock back to the pool.

### 20.5 Move ② — into the weighing room

Open the WO's detail panel → **Move to Weighing**:

1. **Scan the container label** (or pick the batch from the WO's reserved staging batches). The scan is validated: unknown codes, superseded/cancelled labels, wrong material and non-usable container statuses are all refused with a specific message.
2. The quantity snaps to the WO's staging reservation for that lot.
3. The system posts the Staging → Weighing Room transfer (status carried along) and re-reserves the moved quantity in the weighing room.

### 20.6 Campaign weighing

Select several ready WOs and press **Campaign Weighing**: the console weighs *material-major* — all WOs' quantities of material A back-to-back, then material B — saving container handling.

### 20.7 Move ④ — returning leftovers

After weighing, leftover quantities in the weighing room must go back: detail panel → **Return to Staging**. The return is re-reserved in staging (no label is printed for the return; the container keeps its existing label). A WO cannot be finished while material is still in the weighing room.

## 21. The Weighing Console

The console opens from the Dispensing Queue (a WO in 🔵 In Weighing) — it is the screen at the weighing station. Left panel: the WO's material checklist with progress. Main panel, per material:

![Weighing Console](images/17-weighing-console.png)
*The Weighing Console — items-to-weigh checklist, container scan, FEFO batch picker, scale selection, tolerance meter and live weight readout.*

### 21.1 Step-by-step

1. **Select the material** from the checklist (multi-batch split lines are shown aggregated, with the planned lots as guidance).
2. **Scan the container** — the label is checked against the Label Print Ledger: it must be the container's current (Active) label, for the right material, in a status usable for production.
3. **Batch** — if the WO holds weighing-room reservations, the dropdown offers **only that WO's reserved batches** (you can never grab another WO's drum). Expired lots never appear.
4. **Scale** — pick the balance. Scales are configured in **Weighing Scale Configuration Entry** (capacity bounds, display UoM). If the target weight is outside the scale's bounds you are told to *select a scale with a higher/lower capacity*.
5. **Live weight** streams from the scale bridge on the weighing PC (local service, e.g. balance `FAL_BLNC_0001`); the readout shows **Stable / Stabilizing**. **Tare** and **Zero** buttons drive the scale; **Reconnect** restarts the link; **Manual** entry is an explicit exception path.
6. **Pass target** — the console proposes min(remaining required, quantity available in the scanned drum). A 45 kg requirement can be weighed as 25 kg + 20 kg from two drums; each pass is booked separately.
7. **Tolerance meter** — the bar shows UNDER / IN TOLERANCE / OVER against the pass target ± the material's **Dispensing Tolerance %** (from the BOM row, default 1 %). **Accept Weight is only enabled in tolerance.** There is no override for an out-of-tolerance reading.
8. **Narcotics** — if the item is flagged Narcotic, a **second operator** with role **Narcotic Approver** must select their name and enter *their* password before Accept. The approver must be a different person than the operator; the double signature lands in the Signature Log.
9. **Accept Weight** posts the dispense immediately: a *Material Transfer for Manufacture* Stock Entry from `Weighing Room - M` to the WO's WIP warehouse, at the exact weighed quantity, with the drum's batch and inventory status. The WO's weighing-room reservation is drawn down. Over-dispensing is blocked beyond the upper tolerance bound: *"Over-dispense blocked for {item}: … would exceed the upper tolerance bound …"*.
10. **Print the weighing label** — after each pass the console offers a label (default **3 identical copies** per container). The label snapshot includes: material, batch, weighed qty, operator and time, the **Processing Deadline** (weigh date + the item's holding time), the FG product and FG batch, old article numbers and the vendor lot.
11. **Skip Item** lets you move on and come back; **Complete** finishes the session once **every material is issued within its lower tolerance bound** — otherwise: *"Under-dispensed below tolerance — not yet issued to production: {items}"*.

> **Note** — each accepted pass is already a posted stock movement. There is no "save at the end"; a crash or logout loses nothing.

## 22. Finishing a Batch (Declared Yield)

Production is finished **without a Job Card** by declaring the actual yield:

### 22.1 Pre-conditions

- Every material dispensed within tolerance (console shows ✔).
- **No leftover material in the weighing room** — return it to staging first: *"Material of {WO} is still in the weighing room…"*.

### 22.2 Procedure

1. On the Dispensing Queue (or the WO form) press **Declare Produced Qty (Finish)**.
2. Enter the actual produced quantity (default: the full remaining WO quantity). It cannot exceed the remaining quantity — yield above plan is not supported.
3. The system creates a **draft Manufacture Stock Entry**:
   - **all dispensed raw material is consumed in full** (backflush by actual transferred quantities — consumption never scales down with the yield);
   - the finished-goods row carries the declared quantity, into the FG batch created at release;
   - the shortfall (`remaining − produced`) is recorded as **Process Loss**.
4. **Review the draft entry and submit it.** On submit the Work Order's produced qty/process loss update, the WO flips to **Completed** (workflow follows), and any remaining reservations are released.

The new FG batch starts life in **Quarantine** (per the semi-finished/finished entry status) — QP releases it through an Inventory Status Change (chapter 14), which also prints the batch-release labels.

### 22.3 Output labels

On the Work Order form the toolbar shows a **Print Labels** dropdown with three entries — **Intermediate Labels**, **Shipping Labels**, **Sample Labels**. The dropdown appears **only when all of these hold**:

- the WO is **submitted**, and
- its workflow state is **Released, In Process or Completed** (nothing shows on Draft/Firmed — the batch doesn't exist yet — nor on Stopped/Closed), and
- the finished-goods batch (*Assigned Batch*) is set.

> **Note** — on narrow screens Frappe collapses custom button groups into the **⋯ menu** at the top right of the form; look there if you don't see "Print Labels" in the toolbar. Printing itself requires the Manufacturing User / Manufacturing Manager role; a WO without a batch answers *"Work Order … has no batch yet — release it for production first."*

The three types printed through the label ledger:

| Label type | Content / rules |
|---|---|
| **Intermediate** | Per container of intermediate product; you pick the **Production Stage** (controlled list: Tableting, Packing, Mixing…, e.g. "MENGSEL VOOR TABLETTEREN", "KERNEN"); QR = batch. |
| **Shipping** | Shipping labels; QR = batch. |
| **Sample** | QC sample labels (default 8); no rest container. |

Counts default from the BOM's *No. of Containers*; quantity per container from the item's per-bucket fields; the last label is the **rest container** (quantity left blank, filled by hand). Reprints require a reason and supersede the previous set.

> **Note** — some fields on the FAL intermediate-label artwork are hand-completed by design (workshop decision 16.09.2024): *Datum gereed* (date the stage finished) and *Standtijd tot* (holding time) are written on the label by production; the printed *(+ N maanden)* holding period comes from the item master.

---

# Part VII — Labels

## 23. The Label System

### 23.1 Concept

Every physical label in the plant is printed through one audited gateway and recorded as an immutable row in the **Label Print Ledger** (`LBL-#####`). A label is never just paper: its ledger record knows what it identifies, who printed it and whether it is still valid.

### 23.2 Label types and where they print

| Label Type | Printed from | When | QR content |
|---|---|---|---|
| **Receipt Crate** | Purchase Receipt → *Print Container Labels* | After goods receipt, one per container per lot | FAL lot (large) + label id (small) |
| **Batch Release** | Inventory Status Change (automatic on submit) | QC/QP disposition — one per container, carrying that container's new status | Label id |
| **Weighing** | Weighing console (after each accepted pass) | 3 identical copies per weighed container | Label id |
| **Intermediate** | Work Order → Print Labels | Production output per stage (with Production Stage) | Batch |
| **Shipping** | Work Order → Print Labels | Dispatch containers | Batch |
| **Sample** | Work Order → Print Labels | QC samples (default 8, no rest container) | Batch |
| **Chest** | Type defined (AS-IS PI-CHEST stainless drum) but **no print path is wired to it yet** — open workshop decision; never printed on the live site. | | |

Each Label Type can carry its own Print Format (FAL 15×10 cm artwork: "Container Label (Ledger)", "Intermediate Label (FAL)", "Weighing/Shipping/Sample Label (FAL)").

![Label Print Ledger](images/18-label-ledger-list.png)
*The Label Print Ledger — every printed label as an immutable, statused record.*

### 23.3 Ledger record contents

Each label stores: type, **status (Active / Superseded / Cancelled)**, source document, Work Order, batch, item, **sequence x of y**, rest-container flag, qty per container, production stage, printed by/on, the **printed data snapshot** (labels re-render from the snapshot, not from live data), container inventory status, reprint reason and the label it supersedes.

![Label record](images/19-label-ledger-record.png)
*A single label's ledger record — identity, audit fields and the printed-data snapshot.*

### 23.4 Reprint & cancellation rules

- **Reprinting** any set that is still Active demands a **Reprint Reason**: *"Labels of type X have already been printed for Y. Provide a reprint reason to reprint."* The old labels become **Superseded**, with per-label lineage.
- **Cancellation** happens automatically with the source document: cancelling a Purchase Receipt, an Inventory Status Change or a Work Order cancels its Active labels.
- **Scanning is the enforcement point.** Every scan during dispensing validates the label:
  - unknown code → *"Unrecognised label or batch"*;
  - superseded/cancelled → *"This label is … — it has been replaced or cancelled. Scan the container's current label."*;
  - wrong material → *"Wrong material: this container is X, expected Y."*;
  - container status not usable → *"This container is {status} and cannot be dispensed for production."*

> ⚠️ Physically remove/destroy superseded labels when you stick on new ones — the system will refuse the old ones at scan, but a clean drum avoids confusion.

### 23.5 Who may print

Printing roles: Manufacturing User/Manager, Stock User/Manager, System Manager. Receipt-crate printing additionally requires Stock User/Stock Manager; production labels Manufacturing User/Manager.

---

# Part VIII — Signatures, Audit & Reports

## 24. Electronic Signatures & Audit Trail

### 24.1 How the e-signature works

At each signature point the system opens a password dialog. Your **login password** is verified server-side; on success a **Signature Log** entry (`SL######`) records: timestamp, user, full name, e-mail, job title, department, the signed document and the activity. A wrong password aborts the action: *"Incorrect password. Please try again."*

![Signature Log](images/20-signature-log.png)
*The Signature Log — every e-signature with user, document and timestamp.*

### 24.2 Where signatures are required

| Action | Signature |
|---|---|
| Every **BOM workflow action** (Submit / Approve / Reject / Send Back / Inactive) | Acting user, with the action name logged |
| **Set as Default** on a Released BOM | Acting user |
| **Inventory Status Change submit** (batch disposition) | Acting user; snapshot also stamped into the ISC's Electronic Signature tab |
| **Every edit of an existing Batch record** | Acting user |
| **Narcotic weighing** | A **second operator** (role Narcotic Approver, different person, their own password) |

### 24.3 Audit artifacts

- **Signature Log** — the signature register (GMP workspace → Labels & Audit).
- **Inventory Status Change documents + Inventory Status Change Report** — the batch disposition history.
- **Reclassification Stock Entries** — every status change is a ledger fact.
- **Label Print Ledger** — full label history incl. supersede lineage and reasons.
- **Document versioning** — compliance doctypes track changes (standard Frappe versioning).
- Prepared/Approved/Released user + datetime stamps on each BOM.

## 25. Reports

| Report | What it shows | Audience |
|---|---|---|
| **Inventory Status Balance** | Live per item / batch / warehouse / status balances from the ledger dimension (filters: item, group, warehouse, status, batch, GMP-only). The go-to stock-status view. | QC, QP, Stock, Manufacturing |
| **Inventory Status Change Report** | Audit log of every disposition: lot, vendor lot, qty (also in containers), warehouse, dates, remarks, signer + timestamp. | QA/QC/QP |
| **Reduced Testing** | Per received lot: supplier, manufacturer, lot, theoretical vs current SSL batch counter, "Full Testing?" flag — supports the every-10th-batch full-testing regime. | QC, QA |
| **Work Order Stock Demand** | WO-wise shortage tree. "Available" counts only Released + Conditional Released stock and excludes the dispensing warehouses; Quarantine is shown separately as the QC pipeline; contention between WOs is allocated by planned start date. | Logistics, Production |
| **Weighing Report** | One row per dispensed batch across Work Orders (filters: WO, dates, company, material): required vs dispensed quantity with a per-material tolerance verdict — ✓ In tolerance / ⚠ Out / Not weighed. The same data prints per WO via the **Weighing Report** button on the Work Order form (Released onward). | Production, QA |

All are linked from the GMP Compliance workspace.

![Inventory Status Balance report](images/22-report-inventory-status-balance.png)
*Inventory Status Balance — live per item / batch / warehouse / status quantities with colour pills.*

![Inventory Status Change report](images/23-report-isc.png)
*Inventory Status Change Report — the disposition audit log with quantities, dates and signer.*

![Reduced Testing report](images/24-report-reduced-testing.png)
*Reduced Testing — per received lot: theoretical vs current SSL batch counter and the Full Testing flag.*

![Work Order Stock Demand report](images/25-report-wo-stock-demand.png)
*Work Order Stock Demand — WO-wise shortages counting only usable (Released / Conditional Released) stock.*

![Weighing Report](images/27-report-weighing.png)
*The Weighing Report — one row per dispensed batch with required vs dispensed quantities and the tolerance verdict.*

---

# Part IX — Administration

## 26. Medo Settings Reference

**Medo Settings** (single document, System Manager only) is the central control panel:

![Medo Settings](images/26-medo-settings.png)
*Medo Settings — GMP scope, enforcement mode, dispensing route and all validity defaults in one place.*

| Setting | Controls |
|---|---|
| **R&D Warehouse** (required) | Where existing stock moves during R&D → Commercial item conversion. |
| **GMP Item Groups** | THE GMP scope switch: status tracking, supplier-approval gating, mandatory status fields, PO gating. Includes descendant groups automatically; syncs the *Is GMP* flags on groups and items on save. |
| **BOM Product Item Groups / BOM Raw Material Item Groups** | Which items may be a BOM product / BOM component (empty = all). |
| **Purchase Item Groups / Produced Item Groups** | Auto-set *Is Purchase Item* / *Is Manufactured* on items. |
| **Supplier Status Validity (Years)** (default 3) | Auto Valid-To on Supplier Status. |
| **Supplier Status Item Groups** | Item picker filter on Supplier Status. |
| **Manufacturer Validity (Years)** (default 3) | Auto next-audit / TA-expiry / next-approval dates. |
| **Batch Counter Reset Frequency** (Yearly / Semi-Annual) | SSL batch-counter resets (Jan, or Jan + Jul). |
| **Inventory Status Enforcement** (Off / **Warn** / Enforce) | Behaviour of the GMP stock guards (chapter 17). Set to Enforce after all legacy stock is classified. |
| **Weighing Operations** | Which Job Card operations show the legacy *Start Weighing* button. |
| **Weigh via Dispensing Queue (bypass Job Cards)** | ON: new WOs create no Job Cards; dispensing runs against the WO from the queue (the current mode). |
| **Production Stages** | Controlled vocabulary for Intermediate labels (Tableting, Packing, Mixing…). |
| **Dispensing Route** | The ordered stage chain (chapter 8.2). |
| **Pick List Excluded Warehouses** | Warehouses pick lists must ignore (staging/weighing/WIP). |

## 27. Manufacturing Settings

Relevant entries in **Manufacturing Settings** (Manufacturing Manager):

- **Make Serial No / Batch from Work Order** — must be ON: it creates the FG batch at WO release (the *Assigned Batch* used by labels and the queue).
- **Backflush Raw Materials Based On = Material Transferred for Manufacture** — the declared-yield finish depends on this: consumption equals what was actually dispensed.
- Default WIP / Finished Goods / Scrap warehouses, overproduction %, capacity-planning switches — standard ERPNext semantics.

## 28. Scheduled Background Jobs

| Frequency | Job |
|---|---|
| Daily | Expired batches → **Rejected** (+ "Expired" remark); retest-due batches → **Quarantine**. |
| Daily | Disable batches whose entire stock is Rejected (re-enable otherwise). |
| Daily | Expire Supplier Status records past Valid To. |
| Daily | Minimum-stock projections → **Logistics** notifications. |
| Daily | Manufacturer document expiry (180 days) & reduced-testing evaluation (60 days) reminders. |
| Hourly | Deactivate BOMs of R&D products. |
| Monthly | Reset SSL batch counters (per configured frequency). |

## 29. Reporting Problems (Application Issues)

Use the in-system tracker **Application Issues** (series `AISS-MM-YYYY-`): describe the issue, steps to reproduce, expected vs actual, attach screenshots; set Priority P1–P4. Status flow: Open → Replied / On Hold → Resolved → Closed. Available to all employees.

---

# Appendices

## Appendix A. Role Matrix

| Action | Role(s) |
|---|---|
| Create/submit Purchase Order | Purchase User |
| Approve PO (department) | Department Purchase Approver |
| Approve PO (raw materials) | Logistics |
| Approve PO (> 500 / final > 3000) | Purchasing Manager / Purchase Manager |
| Purchase Receipt, container labels | Stock User, Stock Manager |
| Item rename / group change | Stock Manager, System Manager |
| Manufacturer / Chain maintenance | Stock Manager, Stock User |
| Supplier Status workflow (all steps) | QA Admin group |
| BOM Draft → submit | QA |
| BOM first approval | RA |
| BOM release | QP |
| BOM deactivate | Logistics |
| BOM set-as-default / bulk (de)activate | Manufacturing Manager, System Manager |
| WO Draft → Firmed | Logistics |
| WO Firmed → Released | Production Manager, Manufacturing User |
| Dispensing Queue (all actions incl. weighing & finish) | Manufacturing User, Manufacturing Manager, System Manager |
| Narcotic second signature | Narcotic Approver (different person) |
| Batch status change (raw materials) | QC, QP (per ISTR rules) |
| Batch status change (semi-finished/finished) | QP |
| Maintain ISTR matrix | Quality Manager, System Manager |
| Label printing | Manufacturing User/Manager, Stock User/Manager, System Manager |
| Medo Settings | System Manager |

## Appendix B. Status Transition Matrix

Active rules (see chapter 15; ✔QC/QP = QC **and** QP allowed, ✔QP = QP only):

| From \ To | Quarantine | Released | Cond. Released | Blocked | Rejected |
|---|---|---|---|---|---|
| **Unclassified** | free | free | free | free | free (first-time classification, no rule needed) |
| **Quarantine** | — | ✔ QC/QP (raw) · ✔ QP (SF/FG) | ✖ | ✔ QC/QP (raw) · ✔ QP (SF/FG) | ✖ (scheduler only) |
| **Released** | ✔ QC/QP (raw) · ✔ QP (SF/FG) | — | ✖ | ✔ QC/QP (API only) | ✖ (scheduler only) |
| **Cond. Released** | ✖ | ✖ | — | ✖ | ✖ |
| **Blocked** | ✖ | ✖ | ✖ | — | ✖ |
| **Rejected** | ✖ | ✖ | ✖ | ✖ | — |

*raw = API, Excipient, Auxiliaries, Packaging Materials, Non-BOM Materials · SF/FG = Semi Finished, Finished.*
✖ = currently no active rule — the move is refused until Quality Manager adds one. The daily scheduler performs Expiry → Rejected and Retest → Quarantine outside the matrix.

## Appendix C. Common Error Messages

| Message (abridged) | Cause | Resolution |
|---|---|---|
| *"no Approved Supplier Status exists for supplier …"* | GMP item on PO without Approved SSL | Qualify the supplier (ch. 10) |
| *"Please create a Supplier Status for this item"* | Receipt of GMP item with no SSL at all | Create the SSL first |
| *"Supplier Status … not Approved … Batch has been set to Blocked"* | Receipt against unapproved SSL | Expected: stock lands Blocked; finish qualification then re-disposition |
| *"Row #i: GMP item X requires From/To Inventory Status"* | Missing status on a stock row | Fill the status field (auto-defaults usually handle it) |
| *"…cannot be used for production from status X"* | Consuming non-Released GMP stock | Release the batch via ISC, or use the Allow-Quarantine item flag policy |
| *"Transition Not Allowed"* / *"Not Authorized"* | ISC move not in the ISTR matrix / role missing | Quality Manager adds the rule; or the right role performs it |
| *"Stale Inventory Status Change"* | Stock moved while the ISC was open | Reopen the batch and redo the grid |
| *"Remarks are mandatory when changing status to …"* | Rejected/Blocked/Cond. Released without remark | Enter remarks |
| *"This BOM is Released — no edits allowed"* | Editing a Released BOM | Workflow → Inactive, create a new version |
| *"Only one Excipient line can be Factorizing"* | Second flagged excipient | Keep exactly one |
| *"Batch Required"* / *"Assay % Required"* at WO release | Factorized API row incomplete / split row without lot | Complete the planned-lot data |
| *"Label … has been replaced or cancelled"* | Scanning a superseded/cancelled label | Find the container's current label |
| *"Wrong material: this container is X, expected Y"* | Scanned the wrong drum | Get the right container |
| *"Over-dispense blocked …"* | Cumulative weighing beyond upper tolerance | Stop; the requirement is already covered |
| *"Under-dispensed below tolerance — not yet issued…"* | Completing the console too early | Weigh the listed materials |
| *"Material of {WO} is still in the weighing room"* | Finishing with leftovers unreturned | Return to staging (move ④) |
| *"Produced qty … exceeds the remaining Work Order quantity"* | Declared yield above plan | Declare ≤ remaining qty |
| *"The narcotic approver must be a second operator"* | Operator tried to self-approve | A different Narcotic Approver signs |
| *"Incorrect password"* | E-signature failed | Retype your login password |
| *"Please Select R&D Warehouse using Medo Settings…"* | R&D conversion without config | Set Medo Settings → R&D Warehouse |

## Appendix D. Glossary

| Term | Meaning |
|---|---|
| **ASL / SSL** | Approved Supplier List — the Supplier Status doctype (`SSL######`). |
| **Assigned Batch** | The finished-goods batch auto-created at WO release. |
| **Backflush** | Automatic consumption of raw materials at manufacture, based on what was transferred. |
| **Dispensing** | Weighing out raw materials for a production batch. |
| **Factorizing** | Assay-based adjustment of the API charge, compensated by one excipient. |
| **FEFO** | First-Expiry-First-Out batch picking. |
| **GMP item** | Item whose group is in Medo Settings → GMP Item Groups; subject to status tracking and supplier gating. |
| **ISC** | Inventory Status Change — the batch disposition document. |
| **ISTR** | Inventory Status Transition Rule — the allowed-moves matrix. |
| **Process Loss** | Declared yield shortfall on the final Manufacture entry. |
| **Rest container** | The last, partially-filled container of a label set (qty written by hand). |
| **SRE** | Stock Reservation Entry — reserves staged/weighing stock for one Work Order. |
| **WIP** | Work-In-Progress warehouse — where dispensed material collects for the batch. |

## Appendix E. Known Behaviours & Caveats

1. **Enforcement is currently "Warn".** GMP status guards warn but do not block. Plan the switch to **Enforce** once all legacy (Unclassified) stock is classified.
2. **Legacy status fields on Batch.** Older fields (`batch_status`, `custom_status`) still exist from previous mechanisms and are stale on recent batches — the **ledger dimension is the single source of truth**; use the Batch dashboard or Inventory Status Balance report, not those fields.
3. **Batch Audit Trail** exists on the workspace but is not populated — the operative audit trail is ISC + Signature Log + reclassification stock entries.
4. **No transitions out of Blocked/Rejected** (and none into Rejected/Conditional Released) are configured — intentional until QA defines them; the scheduler handles expiry-driven rejection.
5. One live ISTR anomaly: a Quarantine → Released rule for Excipient with role "All" — QA should review and correct it to QC/QP.
6. **Ledger precision is 2 decimals** on this site — weighing readings are rounded accordingly.
7. The demo warehouse group "**Wearhouse A - M**" (typo) currently hosts the weighing staging/room warehouses; rename with care since the dispensing route references them.
8. A large quantity currently sits under **Rejected** status in the ledger — worth a data-quality review.
9. Mandatory-status prompting on forms is client-side; the authoritative gate is the server guard in the configured enforcement mode.
10. **Q-Shipment e-mail notification on customer shipments** (Inventory workshop, 23.09.2024) is on the sales side and is not implemented; Conditional Released stock is dispatchable without an alert today.
11. **Label types from the workshops not yet realised:** the **Chest** (stainless-drum, PI-CHEST) type is seeded but has no print button anywhere (open "FAL to advise" decision from the Work Orders workshop, zero prints on the live site), and the **warning labels** and **"data logger available" labels** named in the Items workshop don't exist as Label Types at all.
12. *Resolved 2026-07-16:* the two earlier caveats here — no R&D shipment block, and no weighing report — were both implemented: R&D lines/warehouses are now hard-blocked on Sales Order / Delivery Note / Sales Invoice (chapter 6.4), and the **Weighing Report** exists both as a filterable report and as a per-WO print (chapter 25).

---

*Generated from the medo_compliance / medochemie / weighing_scale apps and live site data on 2026-07-16. For the underlying technical design see `docs/ARCHITECTURE.md`, `docs/GMP_COMPLIANCE_DESIGN.md` and `docs/INVENTORY_STATUS_DIMENSION_PLAN.md` in this folder.*
