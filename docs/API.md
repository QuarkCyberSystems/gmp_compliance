# Medo Compliance API Reference

## Controller APIs

### Batch Controller

#### `validate_password(passcode, dt, dn)`
Validates user password and creates a signature log entry.

**Parameters:**
- `passcode` (str): User's password
- `dt` (str): DocType name
- `dn` (str): Document name

**Returns:** "Success" on valid password

**Raises:** `AuthenticationError` on invalid password

**Required Permission:** Any logged-in user

---

#### `validate_password1(passcode, dt, dn, actions)`
Extended version with action logging.

**Parameters:**
- `passcode` (str): User's password
- `dt` (str): DocType name
- `dn` (str): Document name
- `actions` (str): Action description for audit trail

**Returns:** "Success" on valid password

---

### Item Controller

#### `item_rename(item, custom_item_group_prefix, item_group)`
Renames an item with a new prefix from its item group.

**Parameters:**
- `item` (str): Current item code
- `custom_item_group_prefix` (str): New prefix
- `item_group` (str): Target item group

**Returns:** New item name

**Required Permission:** Stock Manager, System Manager

---

#### `duplicate_item(item)`
Handles R&D to Commercial item transition.

**Parameters:**
- `item` (str): Item code to transition

**Returns:** "Success" on completion

**Actions:**
1. Deactivates active BOMs
2. Quarantines existing stock
3. Moves stock to R&D warehouse

---

#### `create_supplier_specific_item(source_name, target_doc=None)`
Creates a Supplier Status document from an Item.

**Parameters:**
- `source_name` (str): Source item code
- `target_doc` (dict, optional): Target document

**Returns:** Mapped Supplier Status document

---

### Stock Entry Controller

#### `create_repack_container(name)`
Creates a repack stock entry from an existing stock entry.

**Parameters:**
- `name` (str): Source Stock Entry name

**Returns:** New Stock Entry name

**Required Permission:** Stock User, Stock Manager

---

### Work Order Controller

#### `create_dispense_entry(work_order)`
Creates Dispensing Entry documents for work order items.

**Parameters:**
- `work_order` (str): Work Order name

**Required Permission:** Manufacturing User, Manufacturing Manager

---

### BOM Controller

#### `update_bom_workflow_state(item, category)`
Updates BOM active state based on item category.

**Parameters:**
- `item` (str): Item code
- `category` (str): "R&D" or "Commercial"

**Required Permission:** Manufacturing Manager

---

#### `get_item_group_items()`
Returns item groups under Raw Material or Semi Finished.

**Returns:** List of item group names

---

#### `get_item_group_items1()`
Returns item groups under Finished or Semi Finished.

**Returns:** List of item group names

---

### Supplier Specific Item Controller

#### `fetch_supplier_address_contact(custom_manufacturer)`
Fetches address and contact HTML for a manufacturer.

**Parameters:**
- `custom_manufacturer` (str): Manufacturer name

**Returns:** Dict with `contact_html` and `address_html`

---

## Weighing Module APIs (medochemie app)

Located in `medochemie/weighing_module/api.py`

### `get(name)`
Returns BOM Weighed Items for a job card with narcotic flag.

**Parameters:**
- `name` (str): Job Card name

**Returns:** List of BOM Weighed Items with `custom_narcotic` flag

---

### `get_batches_by_item(item_code)`
Returns all batches belonging to an item.

**Parameters:**
- `item_code` (str): Item code

**Returns:** List of batch names

---

### `validate_batch(work_order)`
Validates and returns batch information for a work order.

**Parameters:**
- `work_order` (str): Work Order name

**Returns:** List of batch details (Stock Entry, Item Code, QTY, UoM, Batch No, etc.)

**Note:** Uses parameterized queries to prevent SQL injection.

---

### `save_weighted_items(job_card_name, weighted_items_data)`
Saves weighted items to a job card.

**Parameters:**
- `job_card_name` (str): Job Card name
- `weighted_items_data` (str): JSON string of weighted items

**Returns:** Response dict with `success`, `message`, `job_card`, `error`

**Required Permission:** Manufacturing User, Manufacturing Manager

---

### `get_narcotic_approver_users()`
Returns list of users with Narcotic Approver role.

**Returns:** List of user names

---

### `custom_get_bom(bom_name)`
Returns BOM items with storage location information.

**Parameters:**
- `bom_name` (str): BOM name

**Returns:** List of BOM items with `storage_abstract_location`

---

### `execute_employee_peer_user(user_id)`
Returns employee information for a user.

**Parameters:**
- `user_id` (str): User ID

**Returns:** List with employee name, first_name, last_name, user_id

---

## User Validation APIs (medochemie app)

Located in `medochemie/weighing_module/user_validation.py`

### `validate_usr(usr, pwd)` [allow_guest=True]
Validates user credentials at weighing station.

**Parameters:**
- `usr` (str): Username
- `pwd` (str): Password

**Response fields:**
- `user`: Dict with full_name, email, roles
- `message`: Status message
- `success`: Boolean

---

## Scheduled Tasks

### Daily Tasks

| Function | Description |
|----------|-------------|
| `batch_status_change()` | Updates batch status based on retesting/expiry dates |
| `doc_active_and_deactive()` | Disables rejected batches |
| `status_expired()` | Expires Supplier Status records past valid_to date |
| `min_qty_notification()` | Creates alerts for items below minimum stock |
| `send_manufacturer_document_notifications()` | Alerts for expiring manufacturer documents |

### Hourly Tasks

| Function | Description |
|----------|-------------|
| `deactivate_bom()` | Deactivates R&D BOMs with Open workflow state |

---

## Error Handling

All API endpoints follow this pattern:

```python
try:
    # Business logic
except (frappe.DoesNotExistError, frappe.ValidationError) as e:
    frappe.log_error(str(e), "Error Title")
except Exception as e:
    frappe.log_error(frappe.get_traceback(), "Unexpected Error")
    raise
```

## Response Format

Success responses return the result directly.
Error responses use `frappe.throw()` which returns:

```json
{
    "exc_type": "ValidationError",
    "message": "Error message"
}
```
