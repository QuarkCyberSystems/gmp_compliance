app_name = "medo_compliance"
app_title = "Medo Compliance"
app_publisher = "Quark Cyber Systems FZC"
app_description = "Medo Compliance"
app_email = "support@quarkcs.com"
app_license = "mit"
# required_apps = []

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/medo_compliance/css/medo_compliance.css"
# app_include_js = "/assets/medo_compliance/js/medo_compliance.js"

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
              "Purchase Receipt": "public/purchase_receipt.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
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
# jinja = {
# 	"methods": "medo_compliance.utils.jinja_methods",
# 	"filters": "medo_compliance.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "medo_compliance.install.before_install"
# after_install = "medo_compliance.install.after_install"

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
	"Work Order": "medo_compliance.override_files.work_order.CustomWorkOrder"
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Purchase Order": {
		"validate": "medo_compliance.controller.purchase_order.check_psi",
	},
	"Supplier Status": {
		"validate": ["medo_compliance.controller.supplier_specific_item.man_fields_alert", "medo_compliance.controller.supplier_specific_item.update_item_enable"],
		"onload": "medo_compliance.controller.supplier_specific_item.address_and_contact"
	},
	"Item": {
		"validate": "medo_compliance.controller.item.bacth_series",
	},
	"Batch": {
		"after_insert": ["medo_compliance.controller.batch.set_lot_number", "medo_compliance.controller.batch.set_customer_name"]
	},
	"Pick List": {
		"validate": "medo_compliance.controller.pick_list.fetch_batch_fefo"
	},
	"Purchase Receipt": {
		"before_submit": "medo_compliance.controller.purchase_receipt.update_psi_bath_count",
		"before_cancel": "medo_compliance.controller.purchase_receipt.reduce_batch_status_balance_qty_during_cancel"
	},
	"Manufacturer":{
		"onload": "medo_compliance.controller.manufacturer.address_and_contact"
	},
	"Stock Entry":{
		"validate": "medo_compliance.controller.stock_entry.set_bacth_from_wo",
		"before_submit": "medo_compliance.controller.stock_entry.reduce_batch_status_balance_qty",
		"before_cancel": "medo_compliance.controller.stock_entry.increse_stock_during_cancel"
	},
	"BOM":{
		"after_insert": "medo_compliance.controller.bom.set_bom_version"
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
		"medo_compliance.controller.item.min_qty_notofication"
	],
	"hourly": [
		"medo_compliance.controller.bom.deactivte_bom"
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
					'Batch-custom_status',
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
					'WORK ORDER'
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

