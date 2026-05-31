import frappe
from frappe import _
from frappe.model.mapper import get_mapped_doc
from frappe.utils import get_link_to_form


def _gmp_item_groups():
	"""GMP-controlled item groups, sourced from Medo Settings.gmp_item_groups."""
	return {r.item_group for r in frappe.get_all(
		"BOM Item Group Filter",
		filters={"parenttype": "Medo Settings", "parentfield": "gmp_item_groups"},
		fields=["item_group"],
	)}


def _is_gmp_item(item_code):
	"""An item is GMP if its item_group is in the Medo Settings GMP table."""
	item_group = frappe.db.get_value("Item", item_code, "item_group")
	return item_group in _gmp_item_groups()


def set_approval_fields(self, event):
    """Compute workflow routing fields before save."""
    if not self.items:
        self.custom_all_raw_materials = 0
        return
    gmp_groups = _gmp_item_groups()
    self.custom_all_raw_materials = 1 if gmp_groups and all(
        frappe.db.get_value("Item", row.item_code, "item_group") in gmp_groups
        for row in self.items
        if row.item_code
    ) else 0


def check_psi(self, event):
    """Validate Purchase Order: items in GMP item groups (Medo Settings) must have
    an Approved Supplier Status. Non-GMP items are skipped."""
    gmp_groups = _gmp_item_groups()
    for row in self.items:
        item_group = frappe.db.get_value("Item", row.item_code, "item_group")
        if item_group not in gmp_groups:
            continue

        approved = frappe.db.exists("Supplier Status", {
            "based_on_value": row.item_code,
            "party": self.supplier,
            "custom_estatus_": "Approved",
            "disabled": 0,
        })
        if approved:
            continue

        any_ssl = frappe.db.exists("Supplier Status", {
            "based_on_value": row.item_code,
            "party": self.supplier,
        })
        if any_ssl:
            frappe.throw(_("{0}: no Approved Supplier Status exists for supplier {1}. Please check {2}.").format(
                row.item_code, self.supplier, get_link_to_form("Supplier Status", any_ssl)
            ))
        else:
            frappe.throw(_("Please create an Approved Supplier Status for GMP item '{0}' and supplier {1}.").format(
                row.item_code, self.supplier
            ))

@frappe.whitelist()
def get_ssl_details(ssl_name):
	"""Return manufacturer & supplier article fields for a given Supplier Status (SSL)."""
	if not ssl_name:
		return
	return frappe.db.get_value(
		"Supplier Status",
		ssl_name,
		[
			"custom_manufacturer",
			"custom_manufacturer_name",
			"custom_supplier_article_name",
			"custom_external_article_number",
			"custom_vendor_unit_uom",
		],
		as_dict=True,
	)


@frappe.whitelist()
def to_check_item_category(item_code, supplier):
	"""Silent auto-populate for the PO Item row from a default approved Supplier Status.
	Does not throw — selection should always succeed; the hard check is in check_psi (validate)."""
	if not _is_gmp_item(item_code):
		return

	psi = frappe.get_all("Supplier Status",
		filters={"based_on_value": item_code, "party": supplier, "custom_dfault_for_purchase": 1, "custom_estatus_": "Approved", "disabled": 0},
		fields=["name", "custom_external_article_number", "custom_supplier_article_name", "custom_vendor_unit_uom", "custom_manufacturer", "custom_manufacturer_name"],
		limit=1
	)
	return psi[0] if psi else None


@frappe.whitelist()
def get_items_for_supplier(doctype, txt, searchfield, start, page_len, filters):
	"""Return items selectable on a PO for the given supplier.

	- Items in GMP item groups (Medo Settings.gmp_item_groups):
	    require an Approved (not disabled) Supplier Status for this supplier.
	- Items in non-GMP item groups:
	    require the supplier to be in the Item's Supplier Items table,
	    or matched on Item.custom_supplier.
	"""
	supplier = filters.get("supplier")
	if not supplier:
		return frappe.db.sql("""
			SELECT name, item_name, item_group FROM `tabItem`
			WHERE disabled = 0 AND (name LIKE %(txt)s OR item_name LIKE %(txt)s)
			ORDER BY name LIMIT %(start)s, %(page_len)s
		""", {"txt": f"%{txt}%", "start": start, "page_len": page_len})

	gmp_groups = [r.item_group for r in frappe.get_all(
		"BOM Item Group Filter",
		filters={"parenttype": "Medo Settings", "parentfield": "gmp_item_groups"},
		fields=["item_group"],
	)]

	params = {"txt": f"%{txt}%", "supplier": supplier, "start": start, "page_len": page_len}

	if gmp_groups:
		params["gmp_groups"] = gmp_groups
		gmp_filter = "i.item_group IN %(gmp_groups)s"
		non_gmp_filter = "i.item_group NOT IN %(gmp_groups)s"
	else:
		# Nothing configured as GMP — every item follows the non-GMP rule.
		gmp_filter = "1=0"
		non_gmp_filter = "1=1"

	return frappe.db.sql(f"""
		SELECT i.name, i.item_name, i.item_group FROM `tabItem` i
		WHERE i.disabled = 0
		AND (i.name LIKE %(txt)s OR i.item_name LIKE %(txt)s)
		AND (
			(
				{gmp_filter}
				AND EXISTS (
					SELECT 1 FROM `tabSupplier Status` ss
					WHERE ss.based_on_value = i.name
					  AND ss.party = %(supplier)s
					  AND ss.custom_estatus_ = 'Approved'
					  AND ss.disabled = 0
				)
			)
			OR
			(
				{non_gmp_filter}
				AND (
					i.custom_supplier = %(supplier)s
					OR EXISTS (
						SELECT 1 FROM `tabItem Supplier` isp
						WHERE isp.parent = i.name AND isp.supplier = %(supplier)s
					)
				)
			)
		)
		ORDER BY i.name LIMIT %(start)s, %(page_len)s
	""", params)
