frappe.pages['timesheet-entry'].on_page_load = function(wrapper) {
	frappe.require('https://unpkg.com/vue@3/dist/vue.global.js', function() {
		var page = frappe.ui.make_app_page({
			parent: wrapper,
			title: 'Timesheet Workspace',
			single_column: false
		});

		// 1. Include Sub-components
		{% include "timesheet_payroll_integration/timesheet_payroll_integration/page/timesheet_entry/components/daily_logger_modal.js" %}
		{% include "timesheet_payroll_integration/timesheet_payroll_integration/page/timesheet_entry/components/approval_inbox.js" %}
		{% include "timesheet_payroll_integration/timesheet_payroll_integration/page/timesheet_entry/components/employee_workspace.js" %}

		// 2. Render Vue app
		page.vue_app = Vue.createApp({
			template: frappe.templates['timesheet_entry'],
			components: {
				DailyLoggerModal,
				ApprovalInbox,
				EmployeeWorkspace
			},
			data() {
				return {
					loading: true,
					employee: '',
					employeeName: '',
					dateOfJoining: null,
					relievingDate: null,
					isTimesheetBased: false,
					holidays: [],
					leaves: [],
					loggedLogs: [],
					projects: [],
					activities: [],
					limits: { standard: 8.0, max: 12.0, minimum: 8.0 },
					
					currentDate: new Date(),
					daysInPeriod: [],
					selectedPeriodType: 'week', // or 'month'
					activeTab: 'employee', // 'employee' or 'approver'
					
					// Picker dropdown state
					pickerMonth: new Date().getMonth(),
					pickerYear: new Date().getFullYear(),
					availableYears: [],
					
					// Modal daily logger state
					modalVisible: false,
					modalDate: '',
					modalLogs: [],
					
					// Approvals state
					pendingApprovals: [],
					approvingName: '',
					rejectModalVisible: false,
					rejectReason: '',
					rejectTimesheetName: '',
					rejectActionName: '',
					hasWorkflow: false,
					canApprove: false,
					reportingEmployees: [],
					extraFields: [],
					allowPreviousMonths: false,
					graceDays: 0,
					isHrManager: false
				};
			},
			computed: {
				currentPeriodLogs() {
					if (!this.daysInPeriod || this.daysInPeriod.length === 0) return [];
					const validDates = new Set(this.daysInPeriod.map(d => d.dateStr));
					const seen = new Set();
					const filtered = [];

					for (let l of this.loggedLogs) {
						const dateStr = this.normalizeDate(l.from_time);
						if (!dateStr || !validDates.has(dateStr)) continue;

						const key = `${dateStr}_${l.project}_${l.activity_type}_${parseFloat(l.hours || 0)}_${(l.description || '').trim()}`;
						if (seen.has(key)) continue;
						seen.add(key);
						filtered.push(l);
					}
					return filtered;
				},
				totalStandardHours() {
					const total = this.currentPeriodLogs
						.filter(l => !this.isOvertimeActivity(l.activity_type))
						.reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
					return parseFloat(total.toFixed(2));
				},
				totalOvertimeHours() {
					const total = this.currentPeriodLogs
						.filter(l => this.isOvertimeActivity(l.activity_type))
						.reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
					return parseFloat(total.toFixed(2));
				},
				isManager() {
					return this.canApprove ||
						   frappe.session.user === "Administrator" ||
						   frappe.user_roles.includes("HR Manager") || 
						   frappe.user_roles.includes("System Manager") ||
						   frappe.user_roles.includes("Projects Manager") ||
						   (this.reportingEmployees && this.reportingEmployees.length > 1);
				},
				formattedPeriodLabel() {
					const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
					const date = new Date(this.currentDate);
					if (this.selectedPeriodType === 'month') {
						return `${months[date.getMonth()]} ${date.getFullYear()}`;
					} else {
						if (this.daysInPeriod.length === 0) return '';
						const start = this.daysInPeriod[0].rawDate;
						const end = this.daysInPeriod[this.daysInPeriod.length - 1].rawDate;
						const startMonth = start.toLocaleDateString('en-US', { month: 'short' });
						const endMonth = end.toLocaleDateString('en-US', { month: 'short' });
						const startYear = start.getFullYear();
						const endYear = end.getFullYear();
						
						if (startYear !== endYear) {
							return `${startMonth} ${start.getDate()}, ${startYear} - ${endMonth} ${end.getDate()}, ${endYear}`;
						} else if (startMonth !== endMonth) {
							return `${startMonth} ${start.getDate()} - ${endMonth} ${end.getDate()}, ${startYear}`;
						} else {
							return `${startMonth} ${start.getDate()} - ${end.getDate()}, ${startYear}`;
						}
					}
				},
				timesheetWorkflowState() {
					const logs = this.loggedLogs;
					if (logs.length === 0) return 'Draft';
					
					const hasDraft = logs.some(l => {
						const state = l.workflow_state || l.status;
						return state === 'Draft' || !state;
					});
					if (hasDraft) {
						return 'Draft';
					}

					const activeLogs = logs.filter(l => {
						const state = l.workflow_state || l.status;
						return state && state !== 'Draft';
					});
					if (activeLogs.length > 0) {
						return activeLogs[0].workflow_state || activeLogs[0].status;
					}
					return 'Draft';
				},
				requiredHours() {
					if (this.daysInPeriod.length === 0) return 0;
					const minHours = parseFloat(this.limits.minimum || 8.0);
					let expectedDays = 0;
					for (const d of this.daysInPeriod) {
						if (this.dateOfJoining && d.dateStr < this.dateOfJoining) continue;
						if (this.relievingDate && d.dateStr > this.relievingDate) continue;
						if (this.isHolidayDate(d.dateStr)) continue;

						const leave = this.getLeaveType(d.dateStr);
						if (leave) {
							if (leave === 'Half Day Leave') {
								expectedDays += 0.5;
							}
							continue;
						}
						expectedDays += 1.0;
					}
					return parseFloat((expectedDays * minHours).toFixed(2));
				},
				isModalEditable() {
					if (this.modalLogs.length === 0) return true;
					const editableLogs = this.modalLogs.filter(l => l.workflow_state === 'Draft' || !l.workflow_state);
					const nonDraftLogs = this.modalLogs.filter(l => l.workflow_state && l.workflow_state !== 'Draft');
					const totalBookedHours = this.modalLogs.reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
					const maxHours = this.limits.standard || 8.0;

					// If all rows are draft, it's fully editable
					if (nonDraftLogs.length === 0) return true;

					// If there are submitted/locked rows but total hours is less than standard hours,
					// allow adding a row for remaining hours
					if (totalBookedHours < maxHours) return true;

					return editableLogs.length > 0;
				}
			},
			created() {
				const currentYear = new Date().getFullYear();
				for (let y = currentYear - 3; y <= currentYear + 3; y++) {
					this.availableYears.push(y);
				}
				this.pickerMonth = this.currentDate.getMonth();
				this.pickerYear = this.currentDate.getFullYear();
				
				this.generatePeriodDays();
				this.loadTimesheetData();
				this.loadReportingEmployees();
				
				if (this.isManager) {
					this.loadPendingApprovals();
				}
			},
			watch: {
				currentDate(newVal) {
					this.pickerMonth = newVal.getMonth();
					this.pickerYear = newVal.getFullYear();
					this.generatePeriodDays();
					this.loadTimesheetData();
				},
				selectedPeriodType() {
					this.generatePeriodDays();
					this.loadTimesheetData();
				}
			},
			methods: {
				loadTimesheetData() {
					if (this.daysInPeriod.length === 0) return;
					
					const start = this.daysInPeriod[0].dateStr;
					const end = this.daysInPeriod[this.daysInPeriod.length - 1].dateStr;
					
					this.loading = true;
					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.get_employee_timesheet_data',
						args: {
							start_date: start,
							end_date: end,
							employee: this.employee || undefined
						},
						callback: (r) => {
							this.loading = false;
							if (r.message) {
								const data = r.message;
								this.employee = data.employee;
								this.employeeName = data.employee_name;
								this.dateOfJoining = data.date_of_joining || null;
								this.relievingDate = data.relieving_date || null;
								this.isTimesheetBased = data.is_timesheet_based;
								this.hasWorkflow = data.has_workflow;
								this.canApprove = Boolean(data.can_approve);
								this.projects = data.projects || [];
								this.activities = data.activities || [];
								this.loggedLogs = data.timesheets || [];
								this.holidays = data.holidays || [];
								this.leaves = data.leaves || [];
								this.extraFields = data.extra_fields || [];
								this.allowPreviousMonths = Boolean(data.allow_previous_months);
								this.graceDays = parseInt(data.grace_days || 0);
								this.isHrManager = Boolean(data.is_hr_manager);

								if (this.canApprove && (!this.pendingApprovals || this.pendingApprovals.length === 0)) {
									this.loadPendingApprovals();
								}
								
								if (data.limits) {
									this.limits.standard = data.limits.standard || 8.0;
									this.limits.max = data.limits.max || 12.0;
									this.limits.minimum = data.limits.minimum || 8.0;
								}
							}
						}
					});
				},
				loadReportingEmployees() {
					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.get_reporting_employees',
						callback: (r) => {
							if (r.message) {
								this.reportingEmployees = r.message;
							}
						}
					});
				},
				onEmployeeChange(emp) {
					this.employee = emp;
					this.loadTimesheetData();
				},
				loadPendingApprovals() {
					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.get_pending_approvals',
						callback: (r) => {
							if (r.message) {
								this.pendingApprovals = r.message;
							}
						}
					});
				},
				generatePeriodDays() {
					const date = new Date(this.currentDate);
					const days = [];
					
					if (this.selectedPeriodType === 'week') {
						const dayOfWeek = date.getDay();
						const diff = date.getDate() - dayOfWeek;
						const startOfWeek = new Date(date.setDate(diff));
						
						for (let i = 0; i < 7; i++) {
							const current = new Date(startOfWeek);
							current.setDate(startOfWeek.getDate() + i);
							days.push(this.formatDayObj(current));
						}
					} else {
						const year = date.getFullYear();
						const month = date.getMonth();
						const numDays = new Date(year, month + 1, 0).getDate();
						
						for (let i = 1; i <= numDays; i++) {
							days.push(this.formatDayObj(new Date(year, month, i)));
						}
					}
					
					this.daysInPeriod = days;
				},
				formatDayObj(date) {
					const year = date.getFullYear();
					const month = String(date.getMonth() + 1).padStart(2, '0');
					const day = String(date.getDate()).padStart(2, '0');
					const dateStr = `${year}-${month}-${day}`;
					const weekdays = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
					return {
						dateStr,
						dayName: weekdays[date.getDay()],
						dayNum: date.getDate(),
						rawDate: date
					};
				},
				normalizeDate(val) {
					if (!val) return '';
					return String(val).trim().split(' ')[0].split('T')[0];
				},
				getDayLogs(dateStr) {
					return this.loggedLogs.filter(l => l.from_time && this.normalizeDate(l.from_time) === dateStr);
				},
				getDayHours(dateStr) {
					const total = this.getDayLogs(dateStr).reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
					return parseFloat(total.toFixed(2));
				},
				getDayStatus(dateStr) {
					const logs = this.getDayLogs(dateStr);
					if (logs.length > 0) {
						return logs[0].workflow_state || logs[0].status || 'Draft';
					}
					return '';
				},
				formatDate(dateStr) {
					if (!dateStr) return '';
					return frappe.datetime.str_to_user(dateStr);
				},
				isHolidayDate(dateStr) {
					return this.holidays.includes(dateStr);
				},
				getLeaveType(dateStr) {
					const date = pvi_parse_date(dateStr);
					for (let leave of this.leaves) {
						const from = pvi_parse_date(leave.from_date);
						const to = pvi_parse_date(leave.to_date);
						if (date >= from && date <= to) {
							const isHalfDay = Boolean(leave.half_day) && this.normalizeDate(leave.half_day_date) === dateStr;
							return isHalfDay ? 'Half Day Leave' : leave.leave_type;
						}
					}
					return '';
				},
				isOvertimeActivity(actName) {
					const act = this.activities.find(a => a.name === actName);
					return act ? !!act.overtime_type : false;
				},
				isPastMonthLocked(dateStr) {
					if (!dateStr || this.isHrManager || this.allowPreviousMonths) return false;
					const todayStr = frappe.datetime.get_today();
					const todayDate = new Date(todayStr);
					const firstDayCurrentMonth = new Date(todayDate.getFullYear(), todayDate.getMonth(), 1);
					const targetDate = new Date(dateStr);
					if (targetDate >= firstDayCurrentMonth) return false;

					// Check grace period for previous month
					if (this.graceDays > 0 && todayDate.getDate() <= this.graceDays) {
						const firstDayPrevMonth = new Date(todayDate.getFullYear(), todayDate.getMonth() - 1, 1);
						if (targetDate >= firstDayPrevMonth) {
							return false;
						}
					}
					return true;
				},
				
				// Modal Logging Methods
				openDayLogger(day) {
					const dateStr = day && typeof day === 'object' ? day.dateStr : day;
					if (!dateStr) return;

					const leave = this.getLeaveType(dateStr);
					if (leave && !leave.includes('Half Day')) {
						frappe.show_alert({message: 'Cannot log timesheet on a full leave day.', indicator: 'red'});
						return;
					}

					if (this.isPastMonthLocked(dateStr)) {
						frappe.show_alert({message: 'Timesheet logging for past months is locked out.', indicator: 'orange'});
						return;
					}
					
					this.modalDate = dateStr;
					const currentLogs = this.getDayLogs(dateStr);
					this.modalLogs = currentLogs.map(l => {
						let row = {
							project: l.project,
							activity_type: l.activity_type,
							hours: l.hours,
							description: l.description,
							date: dateStr,
							workflow_state: l.workflow_state
						};
						if (this.extraFields) {
							for (let f of this.extraFields) {
								row[f.fieldname] = l[f.fieldname];
							}
						}
						return row;
					});
					if (this.modalLogs.length === 0) {
						this.modalLogs.push({
							project: '',
							activity_type: '',
							hours: this.limits.standard || 8.0,
							description: '',
							date: this.modalDate
						});
					}
					this.modalVisible = true;
				},
				onAddProject(option) {
					if (!this.projects.some(p => p.name === option.value)) {
						this.projects.push({ name: option.value, project_name: option.label });
					}
				},
				saveDailyAllocation(updatedLogs) {
					if (this.loading) return;

					let stdHours = 0.0;
					let totalHours = 0.0;
					let otHoursByType = {};

					for (let log of updatedLogs) {
						if (!log.project || !log.activity_type || !log.hours) {
							frappe.msgprint('Please complete all rows before saving.');
							return;
						}
						const act = this.activities.find(a => a.name === log.activity_type);
						const isOt = act ? !!act.overtime_type : false;
						const hours = parseFloat(log.hours || 0);
						totalHours += hours;

						if (!isOt) {
							stdHours += hours;
						} else {
							const otType = act.overtime_type;
							if (!otHoursByType[otType]) {
								otHoursByType[otType] = {
									hours: 0,
									maxAllowed: parseFloat(act.max_ot_hours || 0)
								};
							}
							otHoursByType[otType].hours += hours;
						}
					}

					if (stdHours > this.limits.standard) {
						frappe.msgprint(`Standard (non-overtime) hours cannot exceed daily limit of ${this.limits.standard} hrs.`);
						return;
					}

					for (let otType in otHoursByType) {
						const otInfo = otHoursByType[otType];
						if (otInfo.maxAllowed > 0 && otInfo.hours > otInfo.maxAllowed) {
							frappe.msgprint(`Overtime hours for "${otType}" (${otInfo.hours} hrs) exceed the maximum allowed limit of ${otInfo.maxAllowed} hrs.`);
							return;
						}
					}

					if (totalHours > this.limits.max) {
						frappe.msgprint(`Total hours (including overtime) cannot exceed absolute daily limit of ${this.limits.max} hrs.`);
						return;
					}

					// Save only the current modalDate's logs into its own daily Timesheet
					const targetDateLogs = updatedLogs.map(l => {
						let row = {
							project: l.project,
							activity_type: l.activity_type,
							hours: l.hours,
							description: l.description,
							date: this.modalDate
						};
						if (this.extraFields) {
							for (let f of this.extraFields) {
								row[f.fieldname] = l[f.fieldname];
							}
						}
						return row;
					});

					// Find if an existing draft timesheet already exists on this modalDate
					const existingDayLog = this.loggedLogs.find(l => 
						l.from_time && this.normalizeDate(l.from_time) === this.modalDate && 
						(l.workflow_state === 'Draft' || !l.workflow_state)
					);
					const tsName = existingDayLog ? existingDayLog.name : null;

					this.loading = true;
					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.save_timesheet',
						args: {
							employee: this.employee,
							start_date: this.modalDate,
							end_date: this.modalDate,
							time_logs: JSON.stringify(targetDateLogs),
							timesheet_name: tsName
						},
						callback: (r) => {
							this.loading = false;
							if (r.message && r.message.success) {
								this.modalVisible = false;
								const msg = r.message.deleted ? 'Allocation cleared.' : 'Allocation saved as draft.';
								frappe.show_alert({message: msg, indicator: 'green'});
								this.loadTimesheetData();
							}
						}
					});
				},
				submitTimesheet(action = null) {
					if (!action) {
						action = this.hasWorkflow ? 'Submit for Approval' : 'Submit';
					}
					const logs = this.loggedLogs;
					if (logs.length === 0) {
						frappe.msgprint('No time logs available to submit.');
						return;
					}

					// Find all unique draft timesheet names in the current period view
					let tsNames = [];
					if (action === 'Submit for Approval' || action === 'Submit') {
						const draftLogs = logs.filter(l => {
							const state = l.workflow_state || l.status;
							return state === 'Draft' || !state;
						});
						tsNames = [...new Set(draftLogs.map(l => l.name).filter(Boolean))];
					} else {
						const pendingLogs = logs.filter(l => l.workflow_state === 'Pending Approval');
						tsNames = [...new Set(pendingLogs.map(l => l.name).filter(Boolean))];
					}

					if (tsNames.length === 0) {
						frappe.msgprint('No eligible timesheets found for this action.');
						return;
					}

					let confirmMsg = `Are you sure you want to ${action.toLowerCase()} timesheets for ${tsNames.length} day(s)?`;

					frappe.confirm(confirmMsg, () => {
						this.loading = true;
						frappe.call({
							method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.bulk_process_approval',
							args: {
								timesheet_names: JSON.stringify(tsNames),
								action: action
							},
							callback: (r) => {
								this.loading = false;
								let alertMsg = `${action} completed for ${tsNames.length} timesheet(s).`;
								frappe.show_alert({message: alertMsg, indicator: 'green'});
								this.loadTimesheetData();
							}
						});
					});
				},
				submitTimesheetForApprovalClick() {
					if (this.timesheetWorkflowState !== 'Draft') {
						frappe.msgprint(__('There are no draft timesheets available for submission.'));
						return;
					}
					this.submitTimesheet();
				},
				
				// Approval Dashboard actions
				// Approval Dashboard actions
				handleInboxAction(name, action) {
					const a = action.toLowerCase();
					if (a.includes('reject') || a.includes('deny')) {
						this.rejectTimesheetName = name;
						this.rejectActionName = action;
						this.rejectReason = '';
						this.rejectModalVisible = true;
					} else {
						frappe.confirm(`Are you sure you want to perform action "${action}" on Timesheet ${name}?`, () => {
							this.loading = true;
							frappe.call({
								method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.process_approval',
								args: {
									timesheet_name: name,
									action: action
								},
								callback: (r) => {
									this.loading = false;
									if (r.message && r.message.success) {
										frappe.show_alert({message: `Action "${action}" processed successfully.`, indicator: 'green'});
										this.loadPendingApprovals();
										this.loadTimesheetData();
									}
								}
							});
						});
					}
				},
				handleBulkInboxAction(names, action) {
					if (!names || names.length === 0) return;
					frappe.confirm(`Are you sure you want to ${action.toLowerCase()} ${names.length} timesheets?`, () => {
						this.loading = true;
						frappe.call({
							method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.bulk_process_approval',
							args: {
								timesheet_names: JSON.stringify(names),
								action: action
							},
							callback: (r) => {
								this.loading = false;
								if (r.message && r.message.success) {
									frappe.show_alert({message: `Successfully processed ${r.message.processed} timesheets.`, indicator: 'green'});
									this.loadPendingApprovals();
									this.loadTimesheetData();
								} else if (r.message && r.message.errors && r.message.errors.length > 0) {
									const err = r.message.errors[0];
									frappe.msgprint(`Failed to approve ${err.name}: ${err.error}`);
									this.loadPendingApprovals();
									this.loadTimesheetData();
								}
							}
						});
					});
				},
				submitRejection() {
					if (!this.rejectReason) {
						frappe.msgprint('Please provide a reason for rejection.');
						return;
					}
					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.process_approval',
						args: {
							timesheet_name: this.rejectTimesheetName,
							action: this.rejectActionName || 'Reject',
							comment: this.rejectReason
						},
						callback: () => {
							this.rejectModalVisible = false;
							frappe.show_alert({message: `Timesheet ${this.rejectTimesheetName} rejected successfully.`, indicator: 'red'});
							this.loadPendingApprovals();
							this.loadTimesheetData();
						}
					});
				},
				
				// Period Navigation actions
				navigatePeriod(direction) {
					const date = new Date(this.currentDate);
					if (this.selectedPeriodType === 'week') {
						date.setDate(date.getDate() + (direction * 7));
					} else {
						date.setMonth(date.getMonth() + direction);
					}
					this.currentDate = date;
				},
				jumpToToday() {
					this.currentDate = new Date();
				},
				setPeriodType(type) {
					this.selectedPeriodType = type;
				},
				onPickerMonthChange(val) {
					const date = new Date(this.currentDate);
					date.setMonth(val);
					this.currentDate = date;
				},
				onPickerYearChange(val) {
					const date = new Date(this.currentDate);
					date.setFullYear(val);
					this.currentDate = date;
				}
			}
		});

		page.vue_app.mount(page.body[0]);
	});
};

function pvi_parse_date(dateStr) {
	if (!dateStr) return new Date();
	const parts = dateStr.split('-');
	if (parts.length !== 3) return new Date(dateStr);
	return new Date(parseInt(parts[0]), parseInt(parts[1]) - 1, parseInt(parts[2]));
}
