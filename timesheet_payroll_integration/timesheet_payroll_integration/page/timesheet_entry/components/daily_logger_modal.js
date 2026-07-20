const DailyLoggerModal = {
	name: 'DailyLoggerModal',
	props: {
		visible: Boolean,
		date: String,
		logs: Array,
		projects: Array,
		activities: Array,
		limits: Object,
		isModalEditable: Boolean
	},
	emits: ['close', 'save', 'add-project'],
	data() {
		return {
			activeSearchIdx: null,
			projectSearchQuery: '',
			projectSearchResults: []
		};
	},
	template: `
		<div class="modal-overlay" v-if="visible">
			<div class="modal-content">
				<h3>Manage Allocation for {{ formatDate(date) }}</h3>
				<div class="modal-body">
					<table class="log-table">
						<thead>
							<tr>
								<th>Project</th>
								<th>Activity Type</th>
								<th>Hours</th>
								<th>Description</th>
								<th v-if="isModalEditable">Action</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="(log, idx) in logs" :key="idx">
								<td data-label="Project" style="position: relative;">
									<input type="text" 
										   class="form-control" 
										   placeholder="Type to search project..." 
										   :value="activeSearchIdx === idx ? projectSearchQuery : getProjectDisplay(log.project)" 
										   @focus="onProjectFocus(idx, log.project)" 
										   @input="onProjectInput(idx, $event.target.value)" 
										   @blur="onProjectBlur(idx)"
										   :disabled="!isModalEditable" />
									
									<div class="project-search-dropdown" v-if="activeSearchIdx === idx && (projectSearchResults.length > 0 || projectSearchQuery)">
										<div v-if="projectSearchResults.length === 0" class="search-item-empty">
											No projects found
										</div>
										<div v-for="opt in projectSearchResults" 
											 :key="opt.value" 
											 class="search-item" 
											 @mousedown="selectProject(idx, opt)">
											<div class="search-item-title"><strong>{{ opt.value }}</strong> - {{ opt.label }}</div>
											<div class="search-item-desc" style="font-size: 0.75rem; color: #718096; margin-top: 2px;">{{ opt.description }}</div>
										</div>
									</div>
								</td>
								<td data-label="Activity Type">
									<select v-model="log.activity_type" class="form-control" :disabled="!isModalEditable">
										<option value="">Select Activity</option>
										<option v-for="a in activities" :key="a.name" :value="a.name">{{ a.name }}</option>
									</select>
								</td>
								<td data-label="Hours">
									<input type="number" v-model.number="log.hours" class="form-control" style="width: 80px;" min="0.5" step="0.5" :disabled="!isModalEditable" />
								</td>
								<td data-label="Description">
									<input type="text" v-model="log.description" class="form-control" placeholder="Optional notes" :disabled="!isModalEditable" />
								</td>
								<td data-label="Action" v-if="isModalEditable">
									<button class="btn btn-danger" @click="deleteRow(idx)">Delete</button>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
				<div class="modal-actions" style="margin-top: 1rem; display: flex; justify-content: space-between; align-items: center;">
					<button class="btn btn-secondary" @click="addRow()" v-if="isModalEditable">+ Add Row</button>
					<div v-else></div>
					<div class="modal-actions-right">
						<button class="btn btn-secondary" @click="$emit('close')" style="margin-right: 0.5rem;">{{ isModalEditable ? 'Cancel' : 'Close' }}</button>
						<button class="btn btn-primary" @click="$emit('save', logs)" v-if="isModalEditable">Save Allocation</button>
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
		getProjectDisplay(projectId) {
			if (!projectId) return '';
			const p = this.projects.find(x => x.name === projectId);
			return p ? `${p.name} - ${p.project_name}` : projectId;
		},
		onProjectFocus(idx, currentVal) {
			this.activeSearchIdx = idx;
			this.projectSearchQuery = currentVal || '';
			this.searchProjects(currentVal || '');
		},
		onProjectInput(idx, val) {
			this.projectSearchQuery = val;
			this.searchProjects(val);
		},
		onProjectBlur(idx) {
			setTimeout(() => {
				if (this.activeSearchIdx === idx) {
					this.activeSearchIdx = null;
					this.projectSearchResults = [];
				}
			}, 250);
		},
		selectProject(idx, option) {
			this.logs[idx].project = option.value;
			this.$emit('add-project', option);
			this.activeSearchIdx = null;
			this.projectSearchResults = [];
			this.projectSearchQuery = '';
		},
		searchProjects(txt) {
			frappe.call({
				method: 'frappe.desk.search.search_link',
				args: {
					doctype: 'Project',
					txt: txt,
					filters: {}
				},
				callback: (r) => {
					if (r.message) {
						this.projectSearchResults = r.message;
					} else {
						this.projectSearchResults = [];
					}
				}
			});
		},
		addRow() {
			this.logs.push({ project: '', activity_type: '', hours: 8.0, description: '' });
		},
		deleteRow(idx) {
			this.logs.splice(idx, 1);
		}
	}
};
