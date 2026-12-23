import frappe
from frappe import _
from frappe.utils import date_diff, flt, format_date, getdate
from hrms.payroll.doctype.payroll_entry.payroll_entry import PayrollEntry
from hrms.utils.holiday_list import (
	clip_holiday_list_ranges,
	get_holiday_list_ranges_for_employees,
	get_holidays_in_ranges_map,
)

class CustomPayrollEntry(PayrollEntry):
	def before_submit(self):
		super().before_submit()
		self.validate_timesheet_coverage()

	def on_submit(self):
		super().on_submit()
		self.lock_timesheets()

	def on_cancel(self):
		super().on_cancel()
		self.unlock_timesheets()

	@frappe.whitelist()
	def get_employees_with_unmarked_attendance(self) -> list[dict] | None:
		"""Counts only submitted Attendance on non-holiday payroll days so holiday attendance
		cannot mask unmarked working days."""
		if not self.validate_attendance:
			return

		employees = [emp.employee for emp in self.employees]
		if not employees:
			return []

		unmarked_attendance = []
		employee_details = {record.name: record for record in self.get_employee_and_attendance_details()}
		holiday_list_ranges = get_holiday_list_ranges_for_employees(
			{name: details.company for name, details in employee_details.items()},
			self.start_date,
			self.end_date,
		)

		payroll_dates = {}
		for employee, details in employee_details.items():
			payroll_dates[employee] = self.get_payroll_dates_for_employee(details)
			holiday_list_ranges[employee] = clip_holiday_list_ranges(
				holiday_list_ranges.get(employee, []), *payroll_dates[employee]
			)

		holidays = get_holidays_in_ranges_map(holiday_list_ranges)

		Attendance = frappe.qb.DocType("Attendance")
		attendance_rows = (
			frappe.qb.from_(Attendance)
			.select(Attendance.employee, Attendance.attendance_date)
			.where(Attendance.employee.isin(employees))
			.where(Attendance.attendance_date.between(self.start_date, self.end_date))
			.where(Attendance.docstatus == 1)
		).run(as_dict=True)

		attendance_dates_map = {}
		for row in attendance_rows:
			attendance_dates_map.setdefault(row.employee, set()).add(getdate(row.attendance_date))

		for emp in self.employees:
			details = employee_details.get(emp.employee)
			if not details:
				continue

			start_date, end_date = payroll_dates[emp.employee]
			start_dt, end_dt = getdate(start_date), getdate(end_date)
			payroll_days = date_diff(end_dt, start_dt) + 1

			holiday_dates = {getdate(h.holiday_date) for h in holidays.get(emp.employee, [])}
			marked_working_days = {
				att_date
				for att_date in attendance_dates_map.get(emp.employee, set())
				if start_dt <= att_date <= end_dt and att_date not in holiday_dates
			}
			unmarked_days = payroll_days - (len(holiday_dates) + len(marked_working_days))

			if unmarked_days > 0:
				unmarked_attendance.append(
					{
						"employee": emp.employee,
						"employee_name": emp.employee_name,
						"unmarked_days": unmarked_days,
					}
				)

		return unmarked_attendance

	def lock_timesheets(self):
		"""Transitions all submitted timesheets for this period/employees to 'Payroll Locked' state."""
		employees = [emp_row.employee for emp_row in self.employees]
		if not employees:
			return

		workflow_name = frappe.db.get_value("Workflow", {"document_type": "Timesheet", "is_active": 1}, "name")
		filters = {
			"employee": ["in", employees],
			"docstatus": 1,
			"start_date": [">=", self.start_date],
			"end_date": ["<=", self.end_date]
		}
		if workflow_name:
			filters["workflow_state"] = "Approved"
		else:
			filters["status"] = "Submitted"
			
		timesheets = frappe.get_all("Timesheet", filters=filters, pluck="name")
		if not timesheets:
			return

		from frappe.model.workflow import apply_workflow
		for name in timesheets:
			doc = frappe.get_doc("Timesheet", name)
			if workflow_name:
				try:
					apply_workflow(doc, "Lock Payroll")
				except Exception:
					doc.db_set("workflow_state", "Payroll Locked")
					doc.db_set("status", "Payslip")
			else:
				doc.status = "Payroll Locked"
				doc.save(ignore_permissions=True)

	def unlock_timesheets(self):
		"""Transitions timesheets in 'Payroll Locked' back to 'Approved' when payroll is cancelled."""
		employees = [emp_row.employee for emp_row in self.employees]
		if not employees:
			return

		workflow_name = frappe.db.get_value("Workflow", {"document_type": "Timesheet", "is_active": 1}, "name")
		filters = {
			"employee": ["in", employees],
			"docstatus": 1,
			"start_date": [">=", self.start_date],
			"end_date": ["<=", self.end_date]
		}
		if workflow_name:
			filters["workflow_state"] = "Payroll Locked"
		else:
			filters["status"] = "Payroll Locked"
			
		timesheets = frappe.get_all("Timesheet", filters=filters, pluck="name")
		if not timesheets:
			return

		from frappe.model.workflow import apply_workflow
		for name in timesheets:
			doc = frappe.get_doc("Timesheet", name)
			if workflow_name:
				try:
					apply_workflow(doc, "Unlock Payroll")
				except Exception:
					doc.db_set("workflow_state", "Approved")
					doc.db_set("status", "Submitted")
			else:
				doc.status = "Submitted"
				doc.save(ignore_permissions=True)

	def validate_timesheet_coverage(self):
		"""Validates timesheet coverage for all employees in the payroll batch before submission."""
		if not frappe.db.get_single_value("Payroll Settings", "validate_timesheets_during_payroll"):
			return

		from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import (
			get_employees_holidays,
			get_employees_leaves,
			get_employees_logged_hours,
			daterange
		)

		minimum_hours_per_day = frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0
		missing_records = []

		employees = [emp_row.employee for emp_row in self.employees]
		if not employees:
			return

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
		holidays_map = get_employees_holidays(employees, self.start_date, self.end_date)
		leaves_map = get_employees_leaves(employees, self.start_date, self.end_date)
		logged_hours_map = get_employees_logged_hours(employees, self.start_date, self.end_date)

		for emp_row in self.employees:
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
			for log_date in daterange(getdate(self.start_date), getdate(self.end_date)):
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

		if missing_records:
			report_lines = []
			for r in missing_records[:20]:
				report_lines.append(
					f"- {r['employee_name']} ({r['employee']}): Date {r['date']} - Expected {r['expected']} hrs, Logged {r['logged']} hrs"
				)
			
			if len(missing_records) > 20:
				report_lines.append(f"... and {len(missing_records) - 20} more dates.")

			msg = "<br>".join(report_lines)
			frappe.throw(
				title=_("Timesheet Coverage Validation Failed"),
				msg=f"The following employees have incomplete timesheet coverage for the payroll period:<br><br>{msg}<br><br>"
					f"Please complete all timesheet submissions before proceeding, or disable 'Validate Timesheets During Payroll' in Payroll Settings."
			)

	def make_journal_entry(self, accounts, *args, **kwargs):
		"""Overrides standard make_journal_entry to split salary expense debits by project and cost center."""
		submitted_slips = kwargs.get("submitted_salary_slips") or self.get_submitted_salary_slips()
		if not submitted_slips:
			return super().make_journal_entry(accounts, *args, **kwargs)

		# Check once if Department is configured as an Accounting Dimension on Journal Entry Account
		has_department_dimension = frappe.db.has_column("Journal Entry Account", "department")

		# Get configuration defaults
		default_project = frappe.db.get_single_value("Payroll Settings", "internal_default_project")
		default_cost_center = frappe.db.get_single_value("Payroll Settings", "internal_default_cost_center")
		minimum_hours_per_day = frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0

		# 1. Compile list of overtime salary components and map components to Overtime Types
		overtime_types_data = frappe.get_all("Overtime Type", fields=["name", "overtime_salary_component"])
		comp_to_ot_types = {}
		for ot in overtime_types_data:
			if ot.overtime_salary_component:
				comp_to_ot_types.setdefault(ot.overtime_salary_component, []).append(ot.name)
		overtime_components = list(comp_to_ot_types.keys())

		# 2. Re-map accounts list: Separate non-expense rows (credits, payables, clearings, deductions)
		non_expense_accounts = []
		expense_accounts_set = set()

		# Determine salary component expense accounts to identify which debit rows to remove/replace
		salary_components = frappe.get_all("Salary Component", pluck="name")
		comp_accounts = {}
		for c in salary_components:
			acc = self.get_salary_component_account(c)
			if acc:
				comp_accounts[c] = acc

		for row in accounts:
			is_debit = flt(row.get("debit_in_account_currency", 0.0)) > 0
			if not is_debit:
				if not row.get("project"):
					row["project"] = self.project or default_project
				non_expense_accounts.append(row)
			else:
				expense_accounts_set.add(row.get("account"))

		new_debit_accounts = []

		# Bulk pre-resolve slip metadata and structures to optimize DB queries
		slips_list = []
		for s in submitted_slips:
			slips_list.append(frappe.get_doc("Salary Slip", s if isinstance(s, str) else s.name))
		
		employees_list = list(set(s.employee for s in slips_list))
		
		# Fetch all Employee details in bulk
		employees_data = {
			emp.name: emp
			for emp in frappe.get_all(
				"Employee",
				filters={"name": ["in", employees_list]},
				fields=["name", "payroll_cost_center", "department", "company"]
			)
		}
		
		# Fetch Project details in bulk
		all_projects = frappe.get_all("Project", fields=["name", "cost_center", "department"])
		project_cc_map = {p.name: p.cost_center for p in all_projects if p.cost_center}
		project_dept_map = {p.name: p.department for p in all_projects if p.department}

		# Fetch all Departments in bulk
		dept_names = list(set(emp.department for emp in employees_data.values() if emp.department))
		project_depts = [p.department for p in all_projects if p.department]
		all_dept_names = list(set(dept_names + project_depts))
		
		departments_data = {}
		if all_dept_names:
			departments_data = {
				d.name: d.payroll_cost_center
				for d in frappe.get_all("Department", filters={"name": ["in", all_dept_names]}, fields=["name", "payroll_cost_center"])
				if d.payroll_cost_center
			}

		# Fetch all timesheet details in bulk
		ts_details_map = {}
		if employees_list:
			TimesheetDetail = frappe.qb.DocType("Timesheet Detail")
			Timesheet = frappe.qb.DocType("Timesheet")
			ActivityType = frappe.qb.DocType("Activity Type")
			query = (
				frappe.qb.from_(TimesheetDetail)
				.join(Timesheet)
				.on(TimesheetDetail.parent == Timesheet.name)
				.join(ActivityType)
				.on(TimesheetDetail.activity_type == ActivityType.name)
				.select(
					Timesheet.employee, TimesheetDetail.from_time, TimesheetDetail.hours, 
					TimesheetDetail.project, ActivityType.overtime_type, TimesheetDetail.name.as_("detail_name")
				)
				.where(Timesheet.employee.isin(employees_list))
				.where(Timesheet.docstatus == 1)
				.where(TimesheetDetail.from_time.between(str(self.start_date) + " 00:00:00", str(self.end_date) + " 23:59:59"))
			)
			all_ts_details = query.run(as_dict=True)
			for d in all_ts_details:
				ts_details_map.setdefault(d.employee, []).append(d)

		# Fetch all attendance records and holidays in bulk for standard working days calculation
		from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import get_employees_holidays

		holidays_map = get_employees_holidays(employees_list, self.start_date, self.end_date) if employees_list else {}
		attendance_map = {}
		if employees_list:
			attendances = frappe.get_all(
				"Attendance",
				filters={
					"employee": ["in", employees_list],
					"docstatus": 1,
					"attendance_date": ["between", [self.start_date, self.end_date]],
					"status": ["in", ["Present", "Half Day", "Work From Home"]]
				},
				fields=["employee", "attendance_date", "status"]
			)
			for att in attendances:
				attendance_map.setdefault(att.employee, []).append(att)

		for slip in slips_list:
			employee = slip.employee
			start_date = slip.start_date
			end_date = slip.end_date

			# Resolve base cost centers from bulk-loaded data
			emp_info = employees_data.get(employee)
			emp_cc = emp_info.payroll_cost_center if emp_info else None
			dept = emp_info.department if emp_info else None
			dept_cc = departments_data.get(dept) if dept else None

			# Filter timesheet details in-memory for this employee and period
			all_emp_details = ts_details_map.get(employee, [])
			ts_details = [
				d for d in all_emp_details
				if getdate(d.from_time) >= getdate(start_date) and getdate(d.from_time) <= getdate(end_date)
			]

			standard_logs = []
			overtime_logs = []
			
			for log in ts_details:
				if log.overtime_type:
					overtime_logs.append(log)
				else:
					standard_logs.append(log)

			# Calculate Standard Ratios using batched attendance (excluding holiday overtime attendance)
			emp_atts = attendance_map.get(employee, [])
			emp_holidays = holidays_map.get(employee, set())
			attendance_days = 0.0
			for att in emp_atts:
				att_date = getdate(att.attendance_date)
				if att_date >= getdate(start_date) and att_date <= getdate(end_date):
					if att_date in emp_holidays:
						continue
					if att.status == "Half Day":
						attendance_days += 0.5
					else:
						attendance_days += 1.0

			expected_working_hours = attendance_days * minimum_hours_per_day

			standard_project_hours = {}
			total_logged_standard = 0.0
			for log in standard_logs:
				proj = log.project or default_project
				standard_project_hours[proj] = standard_project_hours.get(proj, 0.0) + log.hours
				total_logged_standard += log.hours

			standard_ratios = {}
			sum_standard_ratios = 0.0
			if expected_working_hours > 0:
				for proj, hours in standard_project_hours.items():
					ratio = hours / expected_working_hours
					standard_ratios[proj] = ratio
					sum_standard_ratios += ratio

				if sum_standard_ratios > 1.0:
					for proj in standard_ratios:
						standard_ratios[proj] = standard_ratios[proj] / sum_standard_ratios
					sum_standard_ratios = 1.0

			# Allocate each Earning component
			for earning in slip.earnings:
				comp_name = earning.salary_component
				comp_amount = flt(earning.amount)
				if comp_amount <= 0:
					continue

				account = comp_accounts.get(comp_name) or self.get_salary_component_account(comp_name)
				if not account:
					continue

				is_ot = comp_name in overtime_components
				comp_ot_project_hours = {}
				
				if is_ot:
					# Calculate ratios using only timesheet logs with the matching overtime type
					matching_ot_types = comp_to_ot_types.get(comp_name, [])
					comp_ot_logs = [log for log in overtime_logs if log.overtime_type in matching_ot_types]
					
					comp_total_logged_ot = 0.0
					for log in comp_ot_logs:
						proj = log.project or default_project
						comp_ot_project_hours[proj] = comp_ot_project_hours.get(proj, 0.0) + log.hours
						comp_total_logged_ot += log.hours
						
					ratios = {}
					if comp_total_logged_ot > 0:
						for proj, hours in comp_ot_project_hours.items():
							ratios[proj] = hours / comp_total_logged_ot
					
					sum_allocated_ratio = 1.0
				else:
					ratios = standard_ratios
					sum_allocated_ratio = sum_standard_ratios
				
				allocated_rows = []
				for proj, ratio in ratios.items():
					proj_cc = project_cc_map.get(proj) if proj else None
					proj_dept = project_dept_map.get(proj) if proj else None
					proj_dept_cc = departments_data.get(proj_dept) if proj_dept else None

					is_overhead_project = (default_project and proj == default_project) or not proj_dept
					if is_overhead_project:
						resolved_dept = dept
						resolved_cc = emp_cc or dept_cc or proj_cc or default_cost_center
					else:
						resolved_dept = proj_dept or dept
						resolved_cc = emp_cc or proj_dept_cc or proj_cc or dept_cc or default_cost_center
					
					if not resolved_cc:
						frappe.throw(
							_("Could not resolve Cost Center for Employee {0} (Earning Component: {1}). "
							  "Configure a default Cost Center in Employee, Department, or Payroll Settings.")
							.format(employee, comp_name)
						)

					allocated_amt = comp_amount * ratio
					allocated_rows.append({
						"project": proj,
						"cost_center": resolved_cc,
						"department": resolved_dept,
						"ratio": ratio,
						"amount": allocated_amt,
						"standard_hours": 0.0 if is_ot else (standard_project_hours.get(proj, 0.0) or 0.0),
						"overtime_hours": (comp_ot_project_hours.get(proj, 0.0) or 0.0) if is_ot else 0.0
					})

				if not is_ot and sum_allocated_ratio < 1.0:
					resolved_cc = emp_cc or dept_cc or default_cost_center
					if not resolved_cc:
						frappe.throw(
							_("Could not resolve default Cost Center for Employee {0} (Earning Component: {1}). "
							  "Configure a default Cost Center in Employee, Department, or Payroll Settings.")
							.format(employee, comp_name)
						)

					remainder_ratio = 1.0 - sum_allocated_ratio
					allocated_amt = comp_amount * remainder_ratio
					allocated_rows.append({
						"project": default_project,
						"cost_center": resolved_cc,
						"department": dept,
						"ratio": remainder_ratio,
						"amount": allocated_amt,
						"standard_hours": 0.0,
						"overtime_hours": 0.0
					})

				for item in allocated_rows:
					if flt(item["amount"]) <= 0:
						continue
					
					row = {
						"account": account,
						"debit_in_account_currency": flt(item["amount"]),
						"cost_center": item["cost_center"],
						"project": item["project"],
					}
					if has_department_dimension and item.get("department"):
						row["department"] = item["department"]
					new_debit_accounts.append(row)

		final_accounts = non_expense_accounts + new_debit_accounts
		je = super().make_journal_entry(final_accounts, *args, **kwargs)
		return je

	def get_submitted_salary_slips(self):
		return frappe.get_all(
			"Salary Slip",
			filters={"payroll_entry": self.name, "docstatus": 1},
			fields=["name"]
		)

	def get_salary_component_account(self, component):
		return frappe.db.get_value("Salary Component Account", {"parent": component, "company": self.company}, "account")

def get_attendance_days(employee, start_date, end_date):
	attendances = frappe.get_all(
		"Attendance",
		filters={
			"employee": employee,
			"docstatus": 1,
			"attendance_date": ["between", [start_date, end_date]],
			"status": ["in", ["Present", "Half Day", "Work From Home"]]
		},
		fields=["status"]
	)
	days = 0.0
	for att in attendances:
		if att.status == "Half Day":
			days += 0.5
		else:
			days += 1.0
	return days
