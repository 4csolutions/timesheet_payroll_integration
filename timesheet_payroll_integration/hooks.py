app_name = "timesheet_payroll_integration"
app_title = "Timesheet Payroll Integration"
app_publisher = "Syed Mujeer Hashmi"
app_description = "Extends Frappe HR payroll processing and attendance based on timesheets"
app_email = "syedmujeerhashmi@example.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "timesheet_payroll_integration",
# 		"logo": "/assets/timesheet_payroll_integration/logo.png",
# 		"title": "Timesheet Payroll Integration",
# 		"route": "/timesheet_payroll_integration",
# 		"has_permission": "timesheet_payroll_integration.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/timesheet_payroll_integration/css/timesheet_payroll_integration.css"
# app_include_js = "/assets/timesheet_payroll_integration/js/timesheet_payroll_integration.js"

# include js, css files in header of web template
# web_include_css = "/assets/timesheet_payroll_integration/css/timesheet_payroll_integration.css"
# web_include_js = "/assets/timesheet_payroll_integration/js/timesheet_payroll_integration.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "timesheet_payroll_integration/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "timesheet_payroll_integration/public/icons.svg"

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

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "timesheet_payroll_integration.utils.jinja_methods",
# 	"filters": "timesheet_payroll_integration.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "timesheet_payroll_integration.install.before_install"
# after_install = "timesheet_payroll_integration.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "timesheet_payroll_integration.uninstall.before_uninstall"
# after_uninstall = "timesheet_payroll_integration.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "timesheet_payroll_integration.utils.before_app_install"
# after_app_install = "timesheet_payroll_integration.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "timesheet_payroll_integration.utils.before_app_uninstall"
# after_app_uninstall = "timesheet_payroll_integration.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "timesheet_payroll_integration.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "timesheet_payroll_integration.notifications.get_notification_config"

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

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"timesheet_payroll_integration.tasks.all"
# 	],
# 	"daily": [
# 		"timesheet_payroll_integration.tasks.daily"
# 	],
# 	"hourly": [
# 		"timesheet_payroll_integration.tasks.hourly"
# 	],
# 	"weekly": [
# 		"timesheet_payroll_integration.tasks.weekly"
# 	],
# 	"monthly": [
# 		"timesheet_payroll_integration.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "timesheet_payroll_integration.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "timesheet_payroll_integration.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "timesheet_payroll_integration.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "timesheet_payroll_integration.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["timesheet_payroll_integration.utils.before_request"]
# after_request = ["timesheet_payroll_integration.utils.after_request"]

# Job Events
# ----------
# before_job = ["timesheet_payroll_integration.utils.before_job"]
# after_job = ["timesheet_payroll_integration.utils.after_job"]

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
# 	"timesheet_payroll_integration.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

