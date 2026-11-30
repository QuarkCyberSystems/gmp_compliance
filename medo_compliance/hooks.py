app_name = "medo_compliance"
app_title = "Medo Compliance"
app_publisher = "Quark Cyber Systems FZC"
app_description = "Medo Compliance"
app_email = "support@quarkcs.com"
app_license = "mit"
required_apps = ["erpnext"]

# Desk navigation (v16): own tile on the Apps screen, landing on the GMP Compliance workspace.
# The tile's rail is the Dock record in dock/medo_compliance/, which opens the
# "GMP Compliance" Sidebar (medo_compliance/sidebar/gmp_compliance/).
app_logo_url = "/assets/medo_compliance/images/gmp-compliance-logo.svg"
app_home = "/desk/gmp-compliance"

add_to_apps_screen = [
	{
		"name": app_name,
		"logo": app_logo_url,
		"title": "GMP Compliance",
		"route": app_home,
		"has_permission": "erpnext.check_app_permission",
		"sequence_id": 2,
	}
]

# Module icons used by the dock entry and sidebar header (icon-gmp-shield-soft / -duotone).
app_include_icons = ["/assets/medo_compliance/icons/gmp-icons.svg"]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/medo_compliance/css/medo_compliance.css"
# app_include_js = "/assets/medo_compliance/js/medo_compliance.js"
# Weighing console (moved here from the retired medochemie app, 11-2026).
app_include_js = "/assets/medo_compliance/js/weighing_station.js"

# include js, css files in header of web template
# web_include_css = "/assets/medo_compliance/css/medo_compliance.css"
# web_include_js = "/assets/medo_compliance/js/medo_compliance.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "medo_compliance/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {"Item": "public/item.js",
              "BOM": "public/bom.js",
              "Manufacturer": "public/manufacturer.js",
              "Batch": "public/batch.js",
              "Purchase Order": "public/purchase_order.js",
              "Manufacturer Chain": "public/manufacturer_chain.js",
              "Supplier Status": "public/supplier_specific_item.js",
              "Stock Entry": "public/stock_entry.js",
              "Supplier": "public/supplier.js",
              "Work Order": "public/work_order.js",
              "Purchase Receipt": "public/purchase_receipt.js",
              "Material Request": "public/material_request.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
doctype_list_js = {"Batch": "public/batch_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "medo_compliance/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"medo_compliance.controller.print_helpers.qr_data_url",
		# Per-Work-Order weighing/dispensing report data, rendered by the "Weighing Report" Print Format.
		"medo_compliance.controller.weighing_report.get_weighing_report",
	]
}

# Installation
# ------------

# before_install = "medo_compliance.install.before_install"
after_sync = "medo_compliance.install.after_sync"
after_migrate = "medo_compliance.install.ensure_workflow_masters"

# Uninstallation
# ------------

# before_uninstall = "medo_compliance.uninstall.before_uninstall"
# after_uninstall = "medo_compliance.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "medo_compliance.utils.before_app_install"
# after_app_install = "medo_compliance.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "medo_compliance.utils.before_app_uninstall"
# after_app_uninstall = "medo_compliance.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "medo_compliance.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
	"Item": "medo_compliance.override_files.item.CustomItem",
	"Work Order": "medo_compliance.override_files.work_order.CustomWorkOrder",
	# Enforce Released/Conditional-Released + FEFO batch selection after ERPNext's status-blind auto-pick.
	"Pick List": "medo_compliance.controller.pick_list.MedoPickList",
	# Allow consuming against draft (un-submitted) BOMs by relaxing validate_bom.
	"Stock Entry": "medo_compliance.override_files.stock_entry.CustomStockEntry",
	# Equivalent-qty virtual field (batch qty in the item's alternate UOM).
	"Batch": "medo_compliance.override_files.batch.CustomBatch",
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Purchase Order": {
		"validate": [
			"medo_compliance.controller.purchase_order.set_approval_fields",
			"medo_compliance.controller.purchase_order.check_psi",
		],
	},
	"Supplier Status": {
		"validate": ["medo_compliance.controller.supplier_specific_item.set_valid_to", "medo_compliance.controller.supplier_specific_item.man_fields_alert", "medo_compliance.controller.supplier_specific_item.update_item_enable"],
		"onload": "medo_compliance.controller.supplier_specific_item.address_and_contact"
	},
	"Item": {
		"validate": [
			"medo_compliance.controller.item.batch_series",
			"medo_compliance.controller.item.set_is_gmp_flag",
		],
		"on_update": "medo_compliance.controller.item.sync_ssl_item_fields",
	},
	"Batch": {
		"after_insert": ["medo_compliance.controller.batch.set_lot_number", "medo_compliance.controller.batch.set_customer_name"],
		# Dates change only via Inventory Status Change once the batch exists.
		"validate": [
			"medo_compliance.controller.batch.guard_batch_dates",
			"medo_compliance.controller.batch.set_equivalent_uom",
		],
	},
	"Pick List": {
		"before_validate": "medo_compliance.controller.pick_list.apply_warehouse_exclusions"
		# Released+FEFO batch selection is enforced in MedoPickList.set_item_locations (override_doctype_class),
		# which runs AFTER ERPNext's auto-pick — a validate hook ran before it and was overwritten.
	},
	"Purchase Receipt": {
		"validate": [
			"medo_compliance.controller.purchase_receipt.validate_dataloggers",
			"medo_compliance.controller.inventory_status.default_purchase_receipt_status",
			"medo_compliance.controller.inventory_status.enforce_system_statuses",
			"medo_compliance.controller.inventory_status.guard_stock_doc",
			"medo_compliance.controller.inventory_status.guard_status_integrity",
		],
		"before_submit": [
			# Backfill first so batch_no is present on the row before containers/labels read it.
			"medo_compliance.controller.purchase_receipt.backfill_batch_no_from_bundle",
			"medo_compliance.controller.purchase_receipt.populate_received_containers",
			"medo_compliance.controller.purchase_receipt.update_psi_bath_count",
		],
		# Cancel the received-container label sets with the receipt, so stale labels can't
		# be scanned at dispensing. (BSB-wipe retired: status lives in the stock ledger.)
		"on_cancel": "medo_compliance.controller.purchase_receipt.cancel_container_labels",
		# v16 creates auto-numbered batches during on_submit, after the before_submit hooks.
		"on_submit": "medo_compliance.controller.purchase_receipt.sync_batches_after_submit",
	},
	"Manufacturer":{
		"onload": "medo_compliance.controller.manufacturer.address_and_contact",
		"validate": "medo_compliance.controller.manufacturer.validate",
		"on_update": [
			"medo_compliance.controller.manufacturer.sync_ssl_fields",
			"medo_compliance.controller.manufacturer.sync_manufacturer_chain_fields"
		]
	},
	"Stock Entry":{
		"validate": [
			"medo_compliance.controller.stock_entry.set_batch_from_wo",
			"medo_compliance.controller.inventory_status.default_stock_entry_status",
			# Statuses are system-decided on every stock document (FAL 24-09 #4/#15).
			"medo_compliance.controller.inventory_status.enforce_system_statuses",
			"medo_compliance.controller.inventory_status.guard_stock_doc",
			"medo_compliance.controller.inventory_status.guard_status_integrity",
			"medo_compliance.controller.inventory_status.guard_manufacturing_consumption_status",
		],
		# Move ①: reserve freshly-staged Pick-List material against its Work Order, so the queue's
		# SRE-backed "Ready to Dispense" is granted only to stock actually reserved for the WO.
		"on_submit": "medo_compliance.controller.dispensing.reserve_staging_on_pick_transfer",
		# Reversing that stage (cancel) draws the staging reservation back down, so it never dangles.
		"on_cancel": "medo_compliance.controller.dispensing.release_staging_on_pick_cancel",
		# before_submit/before_cancel BSB decrement/increment retired: Manufacture
		# consumption carries inventory_status=Released on its line, so the stock ledger
		# tracks the status drawdown natively (and reverses on cancel).
	},
	"Delivery Note":{
		"validate": [
			"medo_compliance.controller.inventory_status.enforce_system_statuses",
			"medo_compliance.controller.inventory_status.guard_stock_doc",
			"medo_compliance.controller.inventory_status.guard_status_integrity",
			# R&D material must never reach a customer -- block it on the shipment itself.
			"medo_compliance.controller.inventory_status.guard_rnd_shipment",
		]
	},
	# Same R&D block on the sales documents, so it is caught at order/invoice time too (not only at
	# the delivery). Safety segregation rule per the Items workshop.
	"Sales Order":{
		"validate": "medo_compliance.controller.inventory_status.guard_rnd_shipment"
	},
	"Sales Invoice":{
		"validate": [
			"medo_compliance.controller.inventory_status.guard_rnd_shipment",
			# only when the invoice updates stock
			"medo_compliance.controller.inventory_status.enforce_system_statuses",
			"medo_compliance.controller.inventory_status.guard_status_integrity",
		]
	},
	"Purchase Invoice":{
		"validate": ["medo_compliance.controller.inventory_status.enforce_system_statuses", "medo_compliance.controller.inventory_status.guard_status_integrity"]
	},
	"Stock Reconciliation":{
		"validate": "medo_compliance.controller.inventory_status.enforce_system_statuses"
	},
	"BOM":{
		"after_insert": "medo_compliance.controller.bom.set_bom_version",
		"before_save": [
			"medo_compliance.controller.bom.prevent_edit_if_released",
			"medo_compliance.controller.bom.stamp_workflow_signatures"
		],
		"validate": [
			"medo_compliance.controller.bom.validate_bom_uniqueness",
			"medo_compliance.controller.bom.enforce_single_default_bom",
			"medo_compliance.controller.bom.validate_factorizing_rows"
		]
	}
       
}

# Scheduled Tasks
# ---------------

scheduler_events = {
# 	"all": [
# 		"medo_compliance.tasks.all"
# 	],
	"daily": [
		"medo_compliance.controller.manufacturer.send_manufacturer_document_notifications",
		"medo_compliance.controller.manufacturer.send_manufacturer_reduced_testing_evaluation_date_notifications",
		"medo_compliance.controller.batch.batch_status_change",
		"medo_compliance.controller.batch.doc_active_and_deactive",
		"medo_compliance.controller.supplier_specific_item.status_expired",
		"medo_compliance.controller.item.min_qty_notification"
	],
	"hourly": [
		"medo_compliance.controller.bom.deactivate_bom"
	],
	"monthly": [
		"medo_compliance.controller.supplier_specific_item.reset_batch_counters"
	],
# 	"weekly": [
# 		"medo_compliance.tasks.weekly"
# 	],
# 	"monthly": [
# 		"medo_compliance.tasks.monthly"
# 	],
}

fixtures = [
	{
		"dt": "Custom Field", "filters": [
			[
				"name", "in", [
					'Item-custom_specification',
					'Item-custom_max_wo_qty',
					'Item-custom_holding_time',
					'Item-custom_storage_location',
					'Item-custom_shelf_life_in_months',
					'Item-custom_min_wo_qty',
					'BOM-custom_remarks',
					'BOM-custom_section_break_rfeiq',
					'BOM-custom_change_number',
					'BOM Item-custom_sequence_no',
					'BOM Item-custom_factorizing',
					'BOM Item-custom_volume_to_mass',
	 				'BOM Item-custom_dispensing_toleranc',
					'BOM Item-custom_remarks',
					'BOM-custom_category',
					'Work Order-custom_vendorcustomer_lot_number',
					'Batch-custom_retesting_date',
					'Batch-custom_manuf_date',
					'Batch-custom_qc_samples_qty',
					'Batch-custom_producedreceived_qty',
					'Batch-custom_customer_name',
					'Batch-custom_actual_qty',
					'Batch-custom_customer_country',
					'Batch-custom_customer_number',
					'Work Order-custom_uom',
					'Batch-custom_section_break_evgxd',
					'Batch-custom_remark',
					'Item Group-custom__numbering_prefix',
					# 'Manufacturer-custom_batch_counter',
					# 'Manufacturer-custom_attach_document',
					# 'Manufacturer-custom_document',
					# 'Manufacturer-custom_current_cepdmf',
					# 'Manufacturer-custom_next_reduced_testing_evaluation_date',
					# 'Manufacturer-custom_valid_to_date_of_certification',
					# 'Manufacturer-custom_next_approval_date',
					# 'Manufacturer-custom_manufacturer_approval_date',
					# 'Manufacturer-custom_expiry_date_of_technical_agreement',
					# 'Manufacturer-custom_start_date_of_technical_agreement',
					# 'Manufacturer-custom_reduced_testing_evaluation_date',
					# 'Manufacturer-custom_reduced_testing_applied',
					# 'Manufacturer-custom_next_audit_date',
					# 'Manufacturer-custom_quality_status',
					# 'Manufacturer-custom_last_audit_date',
					# 'Manufacturer-custom_column_break_2prnq',
					# 'Manufacturer Chain-custom_activity',
					# 'Manufacturer Chain-custom_material_name',
					# 'Manufacturer Chain-custom_country',
					# 'Manufacturer Chain-custom_order',
					'Item Group-custom_batch_numbering_series',
					'Item Group-custom__numbering_prefix',
					'Batch-custom_item_group',
					'Batch-custom_uom',
					'Batch-custom_self_life',
					'Batch-custom_equivalent_qty',
					'Batch-custom_equivalent_uom',
					'Batch-custom_equivalent_factor',
					'Purchase Order Item-custom_supplier_status',
					'Purchase Receipt Item-custom_supplier_status',
					'BOM-custom_approved_user',
					'BOM-custom_approved_datetime',
					'Purchase Order Item-custom_manufacturer_name',
					'Purchase Receipt Item-custom_manufacturer_name',
					'Purchase Order Item-custom_supplier_status_status',
					'Purchase Receipt Item-custom_supplier_status_status',
					'Purchase Order Item-custom_supplier_article_name',
					'Purchase Receipt Item-custom_supplier_article_name',
					'Item-custom_is_manufactured',
					'Item Supplier-custom_supplier_name',
					'Quality Inspection-custom_schouwen_remarks',
					'Department-custom_purchase_approvers',
					'Purchase Order-custom_department',
					'Purchase Order-custom_all_raw_materials',
					'Material Request-custom_department',
					'Purchase Receipt-custom_received_containers_section',
					'Purchase Receipt-custom_received_containers',
					'Stock Entry-custom_add_by_batch',
				]
			]
		],
	},
	{
		"dt": "Property Setter", "filters": [
			[
				"name", "in", [
					'Item-main-field_order',
					'Item-warranty_period-hidden',
					'Item-valuation_method-hidden',
					'Item-end_of_life-default',
					'Item-shelf_life_in_days-hidden',
					'Item-over_billing_allowance-hidden',
					'Item-over_delivery_receipt_allowance-hidden',
					'Item-is_fixed_asset-hidden',
					'Item-valuation_rate-hidden',
					'Item-allow_alternative_item-hidden',
					'Supplier-main-field_order',
					'Supplier-naming_series-hidden',
					'Supplier-naming_series-reqd',
					'BOM-main-field_order',
					'BOM-project-hidden',
					'BOM-set_rate_of_sub_assembly_item_based_on_bom-hidden',
					'BOM-allow_alternative_item-hidden',
					# New BOMs default to non-default; single-default is enforced at
					# release by controller.bom.enforce_single_default_bom.
					'BOM-is_default-default',
					'Work Order-main-field_order',
					'Work Order-project-hidden',
					'Work Order-allow_alternative_item-hidden',
					'Work Order Item-amount-hidden',
					'Work Order Item-rate-hidden',
					'Work Order Item-include_item_in_manufacturing-hidden',
					'Work Order Item-allow_alternative_item-hidden',
					'Work Order Item-main-field_order',
					'Work Order Item-description-hidden',
					'Work Order Operation-time_in_mins-label',
					'Batch-main-field_order',
					'Batch-main-quick_entry',
					'Stock Entry-additional_costs_section-hidden',
					'Stock Entry-accounting_dimensions_section-hidden',
						'Item-create_new_batch-read_only',
					'Item-batch_number_series-read_only',
					'Item-has_expiry_date-read_only',
					'Item-sample_quantity-read_only',
					'Item-has_serial_no-read_only',
					'Item-serial_no_series-read_only',
					'Item-default_material_request_type-options',
					'Item-safety_stock-depends_on',
					'Item-inspection_required_before_purchase-depends_on',
					'Item-inspection_required_before_delivery-depends_on',
					'Item-quality_tab-depends_on',
					'Item-manufacturing-depends_on',
					'Purchase Order-company-default',
					'Purchase Order-apply_tds-hidden',
					'Purchase Order-accounting_dimensions_section-hidden',
					'Purchase Order Item-rate-label',
					'Purchase Order Item-amount-label',
					'Material Request Item-rate-label',
					'Material Request Item-amount-label',
					'Item-main-search_fields',
					'Purchase Order Item-manufacturer_part_no-label',
					'Purchase Order Item-manufacturer_part_no-read_only_depends_on',
					'Purchase Receipt Item-manufacturer_part_no-label',
					'Purchase Receipt Item-manufacturer_part_no-read_only_depends_on',
					'Purchase Order Item-item_name-in_list_view',
					'Purchase Receipt Item-item_name-in_list_view',
					'Purchase Order Item-manufacturer-in_list_view',
					'Purchase Order Item-manufacturer-fetch_from',
					'Purchase Receipt Item-manufacturer-in_list_view',
					'Purchase Receipt Item-manufacturer-fetch_from',
					# adds "Work Order" to Stock Reservation Entry voucher_type so the dispensing
					# flow can reserve material in the weighing room against a Work Order.
					'Stock Reservation Entry-voucher_type-options',
					# FAL #15: on a transfer the target status always equals the source status.
					'Stock Entry Detail-to_inventory_status-read_only_depends_on',
					# Pick-list staging transfers carry the Work Order: show the field when set.
					'Stock Entry-work_order-depends_on',
					# Batch dates are read-only once saved (changed via Inventory Status Change).
					'Batch-manufacturing_date-read_only_depends_on',
					'Batch-expiry_date-read_only_depends_on',
					'Batch-custom_retesting_date-read_only_depends_on',
				]
			]
		],
	},
	{
		"dt": "Notification", "filters": [
			[
				"name", "in", [
					'Reduced Testing Evaluation Date Alert - {{doc.supplier_name}}',
					'Retesting Date Expires Alert',
					'Expiry Date Expires Alert',
					'BOM Creation Alert - {{doc.name}}',
					'Pending QP Review - {{doc.name}}',
					'Bom Released- {{doc.name}}',
					'Bom Rejected- {{doc.name}}',
					'Bom Inactive- {{doc.name}}',
					'Party Specific Item Alert- {{doc.name}}',
					'Party Specific Item - Written Confirmation Alert- {{doc.name}}',
					'Party Specific Item - Valid to Date of Certification Alert- {{doc.name}}'
				]
			]
		],
	},
 	{
		"dt": "Workflow", "filters": [
			[
				"name", "in", [
					'BOM',
					'WORK ORDER',
					'Supplier Status',
					'Purchase Order Approval'
				]
			]
		],
	},
	{
		"dt": "Role", "filters": [
			[
				"name", "in", [
					'Manufacturer',
					'Department Purchase Approver',
					'Purchasing Manager',
					'Logistics',
					'QC',
					'QP'
				]
			]
		],
	},
	{
		"dt": "Inventory Status Transition Rule"
	},
	# Item Family master data (moved here from the retired medochemie app).
	{
		"dt": "Item Family"
	},
	{
		"dt": "Workflow State", "filters": [
			[
				"name", "in", [
					'Pending Department Approval',
					'Pending Logistics Approval',
					'Pending Purchasing Manager Approval',
					'Pending Final Approval'
				]
			]
		],
	},
	{
		"dt": "Document Naming Rule", "filters": [
			[
				"document_type", "in", [
					'Supplier Status',
					'Manufacturer',
					'Manufacturer Chain'
				]
			]
		],
	},
	# {
	# 	"dt": "Supplier Group", "filters": [
	# 		[
	# 			"name", "in", [
	# 				'API',
	# 			]
	# 		]
	# 	],
	# },
]

# Testing
# -------

# before_tests = "medo_compliance.install.before_tests"

# Overriding Methods
# ------------------------------

override_whitelisted_methods = {
	# The weighing console lived in the retired 'medochemie' app until 11-2026. Its old method
	# paths keep resolving (cached browser tabs, Client Scripts, any external caller).
	"medochemie.weighing_module.api.complete_weighing": "medo_compliance.weighing_module.api.complete_weighing",
	"medochemie.weighing_module.api.custom_get_bom": "medo_compliance.weighing_module.api.custom_get_bom",
	"medochemie.weighing_module.api.custom_get_item": "medo_compliance.weighing_module.api.custom_get_item",
	"medochemie.weighing_module.api.execute_employee_peer_user": "medo_compliance.weighing_module.api.execute_employee_peer_user",
	"medochemie.weighing_module.api.get": "medo_compliance.weighing_module.api.get",
	"medochemie.weighing_module.api.get_batches_by_item": "medo_compliance.weighing_module.api.get_batches_by_item",
	"medochemie.weighing_module.api.get_batch_suggestions": "medo_compliance.weighing_module.api.get_batch_suggestions",
	"medochemie.weighing_module.api.get_narcotic_approver_users": "medo_compliance.weighing_module.api.get_narcotic_approver_users",
	"medochemie.weighing_module.api.get_weighing_items": "medo_compliance.weighing_module.api.get_weighing_items",
	"medochemie.weighing_module.api.get_weighing_operations": "medo_compliance.weighing_module.api.get_weighing_operations",
	"medochemie.weighing_module.api.get_weighing_scales": "medo_compliance.weighing_module.api.get_weighing_scales",
	"medochemie.weighing_module.api.print_weighing_label": "medo_compliance.weighing_module.api.print_weighing_label",
	"medochemie.weighing_module.api.print_wo_weighing_labels": "medo_compliance.weighing_module.api.print_wo_weighing_labels",
	"medochemie.weighing_module.api.record_narcotic_signature": "medo_compliance.weighing_module.api.record_narcotic_signature",
	"medochemie.weighing_module.api.save_weighed_item": "medo_compliance.weighing_module.api.save_weighed_item",
	"medochemie.weighing_module.api.save_weighted_items": "medo_compliance.weighing_module.api.save_weighted_items",
	"medochemie.weighing_module.api.test": "medo_compliance.weighing_module.api.test",
	"medochemie.weighing_module.api.validate_batch": "medo_compliance.weighing_module.api.validate_batch",
	# BOMs in this site stay at docstatus 0 (workflow-driven); use a version of
	# get_item_details that finds the default BOM by is_active instead of docstatus.
	"erpnext.manufacturing.doctype.work_order.work_order.get_item_details": "medo_compliance.override_files.work_order.get_item_details",
	# Dispensing move ①: a Work Order Pick List's Stock Entry transfers materials to the
	# Staging warehouse (plain Material Transfer), not 'for Manufacture' -> WIP.
	"erpnext.stock.doctype.pick_list.pick_list.create_stock_entry": "medo_compliance.controller.pick_list.create_stock_entry",
}

#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "medo_compliance.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "medo_compliance.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["medo_compliance.utils.before_request"]
# after_request = ["medo_compliance.utils.after_request"]

# Job Events
# ----------
# before_job = ["medo_compliance.utils.before_job"]
# after_job = ["medo_compliance.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"medo_compliance.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

