const EmployeeWorkspace = {
	name: 'EmployeeWorkspace',
	props: {
		loading: Boolean,
		employee: String,
		employeeName: String,
		currentDate: [Date, String],
		daysInPeriod: Array,
		selectedPeriodType: String,
		pickerMonth: Number,
		pickerYear: Number,
		availableYears: Array,
		totalStandardHours: Number,
		totalOvertimeHours: Number,
		requiredHours: Number,
		timesheetWorkflowState: String,
		formattedPeriodLabel: String,
		reportingEmployees: Array
	},
	emits: ['open-day', 'prev-period', 'next-period', 'today', 'toggle-period', 'change-month', 'change-year', 'submit-approval', 'change-employee'],
	/* {% raw %} */
	template: `
		<div>
			<div class="workspace-header">
				<div class="header-left" style="display: flex; align-items: center; gap: 0.75rem;">
					<template v-if="reportingEmployees && reportingEmployees.length > 1">
						<select class="picker-select" style="font-weight: bold; font-size: 1rem; height: 36px; min-width: 320px; line-height: 24px;" :value="employee" @change="$emit('change-employee', $event.target.value)">
							<option v-for="emp in reportingEmployees" :key="emp.name" :value="emp.name">
								{{ emp.employee_name }} ({{ emp.name }})
							</option>
						</select>
					</template>
					<template v-else>
						<h2>{{ employeeName }}</h2>
						<span class="employee-id-badge">{{ employee }}</span>
					</template>
				</div>
				<div class="header-right">
					<!-- View Segment Control -->
					<div class="segmented-control">
						<button class="segment-btn" :class="{active: selectedPeriodType === 'week'}" @click="$emit('toggle-period', 'week')">Week</button>
						<button class="segment-btn" :class="{active: selectedPeriodType === 'month'}" @click="$emit('toggle-period', 'month')">Month</button>
					</div>
					
					<!-- Navigation Buttons -->
					<div class="nav-btn-group">
						<button class="nav-arrow-btn" @click="$emit('prev-period')">
							<svg style="width:16px;height:16px" viewBox="0 0 24 24"><path fill="currentColor" d="M15.41,16.58L10.83,12L15.41,7.41L14,6L8,12L14,18L15.41,16.58Z"/></svg>
						</button>
						<button class="today-btn" @click="$emit('today')">Today</button>
						<button class="nav-arrow-btn" @click="$emit('next-period')">
							<svg style="width:16px;height:16px" viewBox="0 0 24 24"><path fill="currentColor" d="M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z"/></svg>
						</button>
					</div>

					<!-- Direct Month/Year Select Dropdown -->
					<div class="picker-group">
						<select class="picker-select" :value="pickerMonth" @change="$emit('change-month', parseInt($event.target.value))">
							<option v-for="(m, i) in monthsList" :key="i" :value="i">{{ m }}</option>
						</select>
						<select class="picker-select" :value="pickerYear" @change="$emit('change-year', parseInt($event.target.value))">
							<option v-for="y in availableYears" :key="y" :value="y">{{ y }}</option>
						</select>
					</div>
				</div>
			</div>

			<div class="period-title-bar">
				<h3 class="period-title">{{ formattedPeriodLabel }}</h3>
			</div>

			<!-- Loading indicator -->
			<div v-if="loading" style="padding: 3rem; text-align: center; color: #718096;">
				Loading Timesheet logs...
			</div>

			<div v-else>
				<!-- Grid calendar layout -->
				<div class="grid-container" :class="{'week-view': selectedPeriodType === 'week'}">
					<div v-for="d in daysInPeriod" 
						 :key="d.dateStr" 
						 class="day-card" 
						 :class="{ holiday: isHolidayDate(d.dateStr), leave: getLeaveType(d.dateStr) || isFutureDate(d.dateStr) || isPastMonthLocked(d.dateStr) }"
						 @click="!getLeaveType(d.dateStr) && !isFutureDate(d.dateStr) && !isPastMonthLocked(d.dateStr) && $emit('open-day', d)">
						
						<!-- Status Badge top-right -->
						<div v-if="getDayStatus(d.dateStr)" 
							 :style="getStatusStyle(getDayStatus(d.dateStr))" 
							 style="position: absolute; top: 0.5rem; right: 0.5rem; width: 8px; height: 8px; border-radius: 9999px;">
						</div>

						<div style="font-size: 0.75rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #718096; margin-bottom: 0.25rem;">
							{{ d.dayName }}
						</div>
						<div style="font-size: 1.5rem; font-weight: 800; color: #2D3748; line-height: 1;">
							{{ d.dayNum }}
						</div>
						
						<div v-if="getLeaveType(d.dateStr)" style="margin-top: 0.5rem; font-size: 0.75rem; font-weight: bold; color: #4A5568;">
							{{ getLeaveType(d.dateStr) }}
						</div>
						<div v-else-if="isHolidayDate(d.dateStr)" style="margin-top: 0.5rem; font-size: 0.75rem; font-weight: bold; color: #2B6CB0;">
							Holiday
						</div>
						<div v-else class="hours-badge">
							{{ getDayHours(d.dateStr) }}
						</div>
						
						<div v-if="!getLeaveType(d.dateStr) && !isHolidayDate(d.dateStr) && getDayHours(d.dateStr) > 0" class="status-indicator" :style="{color: getStatusColor(getDayStatus(d.dateStr))}">
							{{ getDayStatus(d.dateStr) }}
						</div>
					</div>
				</div>

				<div class="summary-bar">
					<div>
						<span>Total Period Standard Hours: <b>{{ totalStandardHours }}</b> / Required: <b>{{ requiredHours }} hrs</b></span>
						<span style="margin-left: 1.5rem;">Total Overtime Hours: <b>{{ totalOvertimeHours }} hrs</b></span>
					</div>
					<div style="display: flex; gap: 0.5rem; align-items: center;">
						<button v-if="timesheetWorkflowState === 'Draft'" class="btn btn-primary" @click="$emit('submit-approval')">
							{{ hasWorkflow() ? 'Submit for Approval' : 'Submit' }}
						</button>
						<span v-if="timesheetWorkflowState === 'Pending Approval'" class="badge badge-warning" style="background-color: #f6ad55; color: white; padding: 0.5rem 0.75rem; border-radius: 4px; font-weight: bold;">Pending Approval</span>
						<span v-if="timesheetWorkflowState === 'Submitted'" class="badge badge-success" style="background-color: #48bb78; color: white; padding: 0.5rem 0.75rem; border-radius: 4px; font-weight: bold;">Submitted</span>
						<span v-if="timesheetWorkflowState === 'Payroll Locked'" class="badge badge-info" style="background-color: #4299e1; color: white; padding: 0.5rem 0.75rem; border-radius: 4px; font-weight: bold;">Payroll Locked</span>
					</div>
				</div>
			</div>
		</div>
	`,
	/* {% endraw %} */
	data() {
		return {
			monthsList: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
		};
	},
	methods: {
		hasWorkflow() {
			return this.$parent.hasWorkflow;
		},
		isFutureDate(dateStr) {
			return dateStr > frappe.datetime.get_today();
		},
		isPastMonthLocked(dateStr) {
			return this.$parent.isPastMonthLocked ? this.$parent.isPastMonthLocked(dateStr) : false;
		},
		isHolidayDate(dateStr) {
			return this.$parent.isHolidayDate(dateStr);
		},
		getLeaveType(dateStr) {
			return this.$parent.getLeaveType(dateStr);
		},
		getDayLogs(dateStr) {
			return this.$parent.getDayLogs(dateStr);
		},
		getDayHours(dateStr) {
			return this.$parent.getDayHours(dateStr);
		},
		getDayStatus(dateStr) {
			return this.$parent.getDayStatus(dateStr);
		},
		getStatusColor(status) {
			if (status === 'Draft' || !status) return '#A0AEC0';
			if (status === 'Pending Approval') return '#DD6B20';
			if (status === 'Submitted') return '#38A169';
			return '#3182CE'; // Payroll Locked
		},
		getStatusStyle(status) {
			return {
				backgroundColor: this.getStatusColor(status)
			};
		}
	}
};
