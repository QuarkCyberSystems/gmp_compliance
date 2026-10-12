import frappe


@frappe.whitelist()
def get_batch_size_rule(item_code):
	"""Batch-size control for a production item: type (Fixed/Range) from the item's
	Item Group, plus the Min/Max WO Qty range bounds. Used by the Work Order form to
	lock or bound the Qty to Manufacture. Falls back to Min==Max inference."""
	if not item_code:
		return {}
	item = frappe.db.get_value("Item", item_code, ["item_group", "custom_min_wo_qty", "custom_max_wo_qty"], as_dict=True)
	if not item:
		return {}
	size_type = item.item_group and frappe.db.get_value("Item Group", item.item_group, "custom_batch_size_type")
	min_qty, max_qty = frappe.utils.flt(item.custom_min_wo_qty), frappe.utils.flt(item.custom_max_wo_qty)
	if not size_type:
		if min_qty and max_qty and min_qty == max_qty:
			size_type = "Fixed"
		elif min_qty or max_qty:
			size_type = "Range"
	return {"type": size_type or "", "min_qty": min_qty, "max_qty": max_qty}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def released_bom_query(doctype, txt, searchfield, start, page_len, filters):
	"""BOM link query for Work Order: active BOMs in the 'Released' workflow state.
	Mirrors erpnext.controllers.queries.bom but does not require docstatus=1, since
	BOMs in this site stay at docstatus 0 and use the BOM workflow instead."""
	item = (filters or {}).get("item")
	conditions = ["b.is_active = 1", "b.docstatus < 2",
		"(b.workflow_state = 'Released' or b.workflow_state is null or b.workflow_state = '')"]
	values = {"txt": "%" + (txt or "") + "%", "start": start or 0, "page_len": page_len or 20}
	if item:
		conditions.append("b.item = %(item)s")
		values["item"] = item
	conditions.append("b.`{0}` like %(txt)s".format(searchfield or "name"))

	return frappe.db.sql(
		"""select b.name, b.item
		from `tabBOM` b
		where {conditions}
		order by b.idx desc, b.name
		limit %(page_len)s offset %(start)s""".format(conditions=" and ".join(conditions)),
		values,
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def released_batch_query(doctype, txt, searchfield, start, page_len, filters):
    """Batch picker for Work Order required items: only batches of the item that hold
    usable (Released / Conditional Released) stock in the row's source warehouse, ordered
    FEFO (earliest expiry first). Implements the spec rule that the system suggests
    Released lots via FEFO while still letting the user pick any other Released lot.

    A batch is offered only if its usable qty is at least the row's required_qty (passed in
    filters) -- the operator must not pick a lot that can't cover the line. required_qty is
    optional; when 0/absent the picker falls back to 'any positive usable qty'."""
    from medo_compliance.controller.inventory_status import usable_statuses, enforcement_mode

    filters = filters or {}
    item_code = filters.get("item_code")
    warehouse = filters.get("warehouse")
    required_qty = frappe.utils.flt(filters.get("required_qty"))
    if not item_code or not warehouse:
        return []

    statuses = usable_statuses(item_code)
    status_ph = ", ".join(["%(s" + str(i) + ")s" for i in range(len(statuses))])
    status_clause = f"sle.inventory_status in ({status_ph})"
    # Until enforcement is fully on, also include not-yet-classified legacy stock so the picker
    # doesn't go empty mid-migration. Quarantine/Blocked/Rejected are never included.
    if enforcement_mode() != "Enforce":
        status_clause = f"({status_clause} or sle.inventory_status is null or sle.inventory_status = '')"
    values = {
        "item_code": item_code, "warehouse": warehouse,
        "today": frappe.utils.nowdate(),
        "txt": "%" + (txt or "") + "%",
        "start": start or 0, "page_len": page_len or 20,
        "required_qty": required_qty,
    }
    for i, s in enumerate(statuses):
        values["s" + str(i)] = s

    return frappe.db.sql(
        f"""
        select b.name, b.expiry_date, round(sum(t.q), 3) as qty
        from `tabBatch` b
        join (
            select sle.batch_no as batch_no, sle.actual_qty as q
            from `tabStock Ledger Entry` sle
            where sle.warehouse = %(warehouse)s and sle.is_cancelled = 0
              and {status_clause}
              and sle.batch_no is not null and sle.batch_no != ''
            union all
            select sbe.batch_no as batch_no, sbe.qty as q
            from `tabStock Ledger Entry` sle
            join `tabSerial and Batch Entry` sbe on sbe.parent = sle.serial_and_batch_bundle
            where sle.warehouse = %(warehouse)s and sle.is_cancelled = 0
              and {status_clause}
              and (sle.batch_no is null or sle.batch_no = '')
        ) t on t.batch_no = b.name
        where b.item = %(item_code)s and b.disabled = 0
          and (b.expiry_date is null or b.expiry_date >= %(today)s)
          and b.name like %(txt)s
        group by b.name, b.expiry_date
        having sum(t.q) > 0.0001 and sum(t.q) >= %(required_qty)s - 0.0005
        order by b.expiry_date asc, b.name asc
        limit %(page_len)s offset %(start)s
        """,
        values,
    )


def get_wo_operations(work_order, bom_no=None):
    """Distinct operations (production stages) belonging to this Work Order, used to scope the
    intermediate-label Production Stage picker. Source order: the Job Cards created for the WO
    (the 'Operation' on each Job Card), then the WO's own operations table, then the BOM
    operations as a last resort. Only operations tied to THIS WO are ever returned."""
    seen, out = set(), []

    def add(rows):
        for op in rows:
            if op and op not in seen:
                seen.add(op)
                out.append(op)

    add(frappe.get_all("Job Card", filters={"work_order": work_order}, pluck="operation", order_by="creation"))
    if not out:
        add(frappe.get_all("Work Order Operation", filters={"parent": work_order}, pluck="operation", order_by="idx"))
    if not out and bom_no:
        add(frappe.get_all("BOM Operation", filters={"parent": bom_no}, pluck="operation", order_by="idx"))
    return out


@frappe.whitelist()
def get_wo_label_defaults(work_order):
    """Defaults for WO-Release label printing: the batch, item, the default container count
    (from the BOM), the per-bucket quantity (from the item master) and this WO's operations
    (production stages, for the intermediate-label picker)."""
    wo = frappe.db.get_value(
        "Work Order", work_order,
        ["custom_assigned_batch", "production_item", "item_name", "bom_no", "qty", "stock_uom"],
        as_dict=True,
    )
    if not wo:
        return {}
    containers = frappe.db.get_value("BOM", wo.bom_no, "custom_no_of_containers") if wo.bom_no else None
    item = frappe.db.get_value(
        "Item", wo.production_item,
        ["custom_qty_in_kg_per_bucket", "custom_no_of_tablets_per_bucket"], as_dict=True,
    ) or {}
    from medo_compliance.controller.dispensing import get_production_stages
    return {
        "batch": wo.custom_assigned_batch,
        "item_code": wo.production_item,
        "item_name": wo.item_name,
        "uom": wo.stock_uom,
        "default_containers": int(containers or 0) or 1,
        "qty_per_bucket_kg": item.get("custom_qty_in_kg_per_bucket"),
        "tablets_per_bucket": item.get("custom_no_of_tablets_per_bucket"),
        # Production Stage picker: the controlled Medo Settings vocabulary (not scoped to the
        # BOM/WO operations, which are being retired from this flow).
        "production_stages": get_production_stages(),
        "sample_default": 8,
    }


# The alternate (non stock) UOM the FAL tablet items carry is THO -- thousands of tablets --
# so a THO figure becomes a tablet count by x1000. Any other alternate UOM is not a piece
# count and is ignored here (the per-bucket ratio is used instead).
UOM_TABLETS_PER_UNIT = {"THO": 1000}


def get_wo_batch_totals(wo, kg_per_bucket=None, tablets_per_bucket=None, design_containers=None):
	"""Header totals for the FAL intermediate label -- the batch THIS Work Order makes.

	Same conversion the Work Order print format applies: WO qty x the item's alternate
	(non stock) UOM factor, e.g. 400 Kg x 0.75 = 300.00 THO = 300 000 tablets. The tablet
	count falls back to the per-bucket master ratio, and the whole thing to the BOM design
	(container count x per-bucket qty) only when the item carries no usable conversion --
	that design figure is master data on the BOM and does NOT track the WO quantity, which
	is why it used to print 540 kg on a 400 kg batch.
	"""
	qty = frappe.utils.flt(wo.qty)
	stock_uom = wo.stock_uom or ""
	factors = {
		r.uom: frappe.utils.flt(r.conversion_factor)
		for r in (frappe.get_doc("Item", wo.production_item).uoms or [])
	}

	if stock_uom.lower() == "kg":
		total_kg = qty
	elif factors.get("Kg"):
		total_kg = qty * factors["Kg"]
	elif design_containers and kg_per_bucket:
		total_kg = design_containers * frappe.utils.flt(kg_per_bucket)
	else:
		total_kg = None

	total_tablets = None
	for uom, tablets_per_unit in UOM_TABLETS_PER_UNIT.items():
		if uom != stock_uom and factors.get(uom):
			total_tablets = qty * factors[uom] * tablets_per_unit
			break
	if total_tablets is None:
		# No piece-count UOM on the item: derive from the bucket ratio (kg -> tablets).
		if total_kg and frappe.utils.flt(kg_per_bucket) and frappe.utils.flt(tablets_per_bucket):
			total_tablets = total_kg / frappe.utils.flt(kg_per_bucket) * frappe.utils.flt(tablets_per_bucket)
		elif design_containers and tablets_per_bucket:
			total_tablets = design_containers * frappe.utils.flt(tablets_per_bucket)

	return (
		int(round(total_tablets)) if total_tablets else None,
		frappe.utils.flt(total_kg, 3) or None,
	)


@frappe.whitelist()
def print_wo_labels(work_order, label_type, count, production_stage=None, reprint_reason=None):
    """Print a WO-Release label set (Intermediate / Shipping / Sample) through the audited Label
    Tracker. Count defaults to the BOM container count (8 for samples); the last label is the
    rest container (no quantity) for container labels. QR = batch. Returns the rendered HTML."""
    import frappe as _f
    from frappe import _
    from medo_compliance.controller.label_tracker import print_labels, get_label_print_html

    _f.only_for(["Manufacturing User", "Manufacturing Manager", "System Manager"])
    wo = _f.get_doc("Work Order", work_order)
    if not wo.get("custom_assigned_batch"):
        _f.throw(_("Work Order {0} has no batch yet — release it for production first.").format(work_order))

    defaults = get_wo_label_defaults(work_order)
    # Per-type per-container qty: shipping pails carry the tablet count (spec: "# of tablets",
    # last pail open), intermediate buckets the kg mass; QC sample containers carry no bucket
    # qty at all -- they are not buckets.
    if label_type == "Sample":
        qty_per = None
    elif label_type == "Shipping":
        qty_per = defaults.get("tablets_per_bucket") or defaults.get("qty_per_bucket_kg")
    else:
        qty_per = defaults.get("qty_per_bucket_kg") or defaults.get("tablets_per_bucket")
    count = int(count or 0) or 1
    # Samples are discrete containers (no rest); intermediate/shipping have a partial rest pail.
    mark_rest = 0 if label_type == "Sample" else 1

    # FAL intermediate-label master data (see the Work Orders minutes / label mockups):
    #   (Oud …)  -> Item.custom_internal_article_number (the previous/old article number)
    #   (+ N maanden) -> Item.custom_holding_time (holding time after dispensing, stored in days)
    #   header totals -> the WO batch, via the item's alternate-UOM conversion (see
    #                    get_wo_batch_totals) -- NOT the BOM container design
    kg_per_bucket = defaults.get("qty_per_bucket_kg")
    tablets_per_bucket = defaults.get("tablets_per_bucket")
    design_containers = int(defaults.get("default_containers") or 0)
    item_master = _f.db.get_value(
        "Item", wo.production_item,
        ["custom_internal_article_number", "custom_holding_time", "custom_storage_conditions"],
        as_dict=True,
    ) or {}
    holding_days = _f.utils.flt(item_master.get("custom_holding_time"))
    holding_months = int(round(holding_days / 30.0)) if holding_days else None
    total_tablets, total_kg = get_wo_batch_totals(
        wo, kg_per_bucket=kg_per_bucket, tablets_per_bucket=tablets_per_bucket,
        design_containers=design_containers,
    )

    # Per-stage label layout (Medo Settings > Production Stages; FAL minutes 2a/2b + feedback
    # #4): the printed stage text (Dutch), and whether the container line and its quantities
    # apply to the stage -- e.g. the blend (MENGSEL VOOR TABLETTEREN) prints no container line.
    stage_row = (_f.db.get_value(
        "Production Stage",
        {"parent": "Medo Settings", "parenttype": "Medo Settings", "stage_name": production_stage},
        ["label_text", "print_container_line", "print_container_qty"],
        as_dict=True,
    ) if production_stage else None) or {}

    snapshot = {
        "item_name": wo.item_name,
        "item_code": wo.production_item,
        "batch": wo.custom_assigned_batch,
        "work_order": wo.name,
        "manufacturing_date": str(wo.get("custom_manufacturing_date") or ""),
        "expiry_date": str(wo.get("custom_expiry_date") or ""),
        "tablets_per_bucket": tablets_per_bucket,
        "kg_per_bucket": kg_per_bucket,
        "old_article_number": item_master.get("custom_internal_article_number"),
        "holding_months": holding_months,
        "total_tablets": total_tablets,
        "total_kg": total_kg,
        "production_stage": production_stage,
        "stage_label": stage_row.get("label_text") or production_stage,
        "print_container_line": stage_row.get("print_container_line") if stage_row else None,
        "print_container_qty": stage_row.get("print_container_qty") if stage_row else None,
        # printed on the shipping label (spec mockup)
        "storage_conditions": item_master.get("custom_storage_conditions"),
        # shipping mockup order line ("rename Purchase Order to Sales Order" per the minutes)
        "sales_order": wo.get("sales_order"),
        # Shipping label prints the CUSTOMER's PO number from the Sales Order (FAL, 12-10-2026)
        "customer_po": frappe.db.get_value("Sales Order", wo.sales_order, "po_no") if wo.get("sales_order") else None,
    }
    res = print_labels(
        reference_doctype="Work Order",
        reference_name=wo.name,
        label_type=label_type,
        count=count,
        batch=wo.custom_assigned_batch,
        item_code=wo.production_item,
        work_order=wo.name,
        qty_per=qty_per,
        uom=defaults.get("uom"),
        mark_rest=mark_rest,
        production_stage=production_stage,
        reprint_reason=reprint_reason,
        data=snapshot,
    )
    return {"labels": res.get("labels"), "print_html": get_label_print_html(res.get("labels"))}


@frappe.whitelist()
def get_factorizing_items(bom_no):
    """Item codes in a BOM marked for factorizing (custom_factorizing = 1). Used by the
    Work Order form to keep non-factorizing required-item quantities read-only."""
    if not bom_no:
        return []
    return [
        r.item_code
        for r in frappe.get_all(
            "BOM Item",
            filters={"parent": bom_no, "custom_factorizing": 1},
            fields=["item_code"],
        )
    ]