app_name = "timesheet_payroll_integration"
app_title = "Timesheet Payroll Integration"
app_publisher = "Syed Mujeer Hashmi"
app_description = "Extends Frappe HR payroll processing and attendance based on timesheets"
app_email = "syedmujeerhashmi@example.com"
app_license = "mit"

# Document Events
# ---------------
doc_events = {
	"Timesheet": {
		"validate": "timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet.validate_timesheet",
		"on_update": "timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet.on_timesheet_update",
		"on_submit": "timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet.on_timesheet_submit",
		"on_cancel": "timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet.on_timesheet_cancel"
	}
}

# Scheduled Tasks
# ---------------
scheduler_events = {
	"weekly": [
		"timesheet_payroll_integration.timesheet_payroll_integration.tasks.send_weekly_timesheet_reminders"
	]
}

# DocType Class Overrides
# -----------------------
override_doctype_class = {
	"Payroll Entry": "timesheet_payroll_integration.timesheet_payroll_integration.overrides.payroll_entry.CustomPayrollEntry"
}

# Doctype JS
# ----------
doctype_js = {
	"Payroll Entry": "public/js/payroll_entry.js"
}

# App Lifecycle Hooks
# -------------------
after_install = "timesheet_payroll_integration.timesheet_payroll_integration.setup.setup_app"
after_migrate = "timesheet_payroll_integration.timesheet_payroll_integration.setup.setup_app"
