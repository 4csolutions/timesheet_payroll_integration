frappe.pages['timesheet-entry'].on_page_load = function(wrapper) {
	frappe.require('https://unpkg.com/vue@3/dist/vue.global.js', function() {
		var page = frappe.ui.make_app_page({
			parent: wrapper,
			title: 'Timesheet Workspace',
			single_column: true
		});

		// Render Vue app
		page.vue_app = Vue.createApp({
			data() {
				return {
					loading: true,
					employee: '',
					employeeName: '',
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
					
					// Modal daily logger state
					modalVisible: false,
					modalDate: '',
					modalLogs: [],
					
					// Approvals state
					pendingApprovals: [],
					approvingName: '',
					rejectModalVisible: false,
					rejectReason: '',
					rejectTimesheetName: ''
				};
			},
			computed: {
				totalStandardHours() {
					return this.loggedLogs
						.filter(l => !this.isOvertimeActivity(l.activity_type))
						.reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
				},
				totalOvertimeHours() {
					return this.loggedLogs
						.filter(l => this.isOvertimeActivity(l.activity_type))
						.reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
				},
				isManager() {
					return frappe.user_roles.includes("HR User") || 
						   frappe.user_roles.includes("HR Manager") || 
						   frappe.user_roles.includes("System Manager");
				}
			},
			created() {
				this.loadData();
				this.injectStyles();
			},
			watch: {
				currentDate() {
					this.generatePeriodDays();
					this.loadTimesheetData();
				},
				selectedPeriodType() {
					this.generatePeriodDays();
					this.loadTimesheetData();
				}
			},
			methods: {
				loadData() {
					this.generatePeriodDays();
					this.loadTimesheetData();
					if (this.isManager) {
						this.loadPendingApprovals();
					}
				},
				loadTimesheetData() {
					this.loading = true;
					const start = this.daysInPeriod[0]?.dateStr;
					const end = this.daysInPeriod[this.daysInPeriod.length - 1]?.dateStr;
					if (!start || !end) return;

					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.get_employee_timesheet_data',
						args: {
							start_date: start,
							end_date: end
						},
						callback: (r) => {
							this.loading = false;
							if (r.message && r.message.employee) {
								this.employee = r.message.employee;
								this.employeeName = r.message.employee_name;
								this.isTimesheetBased = r.message.is_timesheet_based;
								this.holidays = r.message.holidays;
								this.leaves = r.message.leaves;
								this.loggedLogs = r.message.timesheets;
								this.projects = r.message.projects;
								this.activities = r.message.activities;
								this.limits = r.message.limits;
							} else {
								frappe.show_alert({message: 'No Employee profile linked to this User.', indicator: 'orange'});
							}
						}
					});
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
					const days = [];
					const date = new Date(this.currentDate);
					
					if (this.selectedPeriodType === 'week') {
						// Align to last Monday
						const day = date.getDay();
						const diff = date.getDate() - day + (day === 0 ? -6 : 1);
						date.setDate(diff);
						
						for (let i = 0; i < 7; i++) {
							const d = new Date(date);
							d.setDate(date.getDate() + i);
							days.push(this.formatDayObj(d));
						}
					} else {
						// Align to full month
						const year = date.getFullYear();
						const month = date.getMonth();
						const firstDay = new Date(year, month, 1);
						const lastDay = new Date(year, month + 1, 0);
						
						for (let d = new Date(firstDay); d <= lastDay; d.setDate(d.getDate() + 1)) {
							days.push(this.formatDayObj(new Date(d)));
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
				getDayLogs(dateStr) {
					return this.loggedLogs.filter(l => l.from_time.startsWith(dateStr));
				},
				getDayHours(dateStr) {
					return this.getDayLogs(dateStr).reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
				},
				getDayStatus(dateStr) {
					const logs = this.getDayLogs(dateStr);
					if (logs.length > 0) {
						return logs[0].workflow_state || logs[0].status || 'Draft';
					}
					return '';
				},
				isHolidayDate(dateStr) {
					return this.holidays.includes(dateStr) || pvi_parse_date(dateStr).getDay() === 0 || pvi_parse_date(dateStr).getDay() === 6;
				},
				getLeaveType(dateStr) {
					const date = pvi_parse_date(dateStr);
					for (let leave of this.leaves) {
						const from = pvi_parse_date(leave.from_date);
						const to = pvi_parse_date(leave.to_date);
						if (date >= from && date <= to) {
							if (!leave.half_day || leave.half_day_date === dateStr) {
								return leave.leave_type + (leave.half_day ? ' (Half Day)' : '');
							}
						}
					}
					return null;
				},
				isOvertimeActivity(activity) {
					const act = this.activities.find(a => a.name === activity);
					return !!(act && act.overtime_type);
				},
				prevPeriod() {
					const diff = this.selectedPeriodType === 'week' ? -7 : -30;
					this.currentDate = new Date(this.currentDate.setDate(this.currentDate.getDate() + diff));
				},
				nextPeriod() {
					const diff = this.selectedPeriodType === 'week' ? 7 : 30;
					this.currentDate = new Date(this.currentDate.setDate(this.currentDate.getDate() + diff));
				},
				
				// Modal Logging Methods
				openDayLogger(day) {
					const leave = this.getLeaveType(day.dateStr);
					if (leave && !leave.includes('Half Day')) {
						frappe.show_alert({message: 'Cannot log timesheet on a full leave day.', indicator: 'red'});
						return;
					}
					
					this.modalDate = day.dateStr;
					const currentLogs = this.getDayLogs(day.dateStr);
					this.modalLogs = currentLogs.map(l => ({
						project: l.project,
						activity_type: l.activity_type,
						hours: l.hours,
						description: l.description,
						date: day.dateStr
					}));
					if (this.modalLogs.length === 0) {
						this.addModalRow();
					}
					this.modalVisible = true;
				},
				addModalRow() {
					this.modalLogs.push({
						project: '',
						activity_type: '',
						hours: 1.0,
						description: '',
						date: this.modalDate
					});
				},
				deleteModalRow(index) {
					this.modalLogs.splice(index, 1);
				},
				saveDailyAllocation() {
					// Client-side validations
					let stdHours = 0.0;
					let totalHours = 0.0;
					for (let log of this.modalLogs) {
						if (!log.project || !log.activity_type || !log.hours) {
							frappe.msgprint('Please complete all rows before saving.');
							return;
						}
						const isOt = this.isOvertimeActivity(log.activity_type);
						totalHours += parseFloat(log.hours);
						if (!isOt) {
							stdHours += parseFloat(log.hours);
						}
					}

					if (stdHours > this.limits.standard) {
						frappe.msgprint(`Standard (non-overtime) hours cannot exceed daily limit of ${this.limits.standard} hrs.`);
						return;
					}
					if (totalHours > this.limits.max) {
						frappe.msgprint(`Total hours (including overtime) cannot exceed absolute daily limit of ${this.limits.max} hrs.`);
						return;
					}

					// Merge other days logs + updated modal logs to build timesheet
					const start = this.daysInPeriod[0].dateStr;
					const end = this.daysInPeriod[this.daysInPeriod.length - 1].dateStr;
					
					// Re-compile all logged entries except this specific day
					const otherLogs = this.loggedLogs.filter(l => !l.from_time.startsWith(this.modalDate));
					const updatedLogs = [
						...otherLogs.map(l => ({
							project: l.project,
							activity_type: l.activity_type,
							hours: l.hours,
							description: l.description,
							date: l.from_time.split(' ')[0]
						})),
						...this.modalLogs
					];

					const currentLogs = this.loggedLogs;
					const tsName = (currentLogs.length > 0) ? currentLogs[0].parent : null;

					this.loading = true;
					frappe.call({
						method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.save_timesheet',
						args: {
							employee: this.employee,
							start_date: start,
							end_date: end,
							time_logs: JSON.stringify(updatedLogs),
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
				submitTimesheet() {
					// Submit the current weekly/monthly timesheet
					const logs = this.loggedLogs;
					if (logs.length === 0) {
						frappe.msgprint('No time logs available to submit.');
						return;
					}
					const tsName = logs[0].parent;
					if (!tsName) return;

					frappe.confirm('Are you sure you want to submit this timesheet for approval?', () => {
						this.loading = true;
						frappe.call({
							method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.process_approval',
							args: {
								timesheet_name: tsName,
								action: 'Submit for Approval'
							},
							callback: (r) => {
								this.loading = false;
								frappe.show_alert({message: 'Timesheet submitted successfully.', indicator: 'blue'});
								this.loadTimesheetData();
							}
						});
					});
				},
				
				// Approval Dashboard actions
				approveTimesheet(name) {
					frappe.confirm(`Approve Timesheet ${name}?`, () => {
						frappe.call({
							method: 'timesheet_payroll_integration.timesheet_payroll_integration.api.timesheet_api.process_approval',
							args: {
								timesheet_name: name,
								action: 'Approve'
							},
							callback: () => {
								frappe.show_alert({message: `Timesheet ${name} Approved.`, indicator: 'green'});
								this.loadPendingApprovals();
								this.loadTimesheetData();
							}
						});
					});
				},
				openRejectModal(name) {
					this.rejectTimesheetName = name;
					this.rejectReason = '';
					this.rejectModalVisible = true;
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
							action: 'Reject',
							comment: this.rejectReason
						},
						callback: () => {
							this.rejectModalVisible = false;
							frappe.show_alert({message: `Timesheet ${this.rejectTimesheetName} Rejected.`, indicator: 'red'});
							this.loadPendingApprovals();
							this.loadTimesheetData();
						}
					});
				},
				
				injectStyles() {
					const style = document.createElement('style');
					style.innerHTML = `
						.tw-app { font-family: Inter, system-ui, sans-serif; color: #2D3748; }
						.tabs { display: flex; border-bottom: 2px solid #E2E8F0; margin-bottom: 1.5rem; }
						.tab-btn { padding: 0.75rem 1.5rem; font-weight: 600; cursor: pointer; border-bottom: 2px solid transparent; margin-bottom: -2px; }
						.tab-btn.active { color: #3182CE; border-bottom-color: #3182CE; }
						
						.workspace-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.5rem; }
						.grid-container { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 1rem; }
						
						.day-card { border: 1px solid #E2E8F0; border-radius: 8px; padding: 1rem; text-align: center; cursor: pointer; transition: all 0.2s; position: relative; background: white; }
						.day-card:hover { border-color: #CBD5E0; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1); }
						.day-card.holiday { background: #EBF8FF; border-color: #BEE3F8; }
						.day-card.leave { background: #EDF2F7; border-color: #E2E8F0; cursor: not-allowed; opacity: 0.7; }
						
						.hours-badge { display: inline-block; font-size: 1.25rem; font-weight: 700; color: #4A5568; margin-top: 0.5rem; }
						.status-indicator { font-size: 0.75rem; text-transform: uppercase; font-weight: bold; margin-top: 0.5rem; }
						
						.modal-overlay { position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.5); display: flex; align-items: center; justify-content: center; z-index: 1000; }
						.modal-content { background: white; border-radius: 12px; max-width: 700px; width: 90%; padding: 1.5rem; box-shadow: 0 20px 25px -5px rgba(0,0,0,0.1); }
						
						.log-table { width: 100%; border-collapse: collapse; margin-top: 1rem; }
						.log-table th, .log-table td { padding: 0.5rem; text-align: left; border-bottom: 1px solid #E2E8F0; }
						
						.btn { padding: 0.5rem 1rem; font-weight: bold; border-radius: 6px; cursor: pointer; border: none; }
						.btn-primary { background: #3182CE; color: white; }
						.btn-primary:hover { background: #2B6CB0; }
						.btn-secondary { background: #EDF2F7; color: #4A5568; }
						.btn-danger { background: #E53E3E; color: white; }
						.btn-danger:hover { background: #C53030; }
						
						.summary-bar { background: #F7FAFC; border: 1px solid #E2E8F0; padding: 1rem; border-radius: 8px; margin-top: 1.5rem; display: flex; justify-content: space-between; align-items: center; }
						.approvals-list { display: flex; flex-direction: column; gap: 1rem; }
						.approval-card { border: 1px solid #E2E8F0; border-radius: 8px; padding: 1rem; background: white; }
					`;
					document.head.appendChild(style);
				}
			},
			template: `
				<div class="tw-app">
					<div class="tabs">
						<div class="tab-btn" :class="{active: activeTab === 'employee'}" @click="activeTab = 'employee'">My Timesheets</div>
						<div class="tab-btn" v-if="isManager" :class="{active: activeTab === 'approver'}" @click="activeTab = 'approver'">Approvals Inbox</div>
					</div>

					<!-- Employee Workspace -->
					<div v-if="activeTab === 'employee'">
						<div class="workspace-header">
							<div>
								<h3 style="margin: 0;">Logging timesheet for: <b>{{ employeeName }} ({{ employee }})</b></h3>
							</div>
							<div style="display: flex; gap: 0.5rem; align-items: center;">
								<button class="btn btn-secondary" @click="prevPeriod()">&lt; Prev</button>
								<span style="font-weight: bold;">{{ daysInPeriod[0]?.dateStr }} to {{ daysInPeriod[daysInPeriod.length - 1]?.dateStr }}</span>
								<button class="btn btn-secondary" @click="nextPeriod()">Next &gt;</button>
								<select v-model="selectedPeriodType" class="form-control" style="width: auto; margin-left: 0.5rem;">
									<option value="week">Weekly View</option>
									<option value="month">Monthly View</option>
								</select>
							</div>
						</div>

						<div v-if="loading" style="text-align: center; padding: 3rem;">Loading calendar...</div>
						<div v-else class="grid-container">
							<div v-for="day in daysInPeriod" :key="day.dateStr" 
								 class="day-card" 
								 :class="{holiday: isHolidayDate(day.dateStr), leave: getLeaveType(day.dateStr)}"
								 @click="openDayLogger(day)">
								<div style="font-size: 0.85rem; color: #718096;">{{ day.dayName }}</div>
								<div style="font-size: 1.5rem; font-weight: bold; margin: 0.25rem 0;">{{ day.dayNum }}</div>
								
								<div v-if="getLeaveType(day.dateStr)" style="font-size: 0.75rem; color: #E53E3E; font-weight: bold;">
									On Leave: {{ getLeaveType(day.dateStr) }}
								</div>
								<div v-else-if="isHolidayDate(day.dateStr)" style="font-size: 0.75rem; color: #3182CE; font-weight: bold;">
									Holiday
								</div>
								
								<div v-if="!getLeaveType(day.dateStr) || getLeaveType(day.dateStr).includes('Half Day')">
									<div class="hours-badge">{{ getDayHours(day.dateStr) }} hrs</div>
									<div class="status-indicator" :style="{color: getDayStatus(day.dateStr) === 'Pending Approval' ? '#3182CE' : getDayStatus(day.dateStr) === 'Approved' ? '#38A169' : getDayStatus(day.dateStr) === 'Submitted' ? '#4A5568' : '#D69E2E'}">
										{{ getDayStatus(day.dateStr) }}
									</div>
								</div>
							</div>
						</div>

						<div class="summary-bar" v-if="!loading">
							<div>
								<span>Total Period Standard Hours: <b>{{ totalStandardHours }}</b> / Required: <b>{{ daysInPeriod.filter(d => !isHolidayDate(d.dateStr) && !getLeaveType(d.dateStr)).length * limits.standard }} hrs</b></span>
								<span style="margin-left: 1.5rem;">Total Overtime Hours: <b>{{ totalOvertimeHours }} hrs</b></span>
							</div>
							<div style="display: flex; gap: 0.5rem;">
								<button class="btn btn-primary" @click="submitTimesheet()">Submit Timesheet for Approval</button>
							</div>
						</div>
					</div>

					<!-- Approver Workspace -->
					<div v-if="activeTab === 'approver'">
						<h3>Pending Approvals Inbox</h3>
						<div v-if="pendingApprovals.length === 0" style="padding: 2rem; text-align: center; border: 1px dashed #CBD5E0; border-radius: 8px;">
							No pending timesheets for approval.
						</div>
						<div v-else class="approvals-list">
							<div v-for="ts in pendingApprovals" :key="ts.name" class="approval-card">
								<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
									<h4 style="margin: 0;">{{ ts.employee_name }} ({{ ts.employee }})</h4>
									<span style="font-size: 0.85rem; color: #718096;">Period: {{ ts.start_date }} to {{ ts.end_date }}</span>
								</div>
								<p style="margin: 0.5rem 0;">Total Hours Logged: <b>{{ ts.total_hours }} hrs</b></p>
								
								<div style="background: #F7FAFC; padding: 0.5rem; border-radius: 6px; font-size: 0.85rem; margin-bottom: 1rem;">
									<b>Daily Breakdown:</b>
									<div v-for="log in ts.logs" :key="log.name" style="margin-top: 0.25rem;">
										- {{ log.from_time.split(' ')[0] }}: {{ log.project || 'No Project' }} ({{ log.activity_type }}) - {{ log.hours }} hrs: <i>{{ log.description || 'No description' }}</i>
									</div>
								</div>
								
								<div style="display: flex; gap: 0.5rem;">
									<button class="btn btn-primary" @click="approveTimesheet(ts.name)">Approve</button>
									<button class="btn btn-danger" @click="openRejectModal(ts.name)">Reject</button>
								</div>
							</div>
						</div>
					</div>

					<!-- Daily Logger Modal -->
					<div class="modal-overlay" v-if="modalVisible">
						<div class="modal-content">
							<h3>Manage Allocation for {{ modalDate }}</h3>
							<table class="log-table">
								<thead>
									<tr>
										<th>Project</th>
										<th>Activity Type</th>
										<th>Hours</th>
										<th>Description</th>
										<th>Action</th>
									</tr>
								</thead>
								<tbody>
									<tr v-for="(log, idx) in modalLogs" :key="idx">
										<td>
											<select v-model="log.project" class="form-control">
												<option value="">Select Project</option>
												<option v-for="p in projects" :key="p.name" :value="p.name">{{ p.project_name }}</option>
											</select>
										</td>
										<td>
											<select v-model="log.activity_type" class="form-control">
												<option value="">Select Activity</option>
												<option v-for="a in activities" :key="a.name" :value="a.name">{{ a.name }}</option>
											</select>
										</td>
										<td>
											<input type="number" v-model.number="log.hours" class="form-control" style="width: 80px;" min="0.5" step="0.5" />
										</td>
										<td>
											<input type="text" v-model="log.description" class="form-control" placeholder="Optional notes" />
										</td>
										<td>
											<button class="btn btn-danger" @click="deleteModalRow(idx)">Delete</button>
										</td>
									</tr>
								</tbody>
							</table>
							<div style="margin-top: 1rem; display: flex; justify-content: space-between; align-items: center;">
								<button class="btn btn-secondary" @click="addModalRow()">+ Add Row</button>
								<div>
									<button class="btn btn-secondary" @click="modalVisible = false" style="margin-right: 0.5rem;">Cancel</button>
									<button class="btn btn-primary" @click="saveDailyAllocation()">Save Allocation</button>
								</div>
							</div>
						</div>
					</div>

					<!-- Rejection Modal -->
					<div class="modal-overlay" v-if="rejectModalVisible">
						<div class="modal-content" style="max-width: 400px;">
							<h3>Reject Timesheet {{ rejectTimesheetName }}</h3>
							<div style="margin-top: 1rem;">
								<label style="font-weight: bold;">Provide reason for rejection:</label>
								<textarea v-model="rejectReason" class="form-control" rows="3" style="width: 100%; margin-top: 0.5rem;"></textarea>
							</div>
							<div style="margin-top: 1rem; text-align: right;">
								<button class="btn btn-secondary" @click="rejectModalVisible = false" style="margin-right: 0.5rem;">Cancel</button>
								<button class="btn btn-danger" @click="submitRejection()">Reject Timesheet</button>
							</div>
						</div>
					</div>
				</div>
			`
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
