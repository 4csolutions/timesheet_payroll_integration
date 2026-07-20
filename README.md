# Timesheet Payroll Integration

A full-stack custom Frappe application designed to seamlessly integrate employee **Timesheets** with **HRMS Payroll** and **Attendance** modules. It automates daily attendance tracking, calculates monthly overtime via standard HRMS **Overtime Slips**, and allocates salary expenses across multiple projects and cost centers during payroll accrual.

---

## Features

### 1. Interactive & Workflow-Agnostic Timesheet Entry Dashboard
* **Dynamic Calendar View**: A custom Vue-based interface displaying the month/week days, logged hours, holidays, and leave statuses.
* **Daily Log Manager**: Pop-up row editor to log standard and overtime hours against projects. Includes mobile-responsive design.
* **Workflow-Agnostic Actions**: Automatically detects if an active workflow exists on `Timesheet`. 
  * If a workflow is active, it dynamically renders the permitted transition buttons (e.g. *Submit for Approval*, *Approve*, *Reject*).
  * If no workflow is active, it falls back to standard document statuses showing a simple *Submit* / *Cancel* button.
* **Holidays & Leaves Integration**: Displays holidays dynamically based on the employee's resolved Holiday List (falls back to Company's default) and highlights approved leaves. Future dates are greyed out and unclickable.

### 2. Standard Hours & Daily Limits
* Daily standard working hours cap (default `8.0` hours, max `12.0` hours).
* Displays period stats comparing logged standard hours vs. required standard hours.

### 3. Automated Attendance & Overtime Slip Integration
* Submitting a Timesheet automatically generates or updates daily **Attendance** records.
* Automatically marks days as **Present** and logs overtime hours directly onto the Attendance record (`overtime_hours`).
* Overtimes are captured and processed using standard HRMS **Overtime Slips**, which generate **Additional Salary** earnings for payroll processing. Salary Slip based on Timesheet is **not** required.

### 4. Multi-Project Expense Allocation
* Distributes basic salary and overtime expenses across different **Projects** and **Cost Centers** proportional to the logged standard and overtime hours.
* Overtime expense allocations are computed using precise component-to-overtime-type ratios.
* Cost Center resolution uses the following precedence order:
  1. Employee's Payroll Cost Center
  2. Project's Department Payroll Cost Center
  3. Project's designated Cost Center
  4. Employee's Department Payroll Cost Center
  5. Default Cost Center (Payroll Settings)
* Creates accrual **Journal Entries** split by projects, storing detailed audit logs in **Payroll Cost Allocation** records.

---

## Installation

You can install this app using the Frappe [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/your-repo/timesheet_payroll_integration.git --branch main
bench --site your_site_name install-app timesheet_payroll_integration
bench build --app timesheet_payroll_integration
```

---

## Configuration & Setup

### 1. Activity Types & Overtime Types
* Set up standard activities (e.g., *Planning*, *Research*) under **Activity Type**.
* Set up **Overtime Types** with linked salary components.
* For overtime activities, set the **Overtime Type** link field on the **Activity Type** document.

### 2. Holiday Lists & Workweeks
* Assign a **Holiday List** to the **Employee** (or set it as the default on the **Company** document).
* Ensure weekly offs (e.g., weekends) are populated.

### 3. Project-Specific Departments & Cost Centers
* To ensure accrual Journal Entries are booked against correct cost centers, populate the **`Cost Center`** or **`Department`** field on the **Project** document.

---

## Usage Workflow

```mermaid
graph TD
    A[Employee logs hours in Vue Calendar] --> B[Submit Timesheet]
    B -->|If Workflow Active| C[Manager Approves Timesheet]
    C -->|Auto-Submits Timesheet| D[Attendance auto-generated with overtime_hours]
    B -->|No Workflow| D
    D --> E[Create Overtime Slip for Employee]
    E -->|Generates Additional Salary| F[Create Payroll Entry]
    F --> G[Generate & Submit Salary Slips]
    G -->|Generates Accrual JV| H[Expenses allocated to Projects]
```

### Step 1: Logging Hours
* Navigate to the **Timesheet Entry** page.
* Select the month and week. Click on a workday to log hours in the Daily Logger.

### Step 2: Submission & Approval
* Click **Submit** (or **Submit for Approval** if workflow is active).
* The timesheet transitions to `Submitted` (or goes to `Pending Approval` for the HOD/HR Manager to action).

### Step 3: Overtime Processing
* Create an **Overtime Slip** for the employee and period to pull the approved overtime hours from Attendance.
* Submit the Overtime Slip to generate **Additional Salary** records.

### Step 4: Run Payroll
* Run **Payroll Entry** (salary slip based on timesheet is *not* checked).
* Create and Submit the **Salary Slips**. The system will automatically generate the accrual **Journal Entry** distributing expenses to projects.

---

## Testing

The application comes with an automated integration test suite. To execute the tests, run:

```bash
bench --site your_site_name execute timesheet_payroll_integration.timesheet_payroll_integration.test_app.run_tests
```

---

## License

This project is licensed under the [MIT License](license.txt).
