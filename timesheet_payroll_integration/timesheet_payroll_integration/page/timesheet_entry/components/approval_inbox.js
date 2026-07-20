const ApprovalInbox = {
	name: 'ApprovalInbox',
	props: {
		pendingApprovals: Array
	},
	emits: ['action'],
	template: `
		<div>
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
					
					<!-- Expandable list of logs -->
					<div style="margin-top: 0.75rem; border-top: 1px solid #EDF2F7; padding-top: 0.75rem;">
						<details>
							<summary style="cursor: pointer; font-size: 0.85rem; color: #3182CE; font-weight: 600;">View Daily Breakdown</summary>
							<table class="log-table" style="margin-top: 0.5rem; font-size: 0.85rem;">
								<thead>
									<tr>
										<th>Date</th>
										<th>Project</th>
										<th>Activity Type</th>
										<th>Hours</th>
										<th>Description</th>
									</tr>
								</thead>
								<tbody>
									<tr v-for="(l, i) in ts.logs" :key="i">
										<td>{{ formatDate(l.from_time) }}</td>
										<td>{{ l.project }}</td>
										<td>{{ l.activity_type }}</td>
										<td>{{ l.hours }} hrs</td>
										<td>{{ l.description || '' }}</td>
									</tr>
								</tbody>
							</table>
						</details>
					</div>

					<div style="display: flex; justify-content: flex-end; gap: 0.5rem; margin-top: 1rem;">
						<button v-for="action in ts.transitions" 
								:key="action" 
								:class="getActionButtonClass(action)" 
								@click="$emit('action', ts.name, action)">
							{{ action }}
						</button>
					</div>
				</div>
			</div>
		</div>
	`,
	methods: {
		formatDate(dateStr) {
			if (!dateStr) return '';
			return frappe.datetime.str_to_user(dateStr);
		},
		getActionButtonClass(action) {
			const a = action.toLowerCase();
			if (a.includes('reject') || a.includes('deny')) return 'btn btn-danger';
			if (a.includes('cancel')) return 'btn btn-secondary';
			return 'btn btn-primary';
		}
	}
};
