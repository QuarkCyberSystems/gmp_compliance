# Medo Compliance Architecture

## Overview

Medo Compliance is a Frappe/ERPNext application designed for pharmaceutical manufacturing compliance. It extends ERPNext's manufacturing and inventory modules with GMP (Good Manufacturing Practice) requirements.

## Application Structure

```
medo_compliance/
├── controller/           # Business logic controllers
│   ├── batch.py         # Batch status management
│   ├── item.py          # Item operations and R&D workflows
│   ├── stock_entry.py   # Stock entry extensions
│   ├── work_order.py    # Work order extensions
│   ├── bom.py           # BOM management
│   ├── manufacturer.py  # Manufacturer notifications
│   └── pick_list.py     # FEFO batch selection
├── override_files/       # DocType class overrides
├── medo_compliance/      # DocTypes and configurations
│   ├── doctype/         # Custom DocTypes
│   └── notification/    # Notification templates
├── tests/               # Test suite
│   ├── unit/           # Unit tests
│   └── integration/    # Integration tests
└── public/             # Client-side assets
```

## Core Components

### 1. Batch Status Management

The system manages batch status through:
- **Batch Status Balance**: Tracks quantity per status per warehouse
- **Inventory Status Change**: Documents status transitions with e-signatures
- **Signature Log**: Audit trail for status changes

Status Flow:
```
Quarantine → Released → (Conditional Released) → Blocked
     ↑                                              ↓
     └──────────── Retesting ←──────────────────────┘
```

### 2. Scheduled Tasks

Daily tasks:
- `batch_status_change()`: Auto-block expired batches
- `doc_active_and_deactive()`: Disable rejected batches
- `status_expired()`: Expire Supplier Status records
- `min_qty_notification()`: Stock level alerts
- Manufacturer document expiry notifications

Hourly tasks:
- `deactivate_bom()`: Deactivate R&D BOMs

### 3. Document Events

Key document hooks:
- **Item**: Batch series assignment
- **Batch**: Lot number and customer info from source document
- **Stock Entry**: Batch assignment from Work Order
- **Purchase Receipt**: PSI batch counter update
- **Pick List**: FEFO batch validation

## Security Model

### Permission Levels

| Function | Required Role |
|----------|--------------|
| Item Rename | Stock Manager, System Manager |
| Repack Container | Stock User, Stock Manager |
| Dispense Entry | Manufacturing User, Manufacturing Manager |
| BOM Workflow | Manufacturing Manager |

### E-Signature Verification

All status changes require password verification:
1. User enters password
2. System validates via `check_password()`
3. Signature Log created with timestamp, user, and action

## Integration Points

### ERPNext Core

- Extends: Item, Batch, BOM, Work Order, Stock Entry
- Overrides: Item class, Work Order class
- Custom Fields: See fixtures in hooks.py

### Weighing Scale Integration

The system integrates with physical weighing scales for GMP-compliant material dispensing.

**Apps involved:**
- `weighing_scale` - Separate Frappe app for scale hardware integration
- `medochemie/weighing_module` - API endpoints for weighing operations

**weighing_scale app DocTypes:**
- `Weighing Scale Configuration Entry` - Scale connection settings
- `Weighing Scale Entry` - Individual weight readings
- `Weighing Scale Values` - Captured weight values
- `Weighing Scale Audit Trail` - GMP audit trail for weighing operations

**medochemie/weighing_module APIs:**
| Endpoint | Purpose |
|----------|---------|
| `get()` | Get BOM Weighed Items for a job card |
| `validate_batch()` | Validate batch for work order |
| `get_batches_by_item()` | List batches for an item |
| `save_weighted_items()` | Save weighed items to job card |
| `get_narcotic_approver_users()` | Get users with Narcotic Approver role |
| `custom_get_bom()` | Get BOM items with storage location |
| `execute_employee_peer_user()` | Get employee info by user ID |

**User validation:**
- `validate_usr()` / `validate_usr_new()` - Validate user credentials at weighing station

**Job Card Extensions:**
- `check_job_card_status()` - Check job card status
- `check_work_order_operation_status()` - Check operation status

### External Systems

- Office 365 SSO (optional)
- Weighing Scale hardware (serial/USB connection)
