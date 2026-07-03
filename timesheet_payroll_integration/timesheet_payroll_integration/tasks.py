import frappe
from frappe import _
from frappe.utils import getdate, add_days, today
from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import is_holiday, get_leave_details

def send_weekly_timesheet_reminders():
	"""Scheduler task to send email reminders to employees with missing standard hours in the previous week."""
	current_today = getdate(today())
	
	# Determine previous week (Monday to Sunday)
	# weekday() is 0 for Monday, 6 for Sunday
	days_to_last_monday = current_today.weekday() + 7
	previous_week_start = add_days(current_today, -days_to_last_monday)
	previous_week_end = add_days(previous_week_start, 6)

	standard_working_hours = frappe.db.get_single_value("HR Settings", "standard_working_hours") or 8.0
	
	active_employees = frappe.get_all(
		"Employee",
		filters={"status": "Active"},
		fields=["name", "employee_name", "date_of_joining", "relieving_date", "user_id"]
	)

	incomplete_employees = []

	for emp in active_employees:
		if not emp.user_id:
			continue

		joining_date = emp.date_of_joining
		relieving_date = emp.relieving_date

		expected_days = 0
		from frappe.utils import daterange
		for log_date in daterange(previous_week_start, previous_week_end):
			if joining_date and log_date < getdate(joining_date):
				continue
			if relieving_date and log_date > getdate(relieving_date):
				continue
			if is_holiday(emp.name, log_date) or log_date.weekday() in [5, 6]:
				continue
			
			leave_type, is_half_day = get_leave_details(emp.name, log_date)
			if leave_type and not is_half_day:
				continue
				
			expected_days += 0.5 if is_half_day else 1.0

		expected_hours = expected_days * standard_working_hours
		if expected_hours <= 0:
			continue

		# Sum standard hours logged
		logged_hours = frappe.db.sql("""
			SELECT 
				SUM(d.hours)
			FROM 
				`tabTimesheet Detail` d
			INNER JOIN 
				`tabTimesheet` t ON d.parent = t.name
			INNER JOIN 
				`tabActivity Type` act ON d.activity_type = act.name
			WHERE 
				t.employee = %(employee)s
				AND t.docstatus = 1
				AND d.from_time BETWEEN %(start_date)s AND %(end_date)s
				AND (act.overtime_type IS NULL OR act.overtime_type = '')
		""", {
			"employee": emp.name,
			"start_date": str(previous_week_start) + " 00:00:00",
			"end_date": str(previous_week_end) + " 23:59:59"
		})[0][0] or 0.0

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
	hr_users = frappe.get_all("User", filters={"enabled": 1}, pluck="email")
	hr_emails = [email for email in hr_users if "HR Manager" in frappe.get_roles(email)]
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

def flt(val):
	try:
		return float(val or 0)
	except ValueError:
		return 0.0
