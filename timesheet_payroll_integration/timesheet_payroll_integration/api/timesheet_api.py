import frappe
from frappe import _
from frappe.utils import getdate, today, add_days, add_to_date, get_datetime
import json

@frappe.whitelist()
def get_employee_timesheet_data(start_date, end_date, employee=None):
	"""Retrieves holidays, leaves, and logged timesheet entries for the grid view."""
	if not employee:
		employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user})
	
	if not employee:
		return {"employee": None}

	# Check Salary Structure eligibility for overtime
	assignment = frappe.db.get_all(
		"Salary Structure Assignment",
		filters={
			"employee": employee,
			"docstatus": 1,
			"from_date": ("<=", end_date)
		},
		fields=["salary_structure"],
		order_by="from_date desc",
		limit=1
	)
	is_timesheet_based = False
	if assignment:
		salary_structure = assignment[0].salary_structure
		is_timesheet_based = bool(frappe.db.get_value("Salary Structure", salary_structure, "salary_slip_based_on_timesheet"))

	# Get Holiday List
	holiday_list = frappe.db.get_value("Employee", employee, "holiday_list")
	if not holiday_list:
		company = frappe.db.get_value("Employee", employee, "company")
		holiday_list = frappe.db.get_value("Company", company, "default_holiday_list")

	holidays = []
	if holiday_list:
		holidays = frappe.get_all(
			"Holiday",
			filters={"parent": holiday_list, "holiday_date": ["between", [start_date, end_date]]},
			pluck="holiday_date"
		)

	# Get Leaves
	leaves = frappe.db.sql("""
		SELECT 
			leave_type, from_date, to_date, half_day, half_day_date
		FROM 
			`tabLeave Application`
		WHERE 
			employee = %(employee)s
			AND docstatus = 1
			AND (from_date <= %(end_date)s AND to_date >= %(start_date)s)
	""", {
		"employee": employee,
		"start_date": start_date,
		"end_date": end_date
	}, as_dict=True)

	# Get Timesheets
	timesheets = frappe.db.sql("""
		SELECT 
			t.name, t.status, t.workflow_state, d.name as detail_name, d.from_time, d.hours, d.project, d.activity_type, d.description
		FROM 
			`tabTimesheet Detail` d
		INNER JOIN 
			`tabTimesheet` t ON d.parent = t.name
		WHERE 
			t.employee = %(employee)s
			AND t.docstatus < 2
			AND d.from_time BETWEEN %(start_date)s AND %(end_date)s
	""", {
		"employee": employee,
		"start_date": start_date + " 00:00:00",
		"end_date": end_date + " 23:59:59"
	}, as_dict=True)

	# Get Projects and Activity Types lists
	projects = frappe.get_all("Project", filters={"status": "Open"}, fields=["name", "project_name"])
	activities = frappe.get_all("Activity Type", fields=["name", "overtime_type"])

	return {
		"employee": employee,
		"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
		"is_timesheet_based": is_timesheet_based,
		"holidays": [str(h) for h in holidays],
		"leaves": leaves,
		"timesheets": timesheets,
		"projects": projects,
		"activities": activities,
		"limits": {
			"standard": frappe.db.get_single_value("HR Settings", "standard_working_hours") or 8.0,
			"max": frappe.db.get_single_value("Payroll Settings", "max_working_hours_against_timesheet") or 12.0,
			"minimum": frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0,
		}
	}

@frappe.whitelist()
def save_timesheet(employee, start_date, end_date, time_logs, timesheet_name=None):
	"""Creates or updates a Timesheet document with the provided time logs."""
	time_logs = json.loads(time_logs)

	# 1. Resolve Timesheet Document
	ts_doc = None
	if timesheet_name and frappe.db.exists("Timesheet", timesheet_name):
		ts_doc = frappe.get_doc("Timesheet", timesheet_name)
		ts_doc.set("time_logs", [])
	else:
		# Check overlap using start_date/end_date range
		existing = frappe.get_all(
			"Timesheet",
			filters={
				"employee": employee,
				"docstatus": 0,
				"start_date": [">=", start_date],
				"end_date": ["<=", end_date]
			},
			pluck="name"
		)
		if existing:
			ts_doc = frappe.get_doc("Timesheet", existing[0])
			ts_doc.set("time_logs", [])
		else:
			if not time_logs:
				# If new and no time logs, nothing to do/save
				return {"success": True, "timesheet_name": None, "workflow_state": None, "deleted": True}
			
			ts_doc = frappe.new_doc("Timesheet")
			ts_doc.employee = employee
			ts_doc.start_date = start_date
			ts_doc.end_date = end_date
			ts_doc.company = frappe.db.get_value("Employee", employee, "company")
			ts_doc.workflow_state = "Draft"

	if not ts_doc.workflow_state:
		ts_doc.workflow_state = "Draft"

	# 2. Append Logs and Calculate Datetime Boundaries
	for log in time_logs:
		log_hours = flt(log.get("hours"))
		# Calculate from_time & to_time safely
		from_time = get_datetime(log.get("date") + " 09:00:00")
		to_time = add_to_date(from_time, hours=log_hours)

		ts_doc.append("time_logs", {
			"project": log.get("project"),
			"activity_type": log.get("activity_type"),
			"hours": log_hours,
			"description": log.get("description"),
			"from_time": from_time,
			"to_time": to_time
		})

	# 3. If no logs remain, delete the draft timesheet
	if not ts_doc.get("time_logs"):
		if not ts_doc.is_new():
			ts_doc.delete(ignore_permissions=True)
			frappe.db.commit()
		return {"success": True, "timesheet_name": None, "workflow_state": None, "deleted": True}

	ts_doc.save(ignore_permissions=True)
	frappe.db.commit()
	return {"success": True, "timesheet_name": ts_doc.name, "workflow_state": ts_doc.workflow_state}

@frappe.whitelist()
def get_pending_approvals():
	"""Loads timesheets in Pending Approval workflow state for the approver."""
	user = frappe.session.user
	user_roles = frappe.get_roles()
	
	is_hr_manager = "HR Manager" in user_roles or "System Manager" in user_roles
	
	# Fetch timesheets in Pending Approval
	filters = {"workflow_state": "Pending Approval", "docstatus": 0}
	
	if not is_hr_manager:
		# If user is a Department Head, fetch for their department employees
		dept = frappe.db.get_value("Department", {"department_head": user}, "name")
		if dept:
			employees = frappe.get_all("Employee", filters={"department": dept}, pluck="name")
			filters["employee"] = ["in", employees]
		else:
			# Fallback to empty if not HR or department head
			return []

	pending_timesheets = frappe.get_all(
		"Timesheet",
		filters=filters,
		fields=["name", "employee", "employee_name", "start_date", "end_date", "total_hours", "workflow_state"]
	)

	for ts in pending_timesheets:
		# Append daily logs breakdown
		logs = frappe.get_all(
			"Timesheet Detail",
			filters={"parent": ts.name},
			fields=["from_time", "hours", "project", "activity_type", "description"]
		)
		ts["logs"] = logs

	return pending_timesheets

@frappe.whitelist()
def process_approval(timesheet_name, action, comment=None):
	"""Approves or Rejects a timesheet using the workflow engine."""
	doc = frappe.get_doc("Timesheet", timesheet_name)
	
	# Transition workflow state
	# Valid actions are "Approve" (Approved) or "Reject" (Draft)
	from frappe.model.workflow import apply_workflow
	doc = apply_workflow(doc, action)
	
	if comment:
		doc.add_comment("Comment", text=f"Workflow Action '{action}': {comment}")
		
	doc.save(ignore_permissions=True)
	frappe.db.commit()

	# If workflow is Approved, submit it (transition Approved -> Submitted)
	if doc.workflow_state == "Approved":
		doc = apply_workflow(doc, "Submit")
		doc.save(ignore_permissions=True)
		frappe.db.commit()

	return {"success": True, "workflow_state": doc.workflow_state}

def flt(val):
	try:
		return float(val or 0.0)
	except ValueError:
		return 0.0
