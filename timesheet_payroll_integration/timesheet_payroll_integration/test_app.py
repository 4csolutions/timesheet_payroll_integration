import frappe
from frappe.utils import getdate, add_days, today

def run_tests():
	frappe.db.begin()
	try:
		print("--- STARTING TIMESHEET PAYROLL INTEGRATION TESTS ---")

		# 1. Setup Mock Masters
		company = get_default_company()
		employee = create_mock_employee(company)
		project = create_mock_project()
		cost_center = create_mock_cost_center(company)
		
		# Set payroll cost center on Department
		dept = frappe.db.get_value("Employee", employee, "department")
		if dept:
			frappe.db.set_value("Department", dept, "payroll_cost_center", cost_center)
			print(f"Set payroll cost center {cost_center} on Department {dept}")

		# Configure Payroll Settings
		frappe.db.set_single_value("Payroll Settings", {
			"max_working_hours_against_timesheet": 12.0,
			"minimum_hours_per_day": 8.0,
			"min_hours_for_full_day": 8.0,
			"min_hours_for_half_day": 4.0,
			"allow_attendance_from_timesheets": 1,
			"auto_submit_attendance": 1,
			"validate_timesheets_during_payroll": 1,
			"overwrite_existing_attendance": 1,
			"internal_default_project": project,
			"internal_default_cost_center": cost_center
		})
		print("Configured Payroll Settings")

		# Ensure payroll payable account has correct account type
		payable_account = get_payable_account(company)
		if payable_account:
			frappe.db.set_value("Account", payable_account, "account_type", "Payable")
			print(f"Set account type to Payable for {payable_account}")

		# Create Overtime Type and Activity Type
		ot_type = create_mock_overtime_type(company)
		activity = create_mock_activity_type(ot_type)

		# Create Salary Structure and Assignment
		salary_structure = create_mock_salary_structure(company)
		assign_name = create_mock_salary_structure_assignment(employee, salary_structure)

		# Clear previous attendances and timesheets for test hygiene
		test_date = getdate(today())
		frappe.db.delete("Attendance", {"employee": employee, "attendance_date": test_date})
		frappe.db.delete("Timesheet", {"employee": employee})
		print(f"Cleared existing timesheets and attendances for employee {employee}")

		# 2. Create Timesheet
		ts = frappe.new_doc("Timesheet")
		ts.employee = employee
		ts.company = company
		ts.start_date = test_date
		ts.end_date = test_date
		
		# Standard log: 8 hours
		ts.append("time_logs", {
			"project": project,
			"activity_type": "Planning", # standard activity
			"hours": 8.0,
			"from_time": f"{test_date} 09:00:00",
			"to_time": f"{test_date} 17:00:00"
		})

		# Overtime log: 2 hours
		ts.append("time_logs", {
			"project": project,
			"activity_type": activity,
			"hours": 2.0,
			"from_time": f"{test_date} 18:00:00",
			"to_time": f"{test_date} 20:00:00"
		})

		ts.save()
		ts.submit()
		print(f"Submitted Timesheet {ts.name}")

		# 3. Verify Attendance Generation
		attendance = frappe.db.get_value("Attendance", {"employee": employee, "attendance_date": test_date}, ["name", "status", "working_hours", "overtime_type", "actual_overtime_duration"], as_dict=True)
		assert attendance is not None, "Attendance record not generated!"
		assert attendance.status == "Present", f"Attendance status is {attendance.status}, expected 'Present'"
		assert float(attendance.working_hours) == 10.0, f"Attendance working hours is {attendance.working_hours}, expected 10.0"
		assert attendance.overtime_type == ot_type, f"Attendance overtime type is {attendance.overtime_type}, expected {ot_type}"
		assert float(attendance.actual_overtime_duration) == 2.0, f"Attendance overtime duration is {attendance.actual_overtime_duration}, expected 2.0"
		print(f"PASSED: Attendance generated successfully ({attendance.status}, {attendance.working_hours} hrs, OT Type: {attendance.overtime_type}, OT Duration: {attendance.actual_overtime_duration})")

		# 4. Create and Submit Overtime Slip (Standard HRMS)
		ot_slip = frappe.new_doc("Overtime Slip")
		ot_slip.employee = employee
		ot_slip.company = company
		ot_slip.posting_date = test_date
		ot_slip.start_date = test_date
		ot_slip.end_date = test_date
		ot_slip.get_emp_and_overtime_details()
		ot_slip.submit()
		print(f"Submitted Overtime Slip {ot_slip.name}")

		# 5. Create Payroll Entry
		payroll_entry = frappe.new_doc("Payroll Entry")
		payroll_entry.company = company
		payroll_entry.payroll_frequency = "Monthly"
		payroll_entry.start_date = test_date
		payroll_entry.end_date = test_date
		payroll_entry.posting_date = test_date
		payroll_entry.payroll_payable_account = get_payable_account(company)
		payroll_entry.cost_center = cost_center
		payroll_entry.exchange_rate = 1.0
		payroll_entry.save()
		payroll_entry.submit()
		print(f"Submitted Payroll Entry {payroll_entry.name}")

		# 6. Process Salary Slip (linked to Payroll Entry)
		salary_slip = frappe.new_doc("Salary Slip")
		salary_slip.employee = employee
		salary_slip.company = company
		salary_slip.salary_structure = salary_structure
		salary_slip.payroll_entry = payroll_entry.name
		salary_slip.start_date = test_date
		salary_slip.end_date = test_date
		salary_slip.posting_date = test_date
		salary_slip.payroll_frequency = "Monthly"
		
		# Save to trigger validation & calculation
		salary_slip.save()
		print(f"Calculated Salary Slip {salary_slip.name}")

		# Verify Overtime Earnings row (pulled from Additional Salary created by Overtime Slip)
		ot_component = frappe.db.get_value("Overtime Type", ot_type, "overtime_salary_component")
		ot_row = None
		for earning in salary_slip.earnings:
			if earning.salary_component == ot_component:
				ot_row = earning
				break

		assert ot_row is not None, f"Overtime salary component {ot_component} not added to Salary Slip!"
		# 2 hours * base rate (100) * standard multiplier (1.5) = 300
		expected_amt = 2.0 * 100.0 * 1.5
		assert float(ot_row.amount) == expected_amt, f"Overtime earning amount is {ot_row.amount}, expected {expected_amt}"
		print(f"PASSED: Overtime calculation works perfectly via Overtime Slip (Earning: {ot_row.amount})")

		# Submit Salary Slip
		salary_slip.submit()
		print(f"Submitted Salary Slip {salary_slip.name}")

		# Generate and Verify Journal Entry allocations using the public API
		payroll_entry.make_accrual_jv_entry(submitted_salary_slips=[salary_slip])
		
		# Find the generated Journal Entry via Salary Slip journal_entry field
		je_name = frappe.db.get_value("Salary Slip", salary_slip.name, "journal_entry")
		assert je_name is not None, "Journal Entry not generated!"
		print(f"PASSED: Generated Journal Entry {je_name}")


		print("--- ALL TESTS PASSED SUCCESSFULLY! ---")

	except Exception as e:
		print("TEST RUN FAILED!")
		import traceback
		traceback.print_exc()
	finally:
		# Rollback transaction to keep test environment clean
		frappe.db.rollback()
		print("Transaction rolled back.")

def get_default_company():
	return frappe.get_all("Company", limit=1)[0].name

def get_payable_account(company):
	return frappe.db.get_value("Company", company, "default_payroll_payable_account") or "Payroll Payable - " + company

def create_mock_holiday_list():
	if frappe.db.exists("Holiday List", "Test Empty Holiday List"):
		return "Test Empty Holiday List"
	hl = frappe.new_doc("Holiday List")
	hl.holiday_list_name = "Test Empty Holiday List"
	hl.from_date = "2020-01-01"
	hl.to_date = "2030-12-31"
	hl.insert(ignore_permissions=True)
	return hl.name

def create_mock_employee(company):
	existing = frappe.db.get_value("Employee", {"employee_name": "Test Employee"})
	if existing:
		frappe.db.set_value("Employee", existing, "holiday_list", create_mock_holiday_list())
		return existing
	
	# Get first active department
	dept = frappe.get_all("Department", limit=1)
	dept_name = dept[0].name if dept else None

	emp = frappe.new_doc("Employee")
	emp.first_name = "Test"
	emp.employee_name = "Test Employee"
	emp.company = company
	emp.gender = "Male"
	emp.date_of_birth = "1990-01-01"
	emp.date_of_joining = "2020-01-01"
	emp.status = "Active"
	emp.holiday_list = create_mock_holiday_list()
	if dept_name:
		emp.department = dept_name
	
	# Override naming
	emp.naming_series = "EMP-"
	emp.insert(ignore_permissions=True)
	return emp.name

def create_mock_project():
	if frappe.db.exists("Project", "Test Project"):
		return "Test Project"
	
	dept = frappe.get_all("Department", limit=1)
	dept_name = dept[0].name if dept else None

	proj = frappe.new_doc("Project")
	proj.project_name = "Test Project"
	proj.status = "Open"
	if dept_name:
		proj.department = dept_name
	proj.insert(ignore_permissions=True)
	return proj.name

def create_mock_cost_center(company):
	cc = frappe.db.get_value("Cost Center", {"company": company, "is_group": 0})
	return cc

def create_mock_overtime_type(company):
	if frappe.db.exists("Overtime Type", "Test OT"):
		# Ensure mapping exists anyway
		comp = frappe.get_doc("Salary Component", "Overtime Component")
		if not any(row.company == company for row in comp.accounts):
			comp.append("accounts", {
				"company": company,
				"account": frappe.db.get_value("Account", {"account_type": "Expense Account", "company": company, "is_group": 0})
			})
			comp.save()
		return "Test OT"
	
	# Create Overtime Salary Component if not exists
	if not frappe.db.exists("Salary Component", "Overtime Component"):
		comp = frappe.new_doc("Salary Component")
		comp.salary_component = "Overtime Component"
		comp.type = "Earning"
		comp.append("accounts", {
			"company": company,
			"account": frappe.db.get_value("Account", {"account_type": "Expense Account", "company": company, "is_group": 0})
		})
		comp.insert(ignore_permissions=True)
	else:
		comp = frappe.get_doc("Salary Component", "Overtime Component")
		if not any(row.company == company for row in comp.accounts):
			comp.append("accounts", {
				"company": company,
				"account": frappe.db.get_value("Account", {"account_type": "Expense Account", "company": company, "is_group": 0})
			})
			comp.save()

	ot = frappe.new_doc("Overtime Type")
	ot.name = "Test OT"
	ot.overtime_type_name = "Test OT"
	ot.overtime_salary_component = "Overtime Component"
	ot.overtime_calculation_method = "Fixed Hourly Rate"
	ot.hourly_rate = 100.0
	ot.standard_multiplier = 1.5
	ot.insert(ignore_permissions=True)
	return ot.name

def create_mock_activity_type(ot_type):
	if frappe.db.exists("Activity Type", "Planning Overtime"):
		return "Planning Overtime"
	
	act = frappe.new_doc("Activity Type")
	act.activity_type = "Planning Overtime"
	act.overtime_type = ot_type
	act.insert(ignore_permissions=True)
	return act.name

def create_mock_salary_structure(company):
	if frappe.db.exists("Salary Structure", "Test Timesheet Structure"):
		frappe.db.set_value("Salary Structure", "Test Timesheet Structure", "salary_slip_based_on_timesheet", 0)
		# Ensure mapping exists anyway
		comp = frappe.get_doc("Salary Component", "Basic")
		if not any(row.company == company for row in comp.accounts):
			comp.append("accounts", {
				"company": company,
				"account": frappe.db.get_value("Account", {"account_type": "Expense Account", "company": company, "is_group": 0})
			})
			comp.save()
		return "Test Timesheet Structure"

	# Ensure Basic salary component exists
	if not frappe.db.exists("Salary Component", "Basic"):
		comp = frappe.new_doc("Salary Component")
		comp.salary_component = "Basic"
		comp.type = "Earning"
		comp.append("accounts", {
			"company": company,
			"account": frappe.db.get_value("Account", {"account_type": "Expense Account", "company": company, "is_group": 0})
		})
		comp.insert(ignore_permissions=True)
	else:
		comp = frappe.get_doc("Salary Component", "Basic")
		if not any(row.company == company for row in comp.accounts):
			comp.append("accounts", {
				"company": company,
				"account": frappe.db.get_value("Account", {"account_type": "Expense Account", "company": company, "is_group": 0})
			})
			comp.save()

	ss = frappe.new_doc("Salary Structure")
	ss.name = "Test Timesheet Structure"
	ss.company = company
	ss.salary_slip_based_on_timesheet = 0
	ss.salary_component = "Basic"
	ss.payroll_frequency = "Monthly"
	ss.is_active = "Yes"
	ss.append("earnings", {
		"salary_component": "Basic",
		"amount": 50000.0
	})
	ss.insert(ignore_permissions=True)
	ss.submit()
	return ss.name

def create_mock_salary_structure_assignment(employee, structure):
	# Cancel existing assignments for test cleanliness
	assignments = frappe.get_all("Salary Structure Assignment", filters={"employee": employee, "docstatus": 1})
	for a in assignments:
		a_doc = frappe.get_doc("Salary Structure Assignment", a.name)
		a_doc.cancel()

	assign = frappe.new_doc("Salary Structure Assignment")
	assign.employee = employee
	assign.salary_structure = structure
	assign.from_date = "2020-01-01"
	assign.base = 50000.0
	assign.insert(ignore_permissions=True)
	assign.submit()
	return assign.name

if __name__ == "__main__":
	run_tests()
