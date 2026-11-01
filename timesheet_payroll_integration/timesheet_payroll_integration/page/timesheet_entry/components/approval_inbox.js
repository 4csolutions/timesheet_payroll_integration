const ApprovalInbox = {
	name: 'ApprovalInbox',
	props: {
		pendingApprovals: Array
	},
	emits: ['action', 'bulk-action'],
	data() {
		return {
			expandedEmployees: {}
		};
	},
	computed: {
		groupedEmployees() {
			const groups = {};
			for (let ts of this.pendingApprovals) {
				const emp = ts.employee;
				if (!groups[emp]) {
					groups[emp] = {
						employee: emp,
						employee_name: ts.employee_name,
						timesheets: [],
						total_hours: 0,
						dates: []
					};
				}
				groups[emp].timesheets.push(ts);
				groups[emp].total_hours += parseFloat(ts.total_hours || 0);
				if (ts.start_date && !groups[emp].dates.includes(ts.start_date)) {
					groups[emp].dates.push(ts.start_date);
				}
			}

			// Format and sort
			return Object.values(groups).map(g => {
				g.total_hours = parseFloat(g.total_hours.toFixed(2));
				g.dates.sort();
				g.date_range = g.dates.length > 1
					? `${g.dates[0]} to ${g.dates[g.dates.length - 1]}`
					: (g.dates[0] || '');
				return g;
			});
		}
	},
	/* {% raw %} */
	template: `
		<div>
			<div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.25rem;">
				<h3 style="margin: 0;">Pending Approvals Inbox</h3>
				<div v-if="pendingApprovals.length > 0" style="display: flex; gap: 0.5rem;">
					<button class="btn btn-sm btn-success" style="font-weight: 600; background-color: #28a745; border-color: #28a745; color: #fff;" @click="bulkApproveAll">
						Approve All ({{ pendingApprovals.length }} Days)
					</button>
					<button class="btn btn-sm btn-danger" style="font-weight: 600; background-color: #dc3545; border-color: #dc3545; color: #fff;" @click="bulkRejectAll">
						Reject All ({{ pendingApprovals.length }} Days)
					</button>
				</div>
			</div>

			<div v-if="pendingApprovals.length === 0" style="padding: 2.5rem; text-align: center; border: 1px dashed #CBD5E0; border-radius: 8px; color: #718096;">
				No pending timesheets for approval.
			</div>

			<div v-else class="approvals-list">
				<div v-for="grp in groupedEmployees" :key="grp.employee" class="approval-card" style="margin-bottom: 1rem; border: 1px solid #E2E8F0; border-radius: 8px; padding: 1.25rem; background: #fff;">
					<div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 0.75rem;">
						<div>
							<h4 style="margin: 0; font-size: 1.1rem; color: #2D3748;">{{ grp.employee_name }} <span style="font-size: 0.9rem; font-weight: normal; color: #718096;">({{ grp.employee }})</span></h4>
							<span style="font-size: 0.85rem; color: #718096; margin-top: 2px; display: inline-block;">
								Period: <b>{{ grp.date_range }}</b> &bull; {{ grp.timesheets.length }} pending day(s)
							</span>
						</div>
						<div style="text-align: right;">
							<div style="font-size: 1.15rem; font-weight: 700; color: #2B6CB0;">{{ grp.total_hours }} hrs</div>
						</div>
					</div>

					<!-- Group level action buttons -->
					<div style="display: flex; justify-content: space-between; align-items: center; padding: 0.5rem 0; border-top: 1px solid #EDF2F7; border-bottom: 1px solid #EDF2F7;">
						<button class="btn btn-xs btn-default" @click="toggleExpand(grp.employee)">
							{{ isExpanded(grp.employee) ? '▲ Hide Daily Breakdown' : '▼ View Daily Breakdown (' + grp.timesheets.length + ' Days)' }}
						</button>
						<div style="display: flex; gap: 0.5rem;">
							<button class="btn btn-sm btn-success" style="font-weight: 600; background-color: #28a745; border-color: #28a745; color: #fff;" @click="approveEmployeeTimesheets(grp)">
								Approve All
							</button>
							<button class="btn btn-sm btn-danger" style="font-weight: 600; background-color: #dc3545; border-color: #dc3545; color: #fff;" @click="rejectEmployeeTimesheets(grp)">
								Reject All
							</button>
						</div>
					</div>

					<!-- Expanded Daily Breakdown Table -->
					<div v-if="isExpanded(grp.employee)" style="margin-top: 0.75rem;">
						<table class="log-table" style="font-size: 0.85rem; width: 100%; border-collapse: collapse;">
							<thead>
								<tr style="background: #F7FAFC; border-bottom: 2px solid #E2E8F0;">
									<th style="padding: 6px 8px;">Date</th>
									<th style="padding: 6px 8px;">Timesheet</th>
									<th style="padding: 6px 8px;">Project & Activity</th>
									<th style="padding: 6px 8px; text-align: right;">Hours</th>
									<th style="padding: 6px 8px;">Notes</th>
									<th style="padding: 6px 8px; text-align: center;">Actions</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="ts in grp.timesheets" :key="ts.name" style="border-bottom: 1px solid #EDF2F7;">
									<td style="padding: 8px; font-weight: 600; vertical-align: top;">{{ formatDate(ts.start_date) }}</td>
									<td style="padding: 8px; vertical-align: top;"><span style="color: #4A5568; font-size: 0.8rem;">{{ ts.name }}</span></td>
									<td style="padding: 8px; vertical-align: top;">
										<div v-for="(l, i) in ts.logs" :key="i" style="margin-bottom: 3px;">
											<span style="font-weight: 600;">{{ l.project }}</span> &bull; {{ l.activity_type }} ({{ l.hours }} hrs)
										</div>
									</td>
									<td style="padding: 8px; text-align: right; font-weight: 700; vertical-align: top;">{{ ts.total_hours }} hrs</td>
									<td style="padding: 8px; color: #718096; vertical-align: top;">
										<div v-for="(l, i) in ts.logs" :key="i">{{ l.description }}</div>
									</td>
									<td style="padding: 8px; text-align: center; vertical-align: top; white-space: nowrap;">
										<button v-for="action in ts.transitions" 
												:key="action" 
												:class="getActionButtonClass(action)" 
												style="margin: 0 2px; padding: 3px 8px; font-size: 0.75rem;"
												@click="$emit('action', ts.name, action)">
											{{ action }}
										</button>
									</td>
								</tr>
							</tbody>
						</table>
					</div>
				</div>
			</div>
		</div>
	`,
	/* {% endraw %} */
	methods: {
		formatDate(dateStr) {
			if (!dateStr) return '';
			return frappe.datetime.str_to_user(dateStr);
		},
		toggleExpand(emp) {
			this.expandedEmployees[emp] = !this.expandedEmployees[emp];
		},
		isExpanded(emp) {
			return Boolean(this.expandedEmployees[emp]);
		},
		getActionButtonClass(action) {
			const a = action.toLowerCase();
			if (a.includes('reject') || a.includes('deny')) return 'btn btn-danger btn-xs';
			if (a.includes('cancel')) return 'btn btn-secondary btn-xs';
			return 'btn btn-primary btn-xs';
		},
		approveEmployeeTimesheets(grp) {
			const tsNames = grp.timesheets.map(t => t.name);
			this.$emit('bulk-action', tsNames, 'Approve');
		},
		rejectEmployeeTimesheets(grp) {
			const tsNames = grp.timesheets.map(t => t.name);
			this.$emit('bulk-action', tsNames, 'Reject');
		},
		bulkApproveAll() {
			const tsNames = this.pendingApprovals.map(t => t.name);
			this.$emit('bulk-action', tsNames, 'Approve');
		},
		bulkRejectAll() {
			const tsNames = this.pendingApprovals.map(t => t.name);
			this.$emit('bulk-action', tsNames, 'Reject');
		}
	}
};
