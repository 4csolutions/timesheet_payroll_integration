frappe.ui.form.on("Payroll Entry", {
	validate_timesheet: function(frm) {
		if (frm.doc.validate_timesheet && frm.doc.employees && frm.doc.employees.length > 0) {
			frappe.call({
				method: "timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.validate_payroll_timesheet_coverage",
				args: {
					payroll_entry_name: frm.doc.name
				},
				freeze: true,
				freeze_message: __("Validating Employee Timesheets..."),
				callback: function(r) {
					if (r.message) {
						frm.fields_dict.timesheet_detail_html.html(r.message.html);
						if (r.message.missing_count > 0) {
							frappe.msgprint({
								title: __("Timesheet Coverage Issue"),
								message: __("There are employees with incomplete timesheet coverage. Please review the breakdown table below."),
								indicator: "orange"
							});
						}
					}
				}
			});
		} else {
			frm.fields_dict.timesheet_detail_html.html("");
		}
	},
	onload: function(frm) {
		if (frm.doc.validate_timesheet && frm.doc.employees && frm.doc.employees.length > 0) {
			frm.trigger("validate_timesheet");
		}
	},
	refresh: function(frm) {
		if (frm.doc.validate_timesheet && frm.doc.employees && frm.doc.employees.length > 0) {
			frm.trigger("validate_timesheet");
		}
	}
});
