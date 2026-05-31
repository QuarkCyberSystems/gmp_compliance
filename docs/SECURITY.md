# Medo Compliance Security Guide

## Authentication & Authorization

### Role-Based Access Control

The application uses Frappe's role-based permission system with these key roles:

| Role | Permissions |
|------|-------------|
| Stock Manager | Item operations, stock transfers, batch management |
| Stock User | Basic stock operations, repack containers |
| Manufacturing User | Work order operations, dispensing entries |
| Manufacturing Manager | BOM management, work order approval |
| QA Manager | Supplier Status approval (when workflow enabled) |
| System Manager | Full system access |

### API Endpoint Protection

All whitelisted API endpoints include permission checks:

```python
@frappe.whitelist()
def sensitive_operation():
    frappe.only_for(["Required Role", "System Manager"])
    # ... operation logic
```

### E-Signature Verification

For compliance-critical operations:

1. User submits password with the action
2. Password verified against user's stored credentials
3. Signature Log entry created with:
   - Timestamp
   - User ID
   - Full Name (fetched)
   - Document Type and Name
   - Action description

## Data Protection

### Audit Trail

All status changes are logged via:
- Signature Log (e-signature records)
- Batch Audit Trail (batch changes)
- Standard Frappe Version system

### Sensitive Data Handling

**DO NOT log:**
- User passwords
- API keys
- Authentication tokens

**Logging policy:**
```python
# WRONG - Never log credentials
frappe.log_error(f"usr: {usr}, pwd: {pwd}", "Debug")

# CORRECT - Log action without sensitive data
frappe.log_error("Authentication failed for user", "Auth Error")
```

## SQL Security

### Parameterized Queries

All database queries use parameterized queries:

```python
# CORRECT - Parameterized query
frappe.db.sql("""
    SELECT * FROM `tabBatch`
    WHERE name = %(batch_name)s
""", {"batch_name": batch_name})

# WRONG - String interpolation (SQL injection risk)
frappe.db.sql(f"SELECT * FROM `tabBatch` WHERE name = '{batch_name}'")
```

### Input Validation

All API inputs are validated before use:

```python
@frappe.whitelist()
def process_item(item_code):
    # Validate existence
    if not frappe.db.exists("Item", item_code):
        frappe.throw(_("Item {0} does not exist").format(item_code))

    # Proceed with validated input
    doc = frappe.get_doc("Item", item_code)
```

## Production Security Checklist

- [ ] Remove all `frappe.errprint()` statements
- [ ] Remove all `frappe.msgprint("Test")` debug statements
- [ ] Remove all `console.log()` from JavaScript
- [ ] Verify no credentials in logs
- [ ] Confirm all API endpoints have permission checks
- [ ] Review `ignore_permissions=True` usage
- [ ] Enable HTTPS
- [ ] Set secure cookie flags
- [ ] Configure CORS appropriately

## Incident Response

If a security issue is discovered:

1. Document the vulnerability
2. Assess impact and affected data
3. Apply fix to development environment
4. Test fix thoroughly
5. Deploy to staging
6. Security team sign-off
7. Deploy to production
8. Monitor for exploitation

## Reporting Security Issues

Contact: security@quarkcs.com

Do not disclose vulnerabilities publicly until patched.
