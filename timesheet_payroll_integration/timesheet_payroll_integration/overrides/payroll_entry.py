import frappe
from frappe import _
from frappe.utils import flt, getdate
from hrms.payroll.doctype.payroll_entry.payroll_entry import PayrollEntry

class CustomPayrollEntry(PayrollEntry):
	def before_submit(self):
		super().before_submit()
		self.validate_timesheet_coverage()

	def validate_timesheet_coverage(self):
		"""Validates timesheet coverage for all employees in the payroll batch before submission."""
		if not frappe.db.get_single_value("Payroll Settings", "validate_timesheets_during_payroll"):
			return

		from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import is_holiday, get_leave_details
		
		minimum_hours_per_day = frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0
		missing_records = []

		for emp_row in self.employees:
			employee = emp_row.employee
			joining_date, relieving_date = frappe.db.get_value("Employee", employee, ["date_of_joining", "relieving_date"])
			
			# Check each date in the period range
			from frappe.utils import daterange
			for log_date in daterange(getdate(self.start_date), getdate(self.end_date)):
				if joining_date and log_date < getdate(joining_date):
					continue
				if relieving_date and log_date > getdate(relieving_date):
					continue
				
				# Skip holidays and weekends
				if is_holiday(employee, log_date) or log_date.weekday() in [5, 6]:
					continue
				
				# Check leave
				leave_type, is_half_day = get_leave_details(employee, log_date)
				if leave_type and not is_half_day:
					continue

				expected_hrs = minimum_hours_per_day / 2.0 if is_half_day else minimum_hours_per_day

				# Query standard hours logged for this employee on this date
				logged_hrs = frappe.db.sql("""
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
					"employee": employee,
					"start_date": str(log_date) + " 00:00:00",
					"end_date": str(log_date) + " 23:59:59"
				})[0][0] or 0.0

				if flt(logged_hrs) < expected_hrs:
					missing_records.append({
						"employee": employee,
						"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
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

		# Get configuration defaults
		default_project = frappe.db.get_single_value("Payroll Settings", "internal_default_project")
		default_cost_center = frappe.db.get_single_value("Payroll Settings", "internal_default_cost_center")
		minimum_hours_per_day = frappe.db.get_single_value("Payroll Settings", "minimum_hours_per_day") or 8.0

		# 1. Compile list of overtime salary components from Overtime Types
		overtime_components = frappe.get_all("Overtime Type", pluck="overtime_salary_component")
		overtime_components = list(set(overtime_components))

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
		allocations_to_save = []

		for slip_obj in submitted_slips:
			slip = frappe.get_doc("Salary Slip", slip_obj if isinstance(slip_obj, str) else slip_obj.name)
			employee = slip.employee
			start_date = slip.start_date
			end_date = slip.end_date

			# Resolve base cost centers
			emp_cc = frappe.db.get_value("Employee", employee, "payroll_cost_center")
			dept = frappe.db.get_value("Employee", employee, "department")
			dept_cc = frappe.db.get_value("Department", dept, "payroll_cost_center") if dept else None

			# Fetch timesheet details for this employee and period
			ts_details = frappe.db.sql("""
				SELECT 
					d.hours, d.project, act.overtime_type, d.name as detail_name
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
			""", {
				"employee": employee,
				"start_date": str(start_date) + " 00:00:00",
				"end_date": str(end_date) + " 23:59:59"
			}, as_dict=True)

			standard_logs = []
			overtime_logs = []
			
			for log in ts_details:
				if log.overtime_type:
					overtime_logs.append(log)
				else:
					standard_logs.append(log)

			# Calculate Standard Ratios
			attendance_days = get_attendance_days(employee, start_date, end_date)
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

			# Calculate Overtime Ratios
			overtime_project_hours = {}
			total_logged_overtime = 0.0
			for log in overtime_logs:
				proj = log.project or default_project
				overtime_project_hours[proj] = overtime_project_hours.get(proj, 0.0) + log.hours
				total_logged_overtime += log.hours

			overtime_ratios = {}
			if total_logged_overtime > 0:
				for proj, hours in overtime_project_hours.items():
					overtime_ratios[proj] = hours / total_logged_overtime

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
				ratios = overtime_ratios if is_ot else standard_ratios
				sum_allocated_ratio = 1.0 if is_ot else sum_standard_ratios
				
				allocated_rows = []
				for proj, ratio in ratios.items():
					proj_cc = frappe.db.get_value("Project", proj, "cost_center") if proj else None
					resolved_cc = emp_cc or dept_cc or proj_cc or default_cost_center
					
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
						"ratio": ratio,
						"amount": allocated_amt,
						"standard_hours": 0.0 if is_ot else (standard_project_hours.get(proj, 0.0) or 0.0),
						"overtime_hours": (overtime_project_hours.get(proj, 0.0) or 0.0) if is_ot else 0.0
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
					new_debit_accounts.append(row)

					alloc_doc = frappe.new_doc("Payroll Cost Allocation")
					alloc_doc.payroll_entry = self.name
					alloc_doc.salary_slip = slip.name
					alloc_doc.employee = employee
					alloc_doc.salary_component = comp_name
					alloc_doc.project = item["project"]
					alloc_doc.cost_center = item["cost_center"]
					alloc_doc.standard_hours = item["standard_hours"]
					alloc_doc.overtime_hours = item["overtime_hours"]
					alloc_doc.allocation_ratio = item["ratio"]
					alloc_doc.allocated_amount = item["amount"]
					allocations_to_save.append(alloc_doc)

		final_accounts = non_expense_accounts + new_debit_accounts
		je = super().make_journal_entry(final_accounts, *args, **kwargs)

		if je:
			je_name = je if isinstance(je, str) else je.name
			for alloc in allocations_to_save:
				alloc.journal_entry = je_name
				alloc.insert(ignore_permissions=True)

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
