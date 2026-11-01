import frappe
from frappe.utils import getdate

def execute():
	"""Splits unsubmitted (docstatus=0) multi-day Timesheets into 1 Timesheet per employee per day."""
	draft_timesheets = frappe.get_all(
		"Timesheet",
		filters={"docstatus": 0},
		fields=["name", "employee", "workflow_state", "status", "company", "owner", "start_date", "end_date"]
	)

	for ts in draft_timesheets:
		details = frappe.get_all(
			"Timesheet Detail",
			filters={"parent": ts.name},
			fields=["*"],
			order_by="from_time asc, idx asc"
		)

		if not details:
			continue

		# Group child details by date
		logs_by_date = {}
		for d in details:
			log_date = str(getdate(d.from_time))
			logs_by_date.setdefault(log_date, []).append(d)

		# If all details belong to a single date, just align start_date and end_date
		dates = sorted(logs_by_date.keys())
		if len(dates) <= 1:
			target_date = dates[0]
			if ts.start_date != target_date or ts.end_date != target_date:
				frappe.db.set_value("Timesheet", ts.name, {
					"start_date": target_date,
					"end_date": target_date
				}, update_modified=False)
			continue

		# Multiple dates exist: Keep the earliest date in ts.name, create new Timesheet docs for remaining dates
		first_date = dates[0]
		remaining_dates = dates[1:]

		# 1. Update the original Timesheet to only contain the first date's details
		first_date_detail_names = [d.name for d in logs_by_date[first_date]]
		first_date_total_hours = sum(d.hours for d in logs_by_date[first_date])

		# Delete child details that do not belong to the first date
		for other_date in remaining_dates:
			for d in logs_by_date[other_date]:
				frappe.db.delete("Timesheet Detail", {"name": d.name})

		frappe.db.set_value("Timesheet", ts.name, {
			"start_date": first_date,
			"end_date": first_date,
			"total_hours": first_date_total_hours
		}, update_modified=False)

		# 2. For each remaining date, create a new separate Timesheet doc
		for other_date in remaining_dates:
			day_logs = logs_by_date[other_date]
			new_ts = frappe.new_doc("Timesheet")
			new_ts.employee = ts.employee
			new_ts.company = ts.company
			new_ts.start_date = other_date
			new_ts.end_date = other_date
			new_ts.status = "Draft"
			new_ts.owner = ts.owner

			for d in day_logs:
				child_dict = {k: v for k, v in d.items() if k not in ["name", "parent", "parentfield", "parenttype", "idx", "creation", "modified", "modified_by", "owner", "docstatus"]}
				new_ts.append("time_logs", child_dict)

			new_ts.flags.ignore_validate = True
			new_ts.flags.ignore_mandatory = True
			new_ts.calculate_total_amounts()
			new_ts.insert(ignore_permissions=True)

			# If original timesheet was in a workflow state like "Pending Approval", set it directly
			if ts.workflow_state and ts.workflow_state != "Draft":
				frappe.db.set_value("Timesheet", new_ts.name, "workflow_state", ts.workflow_state, update_modified=False)

	frappe.db.commit()
