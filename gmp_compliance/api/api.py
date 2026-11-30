import frappe


@frappe.whitelist()
def get_batch_status_balances(batch_no):
    """Per-(warehouse, inventory status) balance for a batch, read from the native
    Stock Ledger (Inventory Status dimension) — the source of truth — not the legacy
    Batch Status Balance table. Covers both direct-batch SLEs and bundle-based SLEs
    (this site tracks batches via Serial and Batch Bundles, where SLE.batch_no is null
    and the qty/batch live on the bundle entries). Only meaningful for GMP items."""
    if not batch_no:
        return []

    item = frappe.db.get_value("Batch", batch_no, "item")
    if not item or not frappe.db.get_value("Item", item, "custom_is_gmp"):
        return []  # status tracking applies to GMP items only

    uom = frappe.db.get_value("Item", item, "stock_uom")

    rows = frappe.db.sql(
        """
        select warehouse, status, sum(qty) as qty from (
            select sle.warehouse as warehouse,
                   coalesce(nullif(sle.inventory_status, ''), 'Unclassified') as status,
                   sle.actual_qty as qty
            from `tabStock Ledger Entry` sle
            where sle.batch_no = %(b)s and sle.is_cancelled = 0

            union all

            select sle.warehouse as warehouse,
                   coalesce(nullif(sle.inventory_status, ''), 'Unclassified') as status,
                   sbe.qty as qty
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe
                 on sbe.parent = sle.serial_and_batch_bundle
            where sbe.batch_no = %(b)s and sle.is_cancelled = 0
              and (sle.batch_no is null or sle.batch_no = '')
        ) t
        group by warehouse, status
        having abs(sum(qty)) > 0.0001
        order by warehouse, status
        """,
        {"b": batch_no},
        as_dict=True,
    )
    for r in rows:
        r["uom"] = uom
    return rows
