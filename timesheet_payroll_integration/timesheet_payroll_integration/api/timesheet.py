import frappe
from frappe import _
from frappe.utils import getdate, today, add_months, add_days, flt
from hrms.utils.holiday_list import get_holiday_list_for_employee

def validate_timesheet(doc, method):
	# If timesheet is being rejected back to Draft, allow saving so the user can fix invalid entries
	is_rejecting = False
	if not doc.is_new() and doc.has_value_changed("workflow_state"):
		old_doc = doc.get_doc_before_save()
		old_state = old_doc.get("workflow_state") if old_doc else None
		if old_state == "Pending Approval" and doc.workflow_state in ["Draft", ""]:
			is_rejecting = True

	validate_approval_permission_on_change(doc)

	if is_rejecting:
		return

	validate_date_locks(doc)
	validate_overtime_eligibility(doc)
	validate_single_overtime_type_per_day(doc)
	validate_overtime_type_limits(doc)
	validate_daily_limits(doc)

def on_timesheet_submit(doc, method):
	generate_attendance(doc)

def on_timesheet_cancel(doc, method):
	cancel_linked_attendance(doc)

def is_past_month_locked_for_date(log_date, current_today=None):
	"""Checks whether a given log date is locked because it belongs to a past month,

	considering HR Settings (allow toggle, grace period) and role bypass.
	"""
	current_today = getdate(current_today or today())
	log_date = getdate(log_date)

	first_day_of_current_month = current_today.replace(day=1)
	if log_date >= first_day_of_current_month:
		return False

	user_roles = frappe.get_roles()
	is_manager = "HR Manager" in user_roles or "System Manager" in user_roles
	if is_manager:
		return False

	allow_previous_months = frappe.db.get_single_value("HR Settings", "allow_previous_months_timesheet")
	if allow_previous_months:
		return False

	grace_days = int(frappe.db.get_single_value("HR Settings", "previous_month_grace_period_days") or 0)
	if grace_days > 0 and current_today.day <= grace_days:
		first_day_of_prev_month = add_days(first_day_of_current_month, -1).replace(day=1)
		if log_date >= first_day_of_prev_month:
			return False

	return True

def validate_date_locks(doc):
	"""Enforces future dates block and previous months locking (with grace period & role bypass)."""
	current_today = getdate(today())

	for row in doc.time_logs:
		log_date = getdate(row.from_time)
		if log_date > current_today:
			frappe.throw(_("Row #{0}: Timesheet entries for future dates are not allowed (Date: {1})").format(row.idx, log_date))

		if is_past_month_locked_for_date(log_date, current_today):
			frappe.throw(_("Row #{0}: Timesheet edits for previous months are locked out (Date: {1})").format(row.idx, log_date))

def validate_overtime_eligibility(doc):
	"""Only allows overtime logging if employee has an active salary structure assignment."""
	employee = doc.employee
	if not employee:
		return

	for row in doc.time_logs:
		if not row.activity_type:
			continue
		
		# Check if activity type is linked to an overtime type
		overtime_type = frappe.db.get_value("Activity Type", row.activity_type, "overtime_type")
		if overtime_type:
			log_date = getdate(row.from_time)
			
			# Check active salary structure assignment on the log date
			assignment = frappe.db.get_all(
				"Salary Structure Assignment",
				filters={
					"employee": employee,
					"docstatus": 1,
					"from_date": ("<=", log_date)
				},
				fields=["salary_structure"],
				order_by="from_date desc",
				limit=1
			)
			
			if not assignment:
				frappe.throw(
					_("Row #{0}: Overtime activity {1} is only allowed for employees with an active Salary Structure Assignment on {2}")
					.format(row.idx, row.activity_type, log_date)
				)

def validate_single_overtime_type_per_day(doc):
	"""Enforce that there is at most one unique overtime type logged per employee per day."""
	ot_by_date = {}
	for row in doc.time_logs:
		if not row.activity_type:
			continue
		ot_type = frappe.db.get_value("Activity Type", row.activity_type, "overtime_type")
		if ot_type:
			log_date = getdate(row.from_time)
			ot_by_date.setdefault(log_date, set()).add(ot_type)

	for log_date, ot_types in ot_by_date.items():
		if len(ot_types) > 1:
			frappe.throw(
				_("On {0}, multiple different Overtime Types ({1}) are logged. Only one Overtime Type is allowed per day.")
				.format(log_date, ", ".join(ot_types))
			)

def validate_overtime_type_limits(doc):
	"""Validates that overtime hours for any overtime type do not exceed maximum_overtime_hours_allowed."""
	employee = doc.employee
	if not employee or not doc.time_logs:
		return

	# Cache activity types to their overtime type
	activity_types = list(set(row.activity_type for row in doc.time_logs if row.activity_type))
	if not activity_types:
		return

	ot_by_activity = {
		act.name: act.overtime_type
		for act in frappe.get_all("Activity Type", filters={"name": ["in", activity_types]}, fields=["name", "overtime_type"])
		if act.overtime_type
	}
	if not ot_by_activity:
		return

	# Cache maximum_overtime_hours_allowed for the relevant overtime types
	distinct_ot_types = list(set(ot_by_activity.values()))
	ot_limits = {
		ot.name: flt(ot.maximum_overtime_hours_allowed)
		for ot in frappe.get_all("Overtime Type", filters={"name": ["in", distinct_ot_types]}, fields=["name", "maximum_overtime_hours_allowed"])
	}

	# Group overtime hours by (date, overtime_type) for the current document
	current_ot_hours = {}
	dates_to_check = set()
	for row in doc.time_logs:
		if not row.activity_type:
			continue
		ot_type = ot_by_activity.get(row.activity_type)
		if not ot_type:
			continue
		max_allowed = ot_limits.get(ot_type, 0.0)
		if max_allowed <= 0:
			continue

		log_date = getdate(row.from_time)
		log_date_str = log_date.strftime("%Y-%m-%d")
		dates_to_check.add(log_date_str)
		key = (log_date_str, ot_type)
		current_ot_hours[key] = current_ot_hours.get(key, 0.0) + flt(row.hours)

	if not current_ot_hours:
		return

	# Fetch submitted/draft other timesheets on the same dates
	filters = {
		"employee": employee,
		"docstatus": 1
	}
	if doc.name:
		filters["name"] = ["!=", doc.name]

	other_timesheets = frappe.get_all("Timesheet", filters=filters, pluck="name")
	other_ot_hours = {}
	if other_timesheets:
		min_date = min(dates_to_check)
		max_date = max(dates_to_check)

		TimesheetDetail = frappe.qb.DocType("Timesheet Detail")
		ActivityType = frappe.qb.DocType("Activity Type")
		query = (
			frappe.qb.from_(TimesheetDetail)
			.join(ActivityType)
			.on(TimesheetDetail.activity_type == ActivityType.name)
			.select(TimesheetDetail.from_time, TimesheetDetail.hours, ActivityType.overtime_type)
			.where(TimesheetDetail.parent.isin(other_timesheets))
			.where(ActivityType.overtime_type.isin(distinct_ot_types))
			.where(TimesheetDetail.from_time.between(min_date + " 00:00:00", max_date + " 23:59:59"))
		)
		for d in query.run(as_dict=True):
			log_date_str = getdate(d.from_time).strftime("%Y-%m-%d")
			if log_date_str in dates_to_check:
				key = (log_date_str, d.overtime_type)
				other_ot_hours[key] = other_ot_hours.get(key, 0.0) + flt(d.hours)

	# Check against maximum_overtime_hours_allowed
	for (log_date_str, ot_type), hours in current_ot_hours.items():
		total_ot = hours + other_ot_hours.get((log_date_str, ot_type), 0.0)
		max_allowed = ot_limits.get(ot_type, 0.0)
		if max_allowed > 0 and total_ot > max_allowed:
			frappe.throw(
				_("On {0}, total overtime hours for Overtime Type '{1}' ({2} hrs) exceed the maximum allowed hours ({3} hrs).")
				.format(log_date_str, ot_type, total_ot, max_allowed)
			)

def validate_daily_limits(doc):
	"""Validates daily standard working hours and absolute max working hours against other timesheets."""
	employee = doc.employee
	if not employee or not doc.time_logs:
		return

	# Group log rows in this timesheet by date, and build activity type cache to avoid database hit in loop
	daily_logs = {}
	activity_types = list(set(row.activity_type for row in doc.time_logs if row.activity_type))
	
	activity_overtime_map = {}
	if activity_types:
		activity_overtime_map = {
			act.name: bool(act.overtime_type)
			for act in frappe.get_all("Activity Type", filters={"name": ["in", activity_types]}, fields=["name", "overtime_type"])
		}

	# Load limits from settings
	standard_working_hours = flt(frappe.db.get_single_value("HR Settings", "standard_working_hours") or 8.0)
	max_hours_limit = flt(frappe.db.get_single_value("Payroll Settings", "max_working_hours_against_timesheet") or 0.0)

	dates_to_check = set()
	for row in doc.time_logs:
		log_date = getdate(row.from_time)
		log_date_str = log_date.strftime("%Y-%m-%d")
		dates_to_check.add(log_date_str)
		is_ot = activity_overtime_map.get(row.activity_type, False)
		daily_logs.setdefault(log_date_str, {"standard": 0.0, "total": 0.0})
		daily_logs[log_date_str]["total"] += row.hours
		if not is_ot:
			daily_logs[log_date_str]["standard"] += row.hours

	if not dates_to_check:
		return

	# Fetch all other timesheet details for this employee on these dates in ONE query
	filters = {
		"employee": employee,
		"docstatus": 1
	}
	if doc.name:
		filters["name"] = ["!=", doc.name]
		
	other_timesheets = frappe.get_all("Timesheet", filters=filters, pluck="name")
	
	other_daily_hours = {}
	if other_timesheets:
		min_date = min(dates_to_check)
		max_date = max(dates_to_check)
		
		# Fetch details for the range of dates
		TimesheetDetail = frappe.qb.DocType("Timesheet Detail")
		ActivityType = frappe.qb.DocType("Activity Type")
		query = (
			frappe.qb.from_(TimesheetDetail)
			.join(ActivityType)
			.on(TimesheetDetail.activity_type == ActivityType.name)
			.select(TimesheetDetail.from_time, TimesheetDetail.hours, ActivityType.overtime_type)
			.where(TimesheetDetail.parent.isin(other_timesheets))
			.where(TimesheetDetail.from_time.between(min_date + " 00:00:00", max_date + " 23:59:59"))
		)
		details = query.run(as_dict=True)
		
		for d in details:
			log_date_str = getdate(d.from_time).strftime("%Y-%m-%d")
			if log_date_str not in dates_to_check:
				continue
			is_ot = bool(d.overtime_type)
			other_daily_hours.setdefault(log_date_str, {"standard": 0.0, "total": 0.0})
			other_daily_hours[log_date_str]["total"] += d.hours
			if not is_ot:
				other_daily_hours[log_date_str]["standard"] += d.hours

	for log_date_str, hours in daily_logs.items():
		other = other_daily_hours.get(log_date_str, {"standard": 0.0, "total": 0.0})
		total_standard = hours["standard"] + other["standard"]
		total_hours = hours["total"] + other["total"]

		# 1. Block if standard hours exceed HR Settings limit
		if total_standard > standard_working_hours:
			frappe.throw(
				_("On {0}, logged standard (non-overtime) hours ({1} hrs) exceed the daily standard working hours limit ({2} hrs)")
				.format(log_date_str, total_standard, standard_working_hours)
			)

		# 2. Block if total hours exceed Payroll Settings limit
		if max_hours_limit and total_hours > max_hours_limit:
			frappe.throw(
				_("On {0}, total logged hours ({1} hrs) exceed the maximum daily allowed hours limit ({2} hrs)")
				.format(log_date_str, total_hours, max_hours_limit)
			)

def generate_attendance(doc):
	"""Generates attendance records for timesheet workdays when enabled."""
	if not frappe.db.get_single_value("Payroll Settings", "allow_attendance_from_timesheets"):
		return

	employee = doc.employee
	if not employee:
		return

	min_hours_full = flt(frappe.db.get_single_value("Payroll Settings", "min_hours_for_full_day") or 8.0)
	min_hours_half = flt(frappe.db.get_single_value("Payroll Settings", "min_hours_for_half_day") or 4.0)
	auto_submit = frappe.db.get_single_value("Payroll Settings", "auto_submit_attendance")
	overwrite = frappe.db.get_single_value("Payroll Settings", "overwrite_existing_attendance")

	# Group hours and overtime logged by date
	daily_hours = {}
	daily_overtime = {}
	for row in doc.time_logs:
		log_date = getdate(row.from_time)
		daily_hours[log_date] = daily_hours.get(log_date, 0.0) + row.hours
		if row.activity_type:
			ot_type = frappe.db.get_value("Activity Type", row.activity_type, "overtime_type")
			if ot_type:
				if log_date not in daily_overtime:
					daily_overtime[log_date] = [ot_type, 0.0]
				daily_overtime[log_date][1] += row.hours

	# Fetch holidays in batch for the period range
	holidays_map = get_employees_holidays([employee], doc.start_date, doc.end_date)
	emp_holidays = holidays_map.get(employee, set())

	for log_date, hours in daily_hours.items():
		ot_type = None
		ot_hours = 0.0
		if log_date in daily_overtime:
			ot_type, ot_hours = daily_overtime[log_date]

		is_half_day = False

		# 1. On holidays, only generate Present Attendance if overtime is logged (required by Overtime Slip)
		if log_date in emp_holidays:
			if not ot_type or ot_hours <= 0:
				continue
			status = "Present"
		else:
			# 2. Skip if full-day leave is approved
			leave_type, is_half_day = get_leave_details(employee, log_date)
			if leave_type and not is_half_day:
				continue

			# Determine Status
			# If there is a half-day leave on this day, validation was halved. Check threshold relative to half-day
			actual_min_full = min_hours_full / 2 if is_half_day else min_hours_full
			actual_min_half = min_hours_half / 2 if is_half_day else min_hours_half

			if hours >= actual_min_full:
				status = "Present"
			elif hours >= actual_min_half:
				status = "Half Day"
			else:
				status = "Absent"

		# Check existing attendance
		existing = frappe.get_all("Attendance", filters={"employee": employee, "attendance_date": log_date, "docstatus": ["<", 2]}, fields=["name", "docstatus", "status"])
		
		if existing:
			if not overwrite:
				continue
			# Overwrite existing attendance
			att_doc = frappe.get_doc("Attendance", existing[0].name)
			if att_doc.status == "On Leave" and not is_half_day:
				# Do not overwrite a full approved leave
				continue
			
			if att_doc.docstatus == 1:
				att_doc.cancel()
				frappe.delete_doc("Attendance", att_doc.name)
				att_doc = frappe.new_doc("Attendance")
				att_doc.employee = employee
				att_doc.attendance_date = log_date
				att_doc.company = frappe.db.get_value("Employee", employee, "company")
				
			att_doc.status = status
			att_doc.attendance_source = "Timesheet"
			att_doc.working_hours = hours
			att_doc.overtime_type = ot_type
			att_doc.actual_overtime_duration = ot_hours
			att_doc.save(ignore_permissions=True)
			if auto_submit:
				att_doc.submit()
		else:
			att_doc = frappe.new_doc("Attendance")
			att_doc.employee = employee
			att_doc.attendance_date = log_date
			att_doc.company = frappe.db.get_value("Employee", employee, "company")
			att_doc.status = status
			att_doc.attendance_source = "Timesheet"
			att_doc.working_hours = hours
			att_doc.overtime_type = ot_type
			att_doc.actual_overtime_duration = ot_hours
			att_doc.save(ignore_permissions=True)
			if auto_submit:
				att_doc.submit()

def cancel_linked_attendance(doc):
	"""Cancels/deletes attendance records generated by this timesheet upon timesheet cancellation."""
	employee = doc.employee
	if not employee:
		return

	# Group log dates
	log_dates = {getdate(row.from_time) for row in doc.time_logs}
	if not log_dates:
		return

	# Find Attendance records marked as 'Timesheet' on those dates for the employee
	attendances = frappe.get_all(
		"Attendance",
		filters={
			"employee": employee,
			"attendance_date": ["in", list(log_dates)],
			"attendance_source": "Timesheet",
			"docstatus": ["<", 2]
		},
		fields=["name", "docstatus"]
	)

	for att in attendances:
		att_doc = frappe.get_doc("Attendance", att.name)
		if att_doc.docstatus == 1:
			att_doc.cancel()
		att_doc.delete(ignore_permissions=True)


def is_holiday(employee, date):
	"""Checks if a date is a holiday in the employee's Holiday List."""
	holiday_list = get_holiday_list_for_employee(employee)
	if not holiday_list:
		return False
		
	return bool(frappe.db.exists("Holiday", {"parent": holiday_list, "holiday_date": date}))

def get_employees_holidays(employees, start_date, end_date):
	"""Batch fetches holidays for multiple employees within a date range."""
	emp_holidays = {}
	holiday_list_to_employees = {}
	for emp in employees:
		h_list = get_holiday_list_for_employee(emp)
		if h_list:
			holiday_list_to_employees.setdefault(h_list, []).append(emp)
		else:
			emp_holidays[emp] = set()

	for h_list, emps in holiday_list_to_employees.items():
		Holiday = frappe.qb.DocType("Holiday")
		query = (
			frappe.qb.from_(Holiday)
			.select(Holiday.holiday_date)
			.where(Holiday.parent == h_list)
			.where(Holiday.holiday_date.between(start_date, end_date))
		)
		holidays = {getdate(h.holiday_date) for h in query.run(as_dict=True)}
		for emp in emps:
			emp_holidays[emp] = holidays

	return emp_holidays

def get_employees_leaves(employees, start_date, end_date):
	"""Batch fetches leave applications for multiple employees within a date range."""
	LeaveApplication = frappe.qb.DocType("Leave Application")
	query = (
		frappe.qb.from_(LeaveApplication)
		.select(
			LeaveApplication.employee, 
			LeaveApplication.leave_type, 
			LeaveApplication.from_date, 
			LeaveApplication.to_date, 
			LeaveApplication.half_day, 
			LeaveApplication.half_day_date
		)
		.where(LeaveApplication.employee.isin(list(employees)))
		.where(LeaveApplication.docstatus == 1)
		.where((LeaveApplication.from_date <= end_date) & (LeaveApplication.to_date >= start_date))
	)
	leaves = query.run(as_dict=True)
	
	emp_leaves = {emp: {} for emp in employees}
	for l in leaves:
		emp = l.employee
		if emp not in emp_leaves:
			continue
		curr_date = getdate(max(l.from_date, getdate(start_date)))
		end_curr = getdate(min(l.to_date, getdate(end_date)))
		while curr_date <= end_curr:
			is_half = bool(l.half_day and l.half_day_date == curr_date)
			existing = emp_leaves[emp].get(curr_date)
			if not existing or (existing[1] and not is_half):
				emp_leaves[emp][curr_date] = (l.leave_type, is_half)
			curr_date = getdate(add_days(curr_date, 1))
			
	return emp_leaves

def get_employees_logged_hours(employees, start_date, end_date):
	"""Batch fetches standard (non-overtime) hours logged in timesheets for employees."""
	TimesheetDetail = frappe.qb.DocType("Timesheet Detail")
	Timesheet = frappe.qb.DocType("Timesheet")
	ActivityType = frappe.qb.DocType("Activity Type")

	query = (
		frappe.qb.from_(TimesheetDetail)
		.join(Timesheet)
		.on(TimesheetDetail.parent == Timesheet.name)
		.join(ActivityType)
		.on(TimesheetDetail.activity_type == ActivityType.name)
		.select(Timesheet.employee, TimesheetDetail.from_time, TimesheetDetail.hours)
		.where(Timesheet.employee.isin(list(employees)))
		.where(Timesheet.docstatus == 1)
		.where(TimesheetDetail.from_time.between(str(start_date) + " 00:00:00", str(end_date) + " 23:59:59"))
		.where((ActivityType.overtime_type.isnull()) | (ActivityType.overtime_type == ""))
	)
	details = query.run(as_dict=True)
	
	emp_hours = {emp: {} for emp in employees}
	for d in details:
		emp = d.employee
		if emp not in emp_hours:
			continue
		log_date = getdate(d.from_time)
		emp_hours[emp][log_date] = emp_hours[emp].get(log_date, 0.0) + d.hours
		
	return emp_hours

def get_leave_details(employee, date):
	"""Returns (leave_type, is_half_day) if employee is on leave on this date."""
	leaves = frappe.get_all(
		"Leave Application",
		filters={
			"employee": employee,
			"docstatus": 1,
			"from_date": ("<=", date),
			"to_date": (">=", date)
		},
		fields=["leave_type", "half_day", "half_day_date"]
	)
	if leaves:
		leave = leaves[0]
		is_half = bool(leave.half_day and leave.half_day_date == date)
		return leave.leave_type, is_half
	return None, False

def daterange(start_date, end_date):
	"""Generates date objects from start_date to end_date inclusive."""
	curr = getdate(start_date)
	end = getdate(end_date)
	while curr <= end:
		yield curr
		curr = getdate(add_days(curr, 1))

def validate_approval_permission_on_change(doc):
	"""Prevents unauthorized employees from approving or rejecting timesheets from backend form views."""
	if not doc.get("workflow_state"):
		return

	if not doc.is_new() and doc.has_value_changed("workflow_state"):
		old_doc = doc.get_doc_before_save()
		old_state = old_doc.get("workflow_state") if old_doc else None

		# If transitioning from Pending Approval to Approved or Draft (Rejected)
		if old_state == "Pending Approval" and doc.workflow_state in ["Approved", "Draft"]:
			from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api import is_timesheet_approver
			if not is_timesheet_approver(doc, frappe.session.user):
				frappe.throw(
					_("Only the reporting manager, department approver, or HR/System Manager can Approve or Reject this timesheet."),
					title=_("Approval Not Authorized")
				)

