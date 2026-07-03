import frappe
from frappe import _
from frappe.utils import getdate, today, add_months

def validate_timesheet(doc, method):
	validate_date_locks(doc)
	validate_overtime_eligibility(doc)
	validate_daily_limits(doc)

def on_timesheet_submit(doc, method):
	generate_attendance(doc)

def on_timesheet_cancel(doc, method):
	cancel_linked_attendance(doc)

def validate_date_locks(doc):
	"""Enforces future dates block and previous months locking (with role bypass)."""
	current_today = getdate(today())
	user_roles = frappe.get_roles()
	is_manager = "HR Manager" in user_roles or "System Manager" in user_roles

	first_day_of_current_month = current_today.replace(day=1)

	for row in doc.time_logs:
		log_date = getdate(row.from_time)
		if log_date > current_today:
			frappe.throw(_("Row #{0}: Timesheet entries for future dates are not allowed (Date: {1})").format(row.idx, log_date))

		if log_date < first_day_of_current_month and not is_manager:
			frappe.throw(_("Row #{0}: Timesheet edits for previous months are locked out (Date: {1})").format(row.idx, log_date))

def validate_overtime_eligibility(doc):
	"""Only allows overtime logging if employee is on a timesheet-based salary slip assignment."""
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
			
			eligible = False
			if assignment:
				salary_structure = assignment[0].salary_structure
				eligible = frappe.db.get_value("Salary Structure", salary_structure, "salary_slip_based_on_timesheet")
				
			if not eligible:
				frappe.throw(
					_("Row #{0}: Overtime activity {1} is only allowed for employees with 'Salary Slip Based on Timesheet' active in their Salary Structure on {2}")
					.format(row.idx, row.activity_type, log_date)
				)

def validate_daily_limits(doc):
	"""Validates daily standard working hours and absolute max working hours against other timesheets."""
	employee = doc.employee
	if not employee:
		return

	# Load limits from settings
	standard_working_hours = frappe.db.get_single_value("HR Settings", "standard_working_hours") or 8.0
	max_hours_limit = frappe.db.get_single_value("Payroll Settings", "max_working_hours_against_timesheet") or 12.0

	# Group log rows in this timesheet by date
	daily_logs = {}
	for row in doc.time_logs:
		log_date = getdate(row.from_time).strftime("%Y-%m-%d")
		is_ot = bool(frappe.db.get_value("Activity Type", row.activity_type, "overtime_type"))
		daily_logs.setdefault(log_date, {"standard": 0.0, "total": 0.0})
		daily_logs[log_date]["total"] += row.hours
		if not is_ot:
			daily_logs[log_date]["standard"] += row.hours

	for log_date_str, hours in daily_logs.items():
		log_date = getdate(log_date_str)
		
		# Fetch other logs for this date from the DB (excluding current timesheet if it exists)
		filters = {
			"employee": employee,
			"docstatus": ["<", 2]
		}
		if doc.name:
			filters["name"] = ["!=", doc.name]
			
		other_timesheets = frappe.get_all("Timesheet", filters=filters, pluck="name")
		
		other_standard = 0.0
		other_total = 0.0
		
		if other_timesheets:
			details = frappe.get_all(
				"Timesheet Detail",
				filters={
					"parent": ["in", other_timesheets],
					"from_time": ("between", [log_date_str + " 00:00:00", log_date_str + " 23:59:59"])
				},
				fields=["activity_type", "hours"]
			)
			for d in details:
				is_ot = bool(frappe.db.get_value("Activity Type", d.activity_type, "overtime_type"))
				other_total += d.hours
				if not is_ot:
					other_standard += d.hours

		total_standard = hours["standard"] + other_standard
		total_hours = hours["total"] + other_total

		# 1. Block if standard hours exceed HR Settings limit
		if total_standard > standard_working_hours:
			frappe.throw(
				_("On {0}, logged standard (non-overtime) hours ({1} hrs) exceed the daily standard working hours limit ({2} hrs)")
				.format(log_date_str, total_standard, standard_working_hours)
			)

		# 2. Block if total hours exceed Payroll Settings limit
		if total_hours > max_hours_limit:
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

	min_hours_full = frappe.db.get_single_value("Payroll Settings", "min_hours_for_full_day") or 8.0
	min_hours_half = frappe.db.get_single_value("Payroll Settings", "min_hours_for_half_day") or 4.0
	auto_submit = frappe.db.get_single_value("Payroll Settings", "auto_submit_attendance")
	overwrite = frappe.db.get_single_value("Payroll Settings", "overwrite_existing_attendance")

	# Group hours logged by date
	daily_hours = {}
	for row in doc.time_logs:
		log_date = getdate(row.from_time)
		daily_hours[log_date] = daily_hours.get(log_date, 0.0) + row.hours

	for log_date, hours in daily_hours.items():
		# 1. Skip holidays
		if is_holiday(employee, log_date):
			continue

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
				
			att_doc.status = status
			att_doc.attendance_source = "Timesheet"
			att_doc.working_hours = hours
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
	holiday_list = frappe.db.get_value("Employee", employee, "holiday_list")
	if not holiday_list:
		company = frappe.db.get_value("Employee", employee, "company")
		holiday_list = frappe.db.get_value("Company", company, "default_holiday_list")
	
	if not holiday_list:
		return False
		
	return bool(frappe.db.exists("Holiday", {"parent": holiday_list, "holiday_date": date}))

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
