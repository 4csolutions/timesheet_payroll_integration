import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

def setup_app():
	create_timesheet_workflow()
	create_custom_page()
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

	# Ensure the workflow is linked to Timesheet
	workflow = frappe.new_doc("Workflow")
	workflow.workflow_name = "Timesheet Workflow"
	workflow.document_type = "Timesheet"
	workflow.is_active = 1
	workflow.override_status = 1
	workflow.workflow_state_field = "workflow_state"
	
	workflow.set("states", [
		{"state": "Draft", "doc_status": 0, "allow_edit": "Employee", "update_field": "status", "update_value": "Draft"},
		{"state": "Pending Approval", "doc_status": 0, "allow_edit": "HR User", "update_field": "status", "update_value": "Draft"},
		{"state": "Approved", "doc_status": 0, "allow_edit": "HR User", "update_field": "status", "update_value": "Approved"},
		{"state": "Submitted", "doc_status": 1, "allow_edit": "HR Manager", "update_field": "status", "update_value": "Submitted"},
		{"state": "Payroll Locked", "doc_status": 1, "allow_edit": "HR Manager", "update_field": "status", "update_value": "Payslip"}
	])

	workflow.set("transitions", [
		{"state": "Draft", "action": "Submit for Approval", "next_state": "Pending Approval", "allowed": "Employee"},
		{"state": "Pending Approval", "action": "Approve", "next_state": "Approved", "allowed": "HR User"},
		{"state": "Pending Approval", "action": "Reject", "next_state": "Draft", "allowed": "HR User"},
		{"state": "Approved", "action": "Submit", "next_state": "Submitted", "allowed": "Employee"},
		{"state": "Submitted", "action": "Lock Payroll", "next_state": "Payroll Locked", "allowed": "HR Manager"},
		{"state": "Payroll Locked", "action": "Unlock Payroll", "next_state": "Submitted", "allowed": "HR Manager"}
	])

	workflow.insert(ignore_permissions=True)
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
