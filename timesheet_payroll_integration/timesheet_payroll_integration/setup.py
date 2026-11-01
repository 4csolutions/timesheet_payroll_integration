import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def setup_app():
	create_timesheet_workflow()
	create_custom_page()
	create_timesheet_notification()
	create_custom_fields(get_custom_fields())

def create_timesheet_workflow():
	if frappe.db.exists("Workflow", "Timesheet Workflow"):
		return

	# Ensure Workflow States exist in the system
	states_to_create = ["Draft", "Pending Approval", "Approved", "Submitted", "Payroll Locked"]
	for s in states_to_create:
		if not frappe.db.exists("Workflow State", s):
			state_doc = frappe.new_doc("Workflow State")
			state_doc.workflow_state_name = s
			state_doc.insert(ignore_permissions=True)

	# Ensure Workflow Actions exist in the system
	actions_to_create = ["Submit for Approval", "Approve", "Reject", "Submit", "Lock Payroll", "Unlock Payroll"]
	for act in actions_to_create:
		if not frappe.db.exists("Workflow Action Master", act):
			act_doc = frappe.new_doc("Workflow Action Master")
			act_doc.workflow_action_name = act
			act_doc.insert(ignore_permissions=True)

	frappe.db.commit()

	approval_condition = (
		'frappe.session.user == "Administrator" or '
		'frappe.session.user == frappe.db.get_value("Employee", frappe.db.get_value("Employee", doc.employee, "reports_to"), "user_id") or '
		'frappe.db.get_value("Department Approver", {"parent": frappe.db.get_value("Employee", doc.employee, "department"), "approver": frappe.session.user}) or '
		'frappe.db.get_value("Has Role", {"parent": frappe.session.user, "role": ["in", ["HR Manager", "System Manager"]]})'
	)

	states = [
		{"state": "Draft", "doc_status": 0, "allow_edit": "Employee", "update_field": "status", "update_value": "Draft"},
		{"state": "Pending Approval", "doc_status": 0, "allow_edit": "Employee", "update_field": "status", "update_value": "Draft"},
		{"state": "Approved", "doc_status": 1, "allow_edit": "HR Manager", "update_field": "status", "update_value": "Submitted"},
		{"state": "Payroll Locked", "doc_status": 1, "allow_edit": "HR Manager", "update_field": "status", "update_value": "Payslip"}
	]

	transitions = [
		{"state": "Draft", "action": "Submit for Approval", "next_state": "Pending Approval", "allowed": "Employee"},
		{"state": "Pending Approval", "action": "Approve", "next_state": "Approved", "allowed": "Employee", "condition": approval_condition},
		{"state": "Pending Approval", "action": "Reject", "next_state": "Draft", "allowed": "Employee", "condition": approval_condition},
		{"state": "Approved", "action": "Lock Payroll", "next_state": "Payroll Locked", "allowed": "HR Manager"},
		{"state": "Payroll Locked", "action": "Unlock Payroll", "next_state": "Approved", "allowed": "HR Manager"}
	]

	workflow = frappe.new_doc("Workflow")
	workflow.workflow_name = "Timesheet Workflow"
	workflow.document_type = "Timesheet"
	workflow.is_active = 1
	workflow.override_status = 1
	workflow.workflow_state_field = "workflow_state"
	workflow.set("states", states)
	workflow.set("transitions", transitions)
	workflow.insert(ignore_permissions=True)
	frappe.db.commit()

def create_timesheet_notification():
	notif_name = "Timesheet Approval Notification"
	
	subject = "Timesheet Pending Approval: {{ doc.employee_name or doc.employee }} ({{ doc.name }})"
	message = """<p>Dear Approver,</p>

<p>A Timesheet <b><a href="{{ frappe.utils.get_url() }}/app/timesheet/{{ doc.name }}">{{ doc.name }}</a></b> has been submitted by <b>{{ doc.employee_name }}</b> ({{ doc.employee }}) for your review and approval.</p>

<table class="table table-bordered" style="width: 100%; max-width: 500px; border-collapse: collapse; margin: 15px 0;">
    <tr style="border-bottom: 1px solid #ddd;">
        <td style="padding: 8px;"><b>Employee:</b></td>
        <td style="padding: 8px;">{{ doc.employee_name }} ({{ doc.employee }})</td>
    </tr>
    <tr style="border-bottom: 1px solid #ddd;">
        <td style="padding: 8px;"><b>Period:</b></td>
        <td style="padding: 8px;">{{ doc.start_date }} to {{ doc.end_date }}</td>
    </tr>
    <tr style="border-bottom: 1px solid #ddd;">
        <td style="padding: 8px;"><b>Total Hours:</b></td>
        <td style="padding: 8px;"><b>{{ doc.total_hours }} hrs</b></td>
    </tr>
    <tr style="border-bottom: 1px solid #ddd;">
        <td style="padding: 8px;"><b>Workflow State:</b></td>
        <td style="padding: 8px;"><span style="color: #d97706; font-weight: bold;">{{ doc.workflow_state }}</span></td>
    </tr>
</table>

<p style="margin-top: 20px;">
    <a href="{{ frappe.utils.get_url() }}/app/timesheet/{{ doc.name }}" style="background-color: #2563eb; color: #ffffff; padding: 10px 18px; text-decoration: none; border-radius: 4px; display: inline-block; font-weight: bold; margin-right: 10px;">
        Review Timesheet
    </a>
    <a href="{{ frappe.utils.get_url() }}/app/timesheet-entry" style="background-color: #4b5563; color: #ffffff; padding: 10px 18px; text-decoration: none; border-radius: 4px; display: inline-block; font-weight: bold;">
        Approval Dashboard
    </a>
</p>
<p style="color: #888; font-size: 12px; margin-top: 20px;">
    This is an automated notification sent via Frappe Notification.
</p>"""

	if frappe.db.exists("Notification", notif_name):
		doc = frappe.get_doc("Notification", notif_name)
	else:
		doc = frappe.new_doc("Notification")
		doc.name = notif_name

	doc.enabled = 1
	doc.channel = "Email"
	doc.document_type = "Timesheet"
	doc.event = "Value Change"
	doc.value_changed = "workflow_state"
	doc.condition = 'doc.workflow_state == "Pending Approval"'
	doc.subject = subject
	doc.message = message

	doc.set("recipients", [
		{
			"receiver_by_document_field": "reports_to_user"
		},
		{
			"receiver_by_role": "HR Manager",
			"condition": "not doc.reports_to_user"
		}
	])
	doc.save(ignore_permissions=True)
	frappe.db.commit()

def create_custom_page():
	if frappe.db.exists("Page", "timesheet-entry"):
		return
	
	doc = frappe.get_doc({
		"doctype": "Page",
		"name": "timesheet-entry",
		"page_name": "timesheet-entry",
		"title": "Timesheet Entry",
		"module": "Timesheet Payroll Integration",
		"standard": "Yes",
		"roles": [
			{"role": "Employee"},
			{"role": "HR User"},
			{"role": "HR Manager"}
		]
	})
	doc.insert()
	frappe.db.commit()

def get_custom_fields():
	return {
		"HR Settings": [
			{
				"fieldname": "timesheet_past_month_section",
				"label": "Timesheet Settings",
				"fieldtype": "Section Break",
				"insert_after": "allow_geolocation_tracking"
			},
			{
				"fieldname": "allow_previous_months_timesheet",
				"label": "Allow Timesheet Entry for Previous Months",
				"fieldtype": "Check",
				"default": "0",
				"description": "If enabled, employees can log and edit timesheets for dates prior to the current month without manager role.",
				"insert_after": "timesheet_past_month_section"
			},
			{
				"fieldname": "previous_month_grace_period_days",
				"label": "Previous Month Grace Period (Days)",
				"fieldtype": "Int",
				"default": "0",
				"description": "Number of days into the current month during which employees are still allowed to fill previous month's timesheet (e.g. 5 means allowed until 5th of current month). Set 0 to disable grace period.",
				"depends_on": "eval:!doc.allow_previous_months_timesheet",
				"insert_after": "allow_previous_months_timesheet"
			}
		],
		"Timesheet": [
			{
				"fieldname": "reports_to_user",
				"label": "Approver / Reports To",
				"fieldtype": "Link",
				"options": "Employee",
				"fetch_from": "employee.reports_to",
				"read_only": 1,
				"insert_after": "employee_name"
			}
		],
		"Payroll Settings": [
			{
				"fieldname": "minimum_hours_per_day",
				"label": "Minimum Hours Per Day",
				"fieldtype": "Float",
				"default": "8.0",
				"insert_after": "max_working_hours_against_timesheet"
			},
			{
				"fieldname": "min_hours_for_full_day",
				"label": "Min Hours for Full Day",
				"fieldtype": "Float",
				"default": "8.0",
				"insert_after": "minimum_hours_per_day"
			},
			{
				"fieldname": "min_hours_for_half_day",
				"label": "Min Hours for Half Day",
				"fieldtype": "Float",
				"default": "4.0",
				"insert_after": "min_hours_for_full_day"
			},
			{
				"fieldname": "allow_attendance_from_timesheets",
				"label": "Allow Attendance Generation from Timesheets",
				"fieldtype": "Check",
				"default": "0",
				"insert_after": "min_hours_for_half_day"
			},
			{
				"fieldname": "auto_submit_attendance",
				"label": "Auto Submit Attendance",
				"fieldtype": "Check",
				"default": "0",
				"insert_after": "allow_attendance_from_timesheets"
			},
			{
				"fieldname": "validate_timesheets_during_payroll",
				"label": "Validate Timesheets During Payroll",
				"fieldtype": "Check",
				"default": "0",
				"insert_after": "auto_submit_attendance"
			},
			{
				"fieldname": "overwrite_existing_attendance",
				"label": "Allow Overwriting Existing Attendance",
				"fieldtype": "Check",
				"default": "0",
				"insert_after": "validate_timesheets_during_payroll"
			},
			{
				"fieldname": "internal_default_project",
				"label": "Internal Default Project",
				"fieldtype": "Link",
				"options": "Project",
				"insert_after": "overwrite_existing_attendance"
			},
			{
				"fieldname": "internal_default_cost_center",
				"label": "Internal Default Cost Center",
				"fieldtype": "Link",
				"options": "Cost Center",
				"insert_after": "internal_default_project"
			}
		],
		"Payroll Entry": [
			{
				"fieldname": "validate_timesheet",
				"label": "Validate Timesheets",
				"fieldtype": "Check",
				"default": "0",
				"insert_after": "validate_attendance"
			},
			{
				"fieldname": "timesheet_detail_html",
				"label": "Timesheet Detail HTML",
				"fieldtype": "HTML",
				"insert_after": "attendance_detail_html"
			}
		],
		"Activity Type": [
			{
				"fieldname": "overtime_type",
				"label": "Overtime Type",
				"fieldtype": "Link",
				"options": "Overtime Type",
				"insert_after": "billing_rate"
			}
		],

		"Attendance": [
			{
				"fieldname": "attendance_source",
				"label": "Attendance Source",
				"fieldtype": "Select",
				"options": "\nBiometric\nManual\nTimesheet\nLeave",
				"insert_after": "attendance_request"
			}
		]
	}
