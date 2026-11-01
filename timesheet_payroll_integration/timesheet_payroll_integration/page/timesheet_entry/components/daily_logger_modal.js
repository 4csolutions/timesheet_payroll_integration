const DailyLoggerModal = {
	name: 'DailyLoggerModal',
	props: {
		visible: Boolean,
		date: String,
		logs: Array,
		projects: Array,
		activities: Array,
		extraFields: Array,
		limits: Object,
		isModalEditable: Boolean,
		loading: Boolean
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
			activitySearchResults: [],
			
			// Dynamic fields search state
			activeSearchFields: {}, // e.g. { 0: 'task' } -> row 0 active search field is 'task'
			searchQuery: '',
			searchResults: []
		};
	},
	template: `
		{% raw %}
		<div class="modal-overlay" v-if="visible">
			<div class="modal-content">
				<h3>Manage Allocation for {{ formatDate(date) }}</h3>
				<div class="modal-body" @scroll="onScroll">
					<table class="log-table">
						<thead>
							<tr>
								<th>Project</th>
								<th v-for="field in extraFields" :key="field.fieldname">{{ field.label }}</th>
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
										   :disabled="!isRowEditable(log)" />
									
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
								
								<!-- Dynamic Custom Fields -->
								<td v-for="field in extraFields" :key="field.fieldname" :data-label="field.label">
									<template v-if="field.fieldtype === 'Link'">
										<input type="text" 
											   class="form-control" 
											   :placeholder="'Search ' + field.label + '...'" 
											   :value="activeSearchFields[idx] === field.fieldname ? searchQuery : log[field.fieldname]" 
											   @focus="onFieldFocus(idx, field, log, $event)" 
											   @input="onFieldInput(idx, $event.target.value)" 
											   @blur="onFieldBlur(idx)"
											   :disabled="!isRowEditable(log) || (field.depends_on && !log[field.depends_on])" />
										
										<div class="project-search-dropdown" v-if="activeSearchFields[idx] === field.fieldname && (searchResults.length > 0 || searchQuery)" :style="dropdownStyle">
											<div v-if="searchResults.length === 0" class="search-item-empty">
												No results found
											</div>
											<div v-for="opt in searchResults" 
												 :key="opt.value" 
												 class="search-item" 
												 @mousedown="selectFieldOption(idx, field.fieldname, opt.value)">
												<div class="search-item-title"><strong>{{ opt.value }}</strong> - {{ opt.label }}</div>
												<div class="search-item-desc" v-if="opt.description" style="font-size: 0.75rem; color: #718096; margin-top: 2px;">{{ opt.description }}</div>
											</div>
										</div>
									</template>
									<template v-else>
										<input type="text" v-model="log[field.fieldname]" class="form-control" :disabled="!isRowEditable(log)" />
									</template>
								</td>

								<td data-label="Activity Type">
									<input type="text" 
										   class="form-control" 
										   placeholder="Type to search activity..." 
										   :value="activeActivitySearchIdx === idx ? activitySearchQuery : log.activity_type" 
										   @focus="onActivityFocus(idx, log.activity_type, $event)" 
										   @input="onActivityInput(idx, $event.target.value)" 
										   @blur="onActivityBlur(idx)"
										   :disabled="!isRowEditable(log)" />
									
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
									<input type="number" v-model.number="log.hours" class="form-control" style="width: 80px;" min="0.01" step="0.01" :disabled="!isRowEditable(log)" />
								</td>
								<td data-label="Description">
									<input type="text" v-model="log.description" class="form-control" placeholder="Optional notes" :disabled="!isRowEditable(log)" />
								</td>
								<td data-label="Action" v-if="isModalEditable">
									<button class="btn btn-danger" @click="deleteRow(idx)" v-if="isRowEditable(log)">Delete</button>
									<span v-else class="badge badge-secondary" style="font-size: 0.75rem;">{{ log.workflow_state || 'Locked' }}</span>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
				<div class="modal-actions" style="margin-top: 1rem; display: flex; justify-content: space-between; align-items: center;">
					<button class="btn btn-secondary" @click="addRow()" v-if="isModalEditable">+ Add Row</button>
					<div v-else></div>
					<div class="modal-actions-right">
						<button class="btn btn-secondary" :disabled="loading" @click="$emit('close')" style="margin-right: 0.5rem;">{{ isModalEditable ? 'Cancel' : 'Close' }}</button>
						<button class="btn btn-primary" :disabled="loading || !isModalEditable" @click="!loading && $emit('save', logs)" v-if="isModalEditable">
							{{ loading ? 'Saving...' : 'Save Allocation' }}
						</button>
					</div>
				</div>
			</div>
		</div>
		{% endraw %}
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
			this.activeSearchFields = {};
			this.searchResults = [];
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
		onFieldFocus(idx, field, log, event) {
			this.activeSearchFields[idx] = field.fieldname;
			this.searchQuery = log[field.fieldname] || '';
			
			let filters = {};
			if (field.depends_on) {
				filters[field.depends_on] = log[field.depends_on];
			}
			
			this.searchLinkData(field.options, this.searchQuery, filters);
			if (event && event.target) {
				const rect = event.target.getBoundingClientRect();
				this.dropdownStyle = {
					top: `${rect.bottom}px`,
					left: `${rect.left}px`,
					width: `${rect.width}px`
				};
			}
		},
		onFieldInput(idx, val) {
			this.searchQuery = val;
			const field = this.extraFields.find(f => f.fieldname === this.activeSearchFields[idx]);
			if (field) {
				let filters = {};
				if (field.depends_on) {
					filters[field.depends_on] = this.logs[idx][field.depends_on];
				}
				this.searchLinkData(field.options, val, filters);
			}
		},
		onFieldBlur(idx) {
			setTimeout(() => {
				if (this.activeSearchFields[idx]) {
					this.activeSearchFields[idx] = null;
					this.searchResults = [];
				}
			}, 250);
		},
		selectFieldOption(idx, fieldname, value) {
			this.logs[idx][fieldname] = value;
			this.activeSearchFields[idx] = null;
			this.searchResults = [];
			this.searchQuery = '';
		},
		searchLinkData(doctype, txt, filters) {
			frappe.call({
				method: 'frappe.desk.search.search_link',
				args: { doctype, txt, filters },
				callback: (r) => {
					this.searchResults = r.message || [];
				}
			});
		},
		addRow() {
			const totalExistingHours = (this.logs || []).reduce((sum, l) => sum + parseFloat(l.hours || 0), 0);
			const standardHours = (this.limits && this.limits.standard) ? this.limits.standard : 8.0;
			const remainingHours = Math.max(0, standardHours - totalExistingHours);
			const defaultHours = remainingHours > 0 ? parseFloat(remainingHours.toFixed(2)) : 1.0;

			let row = { project: '', activity_type: '', hours: defaultHours, description: '' };
			if (this.extraFields) {
				for (let f of this.extraFields) {
					row[f.fieldname] = '';
				}
			}
			this.logs.push(row);
		},
		isRowEditable(log) {
			if (!this.isModalEditable) return false;
			const state = log.workflow_state || log.status;
			return state === 'Draft' || !state;
		},
		deleteRow(idx) {
			this.logs.splice(idx, 1);
		}
	}
};
