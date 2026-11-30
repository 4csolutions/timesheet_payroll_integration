import frappe
from frappe import _
from frappe.utils import getdate, add_days, today, flt
from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import (
	get_employees_holidays,
	get_employees_leaves,
	get_employees_logged_hours,
	daterange
)

def send_weekly_timesheet_reminders():
	"""Scheduler task to send email reminders to employees with missing standard hours in the previous week."""
	current_today = getdate(today())
	
	# Determine previous week (Monday to Sunday)
	# weekday() is 0 for Monday, 6 for Sunday
	days_to_last_monday = current_today.weekday() + 7
	previous_week_start = add_days(current_today, -days_to_last_monday)
	previous_week_end = add_days(previous_week_start, 6)

	minimum_hours_per_day = flt(frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0)
	
	active_employees = frappe.get_all(
		"Employee",
		filters={"status": "Active"},
		fields=["name", "employee_name", "date_of_joining", "relieving_date", "user_id"]
	)

	incomplete_employees = []
	employees_to_check = [emp.name for emp in active_employees if emp.user_id]
	if not employees_to_check:
		return

	# Batch load holidays, leaves, and logged timesheet hours
	holidays_map = get_employees_holidays(employees_to_check, previous_week_start, previous_week_end)
	leaves_map = get_employees_leaves(employees_to_check, previous_week_start, previous_week_end)
	logged_hours_map = get_employees_logged_hours(employees_to_check, previous_week_start, previous_week_end)

	for emp in active_employees:
		if not emp.user_id:
			continue

		joining_date = getdate(emp.date_of_joining) if emp.date_of_joining else None
		relieving_date = getdate(emp.relieving_date) if emp.relieving_date else None

		emp_holidays = holidays_map.get(emp.name, set())
		emp_leaves = leaves_map.get(emp.name, {})
		emp_logged = logged_hours_map.get(emp.name, {})

		expected_days = 0
		for log_date in daterange(previous_week_start, previous_week_end):
			if joining_date and log_date < joining_date:
				continue
			if relieving_date and log_date > relieving_date:
				continue
			if log_date in emp_holidays:
				continue
			
			leave_info = emp_leaves.get(log_date)
			is_half_day = False
			if leave_info:
				if not leave_info[1]: # Full leave
					continue
				is_half_day = True
				
			expected_days += 0.5 if is_half_day else 1.0

		expected_hours = flt(expected_days * minimum_hours_per_day, 2)
		if expected_hours <= 0:
			continue

		logged_hours = sum(emp_logged.values())

		if flt(logged_hours) < expected_hours:
			incomplete_employees.append({
				"employee": emp.name,
				"employee_name": emp.employee_name,
				"user_id": emp.user_id,
				"expected": expected_hours,
				"logged": logged_hours
			})

			# Send individual email reminder
			send_reminder_email(emp.user_id, emp.employee_name, previous_week_start, previous_week_end, expected_hours, logged_hours)

	# Send summary report to HR Managers
	if incomplete_employees:
		send_summary_report_to_hr(incomplete_employees, previous_week_start, previous_week_end)

def send_reminder_email(email, name, start, end, expected, logged):
	subject = _("Timesheet Submission Reminder - Action Required")
	body = f"""
		<p>Dear {name},</p>
		<p>This is a reminder that you have not logged the minimum required standard working hours for the period of <b>{start}</b> to <b>{end}</b>.</p>
		<p><b>Expected standard hours:</b> {expected} hrs<br>
		<b>Logged standard hours:</b> {logged} hrs</p>
		<p>Please log and submit your timesheet entries via the Timesheet Entry page as soon as possible.</p>
		<p>Regards,<br>HR Department</p>
	"""
	frappe.sendmail(recipients=[email], subject=subject, message=body)

def send_summary_report_to_hr(employees, start, end):
	hr_users_with_role = frappe.get_all(
		"Has Role",
		filters={"role": "HR Manager"},
		pluck="parent"
	)
	
	if not hr_users_with_role:
		return

	hr_emails = frappe.get_all(
		"User",
		filters={"name": ["in", hr_users_with_role], "enabled": 1},
		pluck="email"
	)
	if not hr_emails:
		return

	subject = _("Incomplete Timesheets Summary Report ({0} to {1})").format(start, end)
	rows = []
	for emp in employees:
		rows.append(
			f"<tr>"
			f"<td>{emp['employee_name']} ({emp['employee']})</td>"
			f"<td>{emp['expected']} hrs</td>"
			f"<td>{emp['logged']} hrs</td>"
			f"</tr>"
		)
	
	body = f"""
		<h3>Incomplete Timesheets Summary Report</h3>
		<p>Period: <b>{start}</b> to <b>{end}</b></p>
		<table border="1" style="border-collapse: collapse; width: 100%; text-align: left;">
			<thead>
				<tr style="background-color: #f2f2f2;">
					<th>Employee</th>
					<th>Expected Standard Hours</th>
					<th>Logged Standard Hours</th>
				</tr>
			</thead>
			<tbody>
				{"".join(rows)}
			</tbody>
		</table>
	"""
	frappe.sendmail(recipients=hr_emails, subject=subject, message=body)
