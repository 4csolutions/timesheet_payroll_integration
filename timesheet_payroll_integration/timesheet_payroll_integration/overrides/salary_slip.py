import frappe
from frappe.utils import getdate
from timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet import is_holiday

def calculate_overtime_pay(doc, method=None):
	"""Calculates overtime earnings and updates the earnings child table of the Salary Slip."""
	if not doc.employee:
		return

	# Check if salary slip is based on timesheets for the employee
	assignment = frappe.db.get_all(
		"Salary Structure Assignment",
		filters={
			"employee": doc.employee,
			"docstatus": 1,
			"from_date": ("<=", doc.end_date)
		},
		fields=["salary_structure"],
		order_by="from_date desc",
		limit=1
	)
	if not assignment:
		return

	salary_structure = assignment[0].salary_structure
	if not frappe.db.get_value("Salary Structure", salary_structure, "salary_slip_based_on_timesheet"):
		return

	# Query approved Timesheet details for the employee and payroll period where activity has overtime type
	details = frappe.db.sql("""
		SELECT 
			d.from_time, d.hours, act.overtime_type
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
			AND act.overtime_type IS NOT NULL AND act.overtime_type != ''
	""", {
		"employee": doc.employee,
		"start_date": str(doc.start_date) + " 00:00:00",
		"end_date": str(doc.end_date) + " 23:59:59"
	}, as_dict=True)

	if not details:
		return

	# Load settings
	standard_daily_hours = frappe.db.get_single_value("HR Settings", "standard_working_hours") or 8.0

	# Calculate overtime row-by-row
	ot_earnings = {}  # salary_component -> total_amount

	for row in details:
		log_date = getdate(row.from_time)
		ot_type_name = row.overtime_type
		ot_type = frappe.get_doc("Overtime Type", ot_type_name)
		component = ot_type.overtime_salary_component

		# 1. Determine active Salary Structure Assignment on this specific date
		day_assign = frappe.db.get_all(
			"Salary Structure Assignment",
			filters={
				"employee": doc.employee,
				"docstatus": 1,
				"from_date": ("<=", log_date)
			},
			fields=["salary_structure"],
			order_by="from_date desc",
			limit=1
		)
		if not day_assign:
			continue
		day_structure = day_assign[0].salary_structure

		# 2. Determine Hourly Base Rate
		if ot_type.overtime_calculation_method == "Fixed Hourly Rate":
			base_rate = ot_type.hourly_rate or 0.0
		else:
			# Salary Component Based: Sum applicable earnings component amounts from Salary Structure
			applicable_components = [c.salary_component for c in ot_type.applicable_salary_component]
			struct_earnings = frappe.get_all(
				"Salary Detail",
				filters={
					"parent": day_structure,
					"parentfield": "earnings",
					"salary_component": ["in", applicable_components]
				},
				fields=["amount"]
			)
			salary_base = sum(float(se.amount or 0.0) for se in struct_earnings)
			
			# Estimate monthly working days
			payment_days = doc.payment_days or 30.0
			base_rate = salary_base / (payment_days * standard_daily_hours) if payment_days > 0 else 0.0

		# 3. Determine Multiplier
		is_hol = is_holiday(doc.employee, log_date)
		is_we = log_date.weekday() in [5, 6]  # Saturday, Sunday

		if ot_type.applicable_for_public_holiday and is_hol:
			multiplier = ot_type.public_holiday_multiplier or 1.0
		elif ot_type.applicable_for_weekend and is_we:
			multiplier = ot_type.weekend_multiplier or 1.0
		else:
			multiplier = ot_type.standard_multiplier or 1.0

		# Calculate Amount
		amount = row.hours * base_rate * multiplier
		ot_earnings[component] = ot_earnings.get(component, 0.0) + amount

	# Clear any previous overtime component rows from earnings table first
	doc.set("earnings", [row for row in doc.earnings if row.salary_component not in ot_earnings])

	# Add/Append calculated overtime earnings
	for component, amount in ot_earnings.items():
		if amount <= 0:
			continue
		doc.append("earnings", {
			"salary_component": component,
			"amount": amount,
			"default_amount": amount,
			"abbr": frappe.db.get_value("Salary Component", component, "salary_component_abbr")
		})
