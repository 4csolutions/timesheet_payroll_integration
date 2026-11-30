import frappe
from frappe import _
from frappe.utils import getdate, today, add_days, add_to_date, get_datetime, format_date, flt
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
	LeaveApplication = frappe.qb.DocType("Leave Application")
	query = (
		frappe.qb.from_(LeaveApplication)
		.select(LeaveApplication.leave_type, LeaveApplication.from_date, LeaveApplication.to_date, LeaveApplication.half_day, LeaveApplication.half_day_date)
		.where(LeaveApplication.employee == employee)
		.where(LeaveApplication.docstatus == 1)
		.where((LeaveApplication.from_date <= end_date) & (LeaveApplication.to_date >= start_date))
	)
	leaves = query.run(as_dict=True)

	# Get active Timesheet workflow
	workflow_name = frappe.db.get_value("Workflow", {"document_type": "Timesheet", "is_active": 1}, "name")

	extra_fields = []
	for hook in frappe.get_hooks("timesheet_entry_fields") or []:
		if isinstance(hook, str):
			fields = frappe.get_attr(hook)
			if callable(fields):
				fields = fields()
		else:
			fields = hook
		
		if isinstance(fields, list):
			extra_fields.extend(fields)
		elif isinstance(fields, dict):
			extra_fields.append(fields)

	# Get Timesheets
	TimesheetDetail = frappe.qb.DocType("Timesheet Detail")
	Timesheet = frappe.qb.DocType("Timesheet")
	
	select_fields = [
		Timesheet.name, Timesheet.status, Timesheet.workflow_state, 
		TimesheetDetail.name.as_("detail_name"), TimesheetDetail.from_time, 
		TimesheetDetail.hours, TimesheetDetail.project, TimesheetDetail.activity_type, 
		TimesheetDetail.description
	]
	for f in extra_fields:
		fieldname = f.get("fieldname")
		if fieldname and frappe.db.has_column("Timesheet Detail", fieldname):
			select_fields.append(getattr(TimesheetDetail, fieldname))

	query = (
		frappe.qb.from_(TimesheetDetail)
		.join(Timesheet)
		.on(TimesheetDetail.parent == Timesheet.name)
		.select(*select_fields)
		.where(Timesheet.employee == employee)
		.where(Timesheet.docstatus < 2)
		.where(TimesheetDetail.from_time.between(start_date + " 00:00:00", end_date + " 23:59:59"))
		.orderby(Timesheet.modified, order=frappe.qb.desc)
	)
	raw_timesheets = query.run(as_dict=True)

	# Deduplicate overlapping draft entries across multiple timesheets for the same date/project/activity
	seen_log_keys = set()
	timesheets = []
	for log in raw_timesheets:
		from_time_str = str(log.get("from_time") or "").strip().split(" ")[0].split("T")[0]
		key = (
			from_time_str,
			log.get("project") or "",
			log.get("activity_type") or "",
			flt(log.get("hours")),
			(log.get("description") or "").strip()
		)
		if key in seen_log_keys:
			continue
		seen_log_keys.add(key)
		timesheets.append(log)

	# Get Projects and Activity Types lists
	projects = frappe.get_all("Project", filters={"status": "Open"}, fields=["name", "project_name"])
	activities = frappe.get_all("Activity Type", fields=["name", "overtime_type"])

	# Attach maximum_overtime_hours_allowed for overtime-linked activities
	ot_type_names = list(set([a.overtime_type for a in activities if a.overtime_type]))
	ot_limits_map = {}
	if ot_type_names:
		ot_limits_map = {
			ot.name: flt(ot.maximum_overtime_hours_allowed)
			for ot in frappe.get_all("Overtime Type", filters={"name": ["in", ot_type_names]}, fields=["name", "maximum_overtime_hours_allowed"])
		}
	for a in activities:
		a["max_ot_hours"] = ot_limits_map.get(a.overtime_type, 0.0) if a.overtime_type else 0.0

	# Get Past Month Locking configs
	from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import is_past_month_locked_for_date
	user_roles = frappe.get_roles()
	is_hr_manager = "HR Manager" in user_roles or "System Manager" in user_roles
	allow_previous_months = bool(frappe.db.get_single_value("HR Settings", "allow_previous_months_timesheet"))
	grace_days = int(frappe.db.get_single_value("HR Settings", "previous_month_grace_period_days") or 0)

	emp_details = frappe.db.get_value(
		"Employee",
		employee,
		["employee_name", "date_of_joining", "relieving_date"],
		as_dict=True
	) or {}

	return {
		"employee": employee,
		"employee_name": emp_details.get("employee_name"),
		"date_of_joining": str(emp_details.get("date_of_joining")) if emp_details.get("date_of_joining") else None,
		"relieving_date": str(emp_details.get("relieving_date")) if emp_details.get("relieving_date") else None,
		"is_timesheet_based": is_timesheet_based,
		"has_workflow": bool(workflow_name),
		"holidays": [str(h) for h in holidays],
		"leaves": leaves,
		"timesheets": timesheets,
		"projects": projects,
		"activities": activities,
		"extra_fields": extra_fields,
		"can_approve": can_user_approve_timesheets(),
		"allow_previous_months": allow_previous_months,
		"grace_days": grace_days,
		"is_hr_manager": is_hr_manager,
		"limits": {
			"standard": frappe.db.get_single_value("HR Settings", "standard_working_hours") or 8.0,
			"max": frappe.db.get_single_value("Payroll Settings", "max_working_hours_against_timesheet") or 12.0,
			"minimum": frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0,
		}
	}

@frappe.whitelist()
def save_timesheet(employee, start_date, end_date, time_logs, timesheet_name=None):
	"""Creates or updates a Timesheet document for a single day.
	Each distinct date gets its own isolated Timesheet document.
	"""
	time_logs = json.loads(time_logs)
	workflow_name = frappe.db.get_value("Workflow", {"document_type": "Timesheet", "is_active": 1}, "name")

	# Target date is taken from start_date (which represents the specific day being saved)
	target_date = str(start_date).strip().split(" ")[0].split("T")[0]

	# 1. Resolve Timesheet Document for this specific date
	ts_doc = None
	if timesheet_name and frappe.db.exists("Timesheet", timesheet_name):
		loaded_ts = frappe.get_doc("Timesheet", timesheet_name)
		is_editable = False
		if loaded_ts.docstatus == 0:
			if workflow_name:
				is_editable = loaded_ts.workflow_state in ["Draft", "", None]
			else:
				is_editable = True

		if is_editable:
			ts_doc = loaded_ts
			ts_doc.set("time_logs", [])

	# Find any draft timesheets for this employee specifically covering target_date
	if not ts_doc:
		filters = {
			"employee": employee,
			"docstatus": 0,
			"start_date": ["<=", target_date],
			"end_date": [">=", target_date]
		}
		if workflow_name:
			filters["workflow_state"] = ["in", ["Draft", "", None]]
		existing = frappe.get_all("Timesheet", filters=filters, pluck="name")
		if existing:
			ts_doc = frappe.get_doc("Timesheet", existing[0])
			ts_doc.set("time_logs", [])

	if not ts_doc:
		if not time_logs:
			return {"success": True, "timesheet_name": None, "workflow_state": None, "deleted": True}

		ts_doc = frappe.new_doc("Timesheet")
		ts_doc.employee = employee
		ts_doc.start_date = target_date
		ts_doc.end_date = target_date
		ts_doc.company = frappe.db.get_value("Employee", employee, "company")
		if workflow_name:
			ts_doc.workflow_state = "Draft"
	else:
		# Ensure start_date and end_date are aligned to the single target date
		ts_doc.start_date = target_date
		ts_doc.end_date = target_date

	# 2. Append Logs and Calculate Datetime Boundaries (with deduplication)
	seen_entries = set()
	detail_meta = frappe.get_meta("Timesheet Detail")

	for log in time_logs:
		log_hours = round(flt(log.get("hours")), 2)
		raw_date = log.get("date") or target_date
		log_date = str(raw_date).strip().split(" ")[0].split("T")[0]
		project = log.get("project") or ""
		activity_type = log.get("activity_type") or ""

		dedup_key = (log_date, project, activity_type, log_hours, log.get("description") or "")
		if dedup_key in seen_entries:
			continue
		seen_entries.add(dedup_key)

		from_time = get_datetime(str(log_date) + " 09:00:00")
		to_time = add_to_date(from_time, hours=log_hours)

		row_doc = ts_doc.append("time_logs", {
			"project": project,
			"activity_type": activity_type,
			"hours": log_hours,
			"description": log.get("description"),
			"from_time": from_time,
			"to_time": to_time
		})

		for key, val in log.items():
			if key not in ["project", "activity_type", "hours", "description", "from_time", "to_time", "date"] and detail_meta.has_field(key):
				row_doc.set(key, val)

	# 3. If no logs remain, delete the draft timesheet
	if not ts_doc.get("time_logs"):
		if not ts_doc.is_new():
			ts_doc.delete(ignore_permissions=True)
			frappe.db.commit()
		return {"success": True, "timesheet_name": None, "workflow_state": None, "deleted": True}

	ts_doc.save(ignore_permissions=True)
	frappe.db.commit()
	return {"success": True, "timesheet_name": ts_doc.name, "workflow_state": ts_doc.workflow_state if workflow_name else ts_doc.status}

	# 3. If no logs remain, delete the draft timesheet
	if not ts_doc.get("time_logs"):
		if not ts_doc.is_new():
			ts_doc.delete(ignore_permissions=True)
			frappe.db.commit()
		return {"success": True, "timesheet_name": None, "workflow_state": None, "deleted": True}

	ts_doc.save(ignore_permissions=True)
	frappe.db.commit()
	return {"success": True, "timesheet_name": ts_doc.name, "workflow_state": ts_doc.workflow_state if workflow_name else ts_doc.status}

def is_timesheet_approver(doc, user=None):
	"""Check if the user is authorized to approve/reject this timesheet."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True

	# 1. Role-based: HR Manager, System Manager, Projects Manager
	user_roles = frappe.get_roles(user)
	if any(role in user_roles for role in ["HR Manager", "System Manager", "Projects Manager"]):
		return True

	# 2. Direct reports_to manager
	reports_to = frappe.db.get_value("Employee", doc.employee, "reports_to")
	if reports_to:
		manager_user = frappe.db.get_value("Employee", reports_to, "user_id")
		if manager_user and manager_user == user:
			return True

	# 3. Department Approver
	dept = doc.get("department") or frappe.db.get_value("Employee", doc.employee, "department")
	if dept:
		if frappe.db.exists("Department Approver", {"parent": dept, "approver": user}):
			return True

	return False

def can_user_approve_timesheets(user=None):
	"""Check if the user has any approver authority (roles, reporting employees, or department approver)."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True

	user_roles = frappe.get_roles(user)
	if any(role in user_roles for role in ["HR Manager", "System Manager", "Projects Manager"]):
		return True

	# Check if user is a manager to any employee
	user_employee = frappe.db.get_value("Employee", {"user_id": user})
	if user_employee and frappe.db.exists("Employee", {"reports_to": user_employee, "status": "Active"}):
		return True

	# Check if user is a department approver
	if frappe.db.exists("Department Approver", {"approver": user}):
		return True

	return False

@frappe.whitelist()
def get_pending_approvals():
	"""Loads timesheets in Pending Approval workflow state (or Draft if no workflow exists)."""
	user = frappe.session.user
	workflow_name = frappe.db.get_value("Workflow", {"document_type": "Timesheet", "is_active": 1}, "name")
	
	filters = {"docstatus": 0}
	if workflow_name:
		filters["workflow_state"] = "Pending Approval"
	else:
		filters["status"] = "Draft"
	
	user_roles = frappe.get_roles(user)
	is_admin = user == "Administrator" or any(role in user_roles for role in ["System Manager", "HR Manager", "Projects Manager"])
	
	# Fetch employees reporting directly to this user
	user_employee = frappe.db.get_value("Employee", {"user_id": user})
	allowed_employees = []
	if user_employee:
		allowed_employees = frappe.get_all("Employee", filters={"reports_to": user_employee}, pluck="name")
	
	# Also fetch department employees if user is a Department Approver
	depts = frappe.get_all("Department Approver", filters={"approver": user}, pluck="parent")
	if depts:
		dept_employees = frappe.get_all("Employee", filters={"department": ["in", depts]}, pluck="name")
		allowed_employees = list(set(allowed_employees + dept_employees))
	
	if allowed_employees:
		filters["employee"] = ["in", allowed_employees]
	elif not is_admin:
		return []

	pending_timesheets = frappe.get_all(
		"Timesheet",
		filters=filters,
		fields=["name", "employee", "employee_name", "start_date", "end_date", "total_hours", "workflow_state", "status", "creation"],
		order_by="start_date desc, creation desc"
	)

	from frappe.model.workflow import get_transitions

	for ts in pending_timesheets:
		logs = frappe.get_all(
			"Timesheet Detail",
			filters={"parent": ts.name},
			fields=["from_time", "hours", "project", "activity_type", "description"],
			order_by="from_time asc, idx asc"
		)
		for l in logs:
			l["hours"] = round(flt(l.get("hours")), 2)
		ts["logs"] = logs
		
		# Ensure total_hours always reflects the actual sum of child details
		child_hours_sum = sum(l["hours"] for l in logs)
		ts["total_hours"] = round(child_hours_sum if child_hours_sum > 0 else flt(ts.get("total_hours")), 2)
		
		if workflow_name:
			doc = frappe.get_doc("Timesheet", ts.name)
			try:
				transitions = get_transitions(doc)
				actions = [t.action for t in transitions]
				ts["transitions"] = actions if actions else ["Approve", "Reject"]
			except Exception:
				ts["transitions"] = ["Approve", "Reject"]
		else:
			ts["transitions"] = ["Approve", "Reject"]

	return pending_timesheets

@frappe.whitelist()
def process_approval(timesheet_name, action, comment=None):
	"""Approves, Rejects, or Submits a timesheet dynamically based on whether workflow exists."""
	doc = frappe.get_doc("Timesheet", timesheet_name)
	workflow_name = frappe.db.get_value("Workflow", {"document_type": "Timesheet", "is_active": 1}, "name")
	
	if workflow_name:
		from frappe.model.workflow import apply_workflow
		
		# Enforce that only the reports_to manager, department approver, or HR/Admin can approve/reject
		if action in ["Approve", "Reject"]:
			if not is_timesheet_approver(doc, frappe.session.user):
				frappe.throw(_("Only the manager/approver linked in the Employee master can Approve/Reject this timesheet."))

		doc = apply_workflow(doc, action)

		if comment:
			doc.add_comment("Comment", text=f"Workflow Action '{action}': {comment}")
	else:
		if action in ["Approve", "Reject"]:
			if not is_timesheet_approver(doc, frappe.session.user):
				frappe.throw(_("Only the manager/approver linked in the Employee master can Approve/Reject this timesheet."))
		
		# Standard docstatus submissions
		if action in ["Submit", "Approve"]:
			doc.submit()
		elif action in ["Cancel", "Reject"]:
			doc.cancel()
		if comment:
			doc.add_comment("Comment", text=f"Action '{action}': {comment}")
		
	frappe.db.commit()
	return {"success": True, "workflow_state": doc.workflow_state if workflow_name else doc.status}

@frappe.whitelist()
def bulk_process_approval(timesheet_names, action, comment=None):
	"""Bulk approves or rejects multiple timesheets."""
	if isinstance(timesheet_names, str):
		timesheet_names = json.loads(timesheet_names)

	results = []
	errors = []

	for name in timesheet_names:
		try:
			res = process_approval(name, action, comment)
			results.append({"name": name, "success": True, "state": res.get("workflow_state")})
		except Exception as e:
			frappe.db.rollback()
			errors.append({"name": name, "error": str(e)})

	if errors and not results:
		# If all failed, throw the first error
		frappe.throw(errors[0]["error"])

	return {"success": len(errors) == 0, "processed": len(results), "errors": errors}

@frappe.whitelist()
def validate_payroll_timesheet_coverage(payroll_entry_name):
	"""Client-side validation of timesheet coverage for all employees in a Payroll Entry."""
	pe = frappe.get_doc("Payroll Entry", payroll_entry_name)
	
	from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import (
		get_employees_holidays,
		get_employees_leaves,
		get_employees_logged_hours,
		daterange
	)
	
	minimum_hours_per_day = frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0
	missing_records = []

	employees = [emp_row.employee for emp_row in pe.employees]
	if not employees:
		return {
			"html": "<div class='alert alert-warning' style='margin: 10px 0;'>No employees found in Payroll Entry.</div>",
			"missing_count": 0
		}

	# Bulk load employee attributes (joining / relieving dates, name)
	employee_attrs = {
		emp.name: emp 
		for emp in frappe.get_all(
			"Employee",
			filters={"name": ["in", employees]},
			fields=["name", "employee_name", "date_of_joining", "relieving_date"]
		)
	}

	# Batch load holidays, leaves, and logged timesheet hours
	holidays_map = get_employees_holidays(employees, pe.start_date, pe.end_date)
	leaves_map = get_employees_leaves(employees, pe.start_date, pe.end_date)
	logged_hours_map = get_employees_logged_hours(employees, pe.start_date, pe.end_date)

	for emp_row in pe.employees:
		employee = emp_row.employee
		attrs = employee_attrs.get(employee)
		if not attrs:
			continue

		joining_date = getdate(attrs.date_of_joining) if attrs.date_of_joining else None
		relieving_date = getdate(attrs.relieving_date) if attrs.relieving_date else None
		
		emp_holidays = holidays_map.get(employee, set())
		emp_leaves = leaves_map.get(employee, {})
		emp_logged = logged_hours_map.get(employee, {})

		# Check each date in the period range
		for log_date in daterange(pe.start_date, pe.end_date):
			if joining_date and log_date < joining_date:
				continue
			if relieving_date and log_date > relieving_date:
				continue
			
			# Skip holidays
			if log_date in emp_holidays:
				continue
			
			# Check leave
			leave_info = emp_leaves.get(log_date)
			is_half_day = False
			if leave_info:
				if not leave_info[1]: # Full leave
					continue
				is_half_day = True

			expected_hrs = minimum_hours_per_day / 2.0 if is_half_day else minimum_hours_per_day
			logged_hrs = emp_logged.get(log_date, 0.0)

			if flt(logged_hrs) < expected_hrs:
				missing_records.append({
					"employee": employee,
					"employee_name": attrs.employee_name,
					"date": log_date,
					"expected": expected_hrs,
					"logged": logged_hrs
				})

	if not missing_records:
		return {
			"html": "<div class='alert alert-success' style='margin: 10px 0;'><b>Success:</b> All employee timesheets are fully logged for this period.</div>",
			"missing_count": 0
		}

	report_lines = []
	for r in missing_records:
		report_lines.append(f"""
			<tr>
				<td>{r['employee']}</td>
				<td>{r['employee_name']}</td>
				<td>{format_date(r['date'])}</td>
				<td style="text-align: right;">{r['expected']:.1f}</td>
				<td style="text-align: right;">{r['logged']:.1f}</td>
				<td style="color: red; font-weight: bold;">Incomplete</td>
			</tr>
		""")
	
	rows_html = "".join(report_lines)
	table_html = f"""
		<div style="max-height: 250px; overflow-y: auto; border: 1px solid #d1d8dd; border-radius: 4px; margin: 10px 0;">
			<table class="table table-bordered" style="margin: 0; font-size: 13px;">
				<thead>
					<tr style="background-color: #f8f9fa;">
						<th>Employee ID</th>
						<th>Employee Name</th>
						<th>Date</th>
						<th style="text-align: right;">Expected Hours</th>
						<th style="text-align: right;">Logged Hours</th>
						<th>Status</th>
					</tr>
				</thead>
				<tbody>
					{rows_html}
				</tbody>
			</table>
		</div>
	"""
	return {
		"html": table_html,
		"missing_count": len(missing_records)
	}

@frappe.whitelist()
def get_reporting_employees():
	"""Returns list of employees reporting to the logged in user, including themselves.
	For Administrator, System Manager, and HR Manager, returns all active employees.
	"""
	user = frappe.session.user
	user_roles = frappe.get_roles(user)
	is_admin_or_hr = user == "Administrator" or "HR Manager" in user_roles or "System Manager" in user_roles

	user_employee = frappe.db.get_value("Employee", {"user_id": user})

	if is_admin_or_hr:
		all_employees = frappe.get_all(
			"Employee",
			filters={"status": "Active"},
			fields=["name", "employee_name"],
			order_by="employee_name asc"
		)
		res = []
		for emp in all_employees:
			if user_employee and emp.name == user_employee:
				res.insert(0, {
					"name": emp.name,
					"employee_name": emp.employee_name + " (Me)"
				})
			else:
				res.append(emp)
		return res

	if not user_employee:
		return []

	# Fetch logged in employee details
	current_emp_detail = frappe.db.get_value("Employee", user_employee, ["name", "employee_name"], as_dict=True)

	# Fetch reporting employees
	reporting = frappe.get_all(
		"Employee",
		filters={"reports_to": user_employee, "status": "Active"},
		fields=["name", "employee_name"],
		order_by="employee_name asc"
	)

	res = []
	if current_emp_detail:
		res.append({
			"name": current_emp_detail.name,
			"employee_name": current_emp_detail.employee_name + " (Me)"
		})

	for emp in reporting:
		if emp.name != user_employee:
			res.append(emp)

	return res


