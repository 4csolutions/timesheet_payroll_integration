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
			projectSearchResults: [],
			dropdownStyle: {},
			activeActivitySearchIdx: null,
			activitySearchQuery: '',
			activitySearchResults: []
		};
	},
	template: `
		<div class="modal-overlay" v-if="visible">
			<div class="modal-content">
				<h3>Manage Allocation for {{ formatDate(date) }}</h3>
				<div class="modal-body" @scroll="onScroll">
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
								<td data-label="Project">
									<input type="text" 
										   class="form-control" 
										   placeholder="Type to search project..." 
										   :value="activeSearchIdx === idx ? projectSearchQuery : getProjectDisplay(log.project)" 
										   @focus="onProjectFocus(idx, log.project, $event)" 
										   @input="onProjectInput(idx, $event.target.value)" 
										   @blur="onProjectBlur(idx)"
										   :disabled="!isModalEditable" />
									
									<div class="project-search-dropdown" v-if="activeSearchIdx === idx && (projectSearchResults.length > 0 || projectSearchQuery)" :style="dropdownStyle">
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
									<input type="text" 
										   class="form-control" 
										   placeholder="Type to search activity..." 
										   :value="activeActivitySearchIdx === idx ? activitySearchQuery : log.activity_type" 
										   @focus="onActivityFocus(idx, log.activity_type, $event)" 
										   @input="onActivityInput(idx, $event.target.value)" 
										   @blur="onActivityBlur(idx)"
										   :disabled="!isModalEditable" />
									
									<div class="project-search-dropdown" v-if="activeActivitySearchIdx === idx && (activitySearchResults.length > 0 || activitySearchQuery)" :style="dropdownStyle">
										<div v-if="activitySearchResults.length === 0" class="search-item-empty">
											No activities found
										</div>
										<div v-for="opt in activitySearchResults" 
											 :key="opt.name" 
											 class="search-item" 
											 @mousedown="selectActivity(idx, opt.name)">
											<div class="search-item-title"><strong>{{ opt.name }}</strong></div>
										</div>
									</div>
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
		onProjectFocus(idx, currentVal, event) {
			this.activeSearchIdx = idx;
			this.projectSearchQuery = currentVal || '';
			this.searchProjects(currentVal || '');
			if (event && event.target) {
				const rect = event.target.getBoundingClientRect();
				this.dropdownStyle = {
					top: `${rect.bottom}px`,
					left: `${rect.left}px`,
					width: `${rect.width}px`
				};
			}
		},
		onScroll() {
			this.activeSearchIdx = null;
			this.projectSearchResults = [];
			this.activeActivitySearchIdx = null;
			this.activitySearchResults = [];
		},
		onProjectInput(idx, val) {
			this.projectSearchQuery = val;
			this.searchProjects(val);
		},
		onActivityFocus(idx, currentVal, event) {
			this.activeActivitySearchIdx = idx;
			this.activitySearchQuery = currentVal || '';
			this.searchActivities(currentVal || '');
			if (event && event.target) {
				const rect = event.target.getBoundingClientRect();
				this.dropdownStyle = {
					top: `${rect.bottom}px`,
					left: `${rect.left}px`,
					width: `${rect.width}px`
				};
			}
		},
		onActivityInput(idx, val) {
			this.activitySearchQuery = val;
			this.searchActivities(val);
		},
		onActivityBlur(idx) {
			setTimeout(() => {
				if (this.activeActivitySearchIdx === idx) {
					this.activeActivitySearchIdx = null;
					this.activitySearchResults = [];
				}
			}, 250);
		},
		selectActivity(idx, activityName) {
			this.logs[idx].activity_type = activityName;
			this.activeActivitySearchIdx = null;
			this.activitySearchResults = [];
			this.activitySearchQuery = '';
		},
		searchActivities(txt) {
			if (!txt) {
				this.activitySearchResults = this.activities;
			} else {
				const query = txt.toLowerCase();
				this.activitySearchResults = this.activities.filter(a => 
					a.name.toLowerCase().includes(query)
				);
			}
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
