# Sentio — ServiceNow Build Agent Prompt & Manual Setup

Use the prompt below with **ServiceNow Build Agent** (in your ServiceNow Personal Developer Instance) to configure the required table, Flow Designer workflow, limited-permission integration account, and synthetic demo records.

---

## 1. Copy-Paste Prompt for ServiceNow Build Agent

```text
Create a scoped or global application for "Sentio Early Warning Support Tasks" with the following minimal configuration:

1. Custom Table:
   - Table Name: u_sentio_support_task (Label: Sentio Support Task)
   - Extends: Task (task) so it inherits number, short_description, description, state, sys_created_on, and sys_updated_on.
   - Auto-number prefix: SNT

2. Custom Fields on u_sentio_support_task:
   - u_student_id (String, 40, Mandatory)
   - u_assigned_department (Choice/String, 100: Academic Advising, Peer Mentoring & Tutoring, Student Wellbeing, Financial Aid, Accessibility Services)
   - u_operational_priority (Choice, 20: high, medium, low)
   - u_coordinator_approved (True/False, default false, Mandatory)
   - u_follow_up_notes (String, 1000)

3. Assignment Groups:
   - Create support assignment groups matching the 5 departments above.

4. Flow Designer Workflow ("Sentio Department Routing"):
   - Trigger: Record Created on u_sentio_support_task where u_coordinator_approved is true.
   - Actions:
     a. Route assignment_group based on u_assigned_department.
     b. Update state to "In Progress" (2) and append a work note: "Routed to [u_assigned_department] after Wellbeing Coordinator approval."

5. Integration Role & Account:
   - Create a dedicated non-admin integration role (e.g., x_sentio_api) with REST Table API (read, create, write) access ONLY on u_sentio_support_task.
   - Create a dedicated integration user (sentio_api_user) assigned only this role (not admin).

6. Synthetic Demo Records:
   - Insert 3 synthetic test records in u_sentio_support_task for DEMO-STU-01 (Academic Advising), DEMO-STU-02 (Financial Aid), and DEMO-STU-03 (Accessibility Services) with u_coordinator_approved = true.
```

---

## 2. Manual Configuration Alternative (If Not Using Build Agent)

1. **Create Table (`System Definition → Tables → New`):**
   - Label: `Sentio Support Task`, Name: `u_sentio_support_task`, Extends: `Task`.
   - Enable **Auto-number** with prefix `SNT`.
2. **Add Columns (`u_sentio_support_task`):**
   - `u_student_id` (String, 40)
   - `u_assigned_department` (String, 100)
   - `u_operational_priority` (String, 20)
   - `u_coordinator_approved` (True/False)
   - `u_follow_up_notes` (String, 1000)
3. **Create Flow (`Process Automation → Flow Designer → New Flow`):**
   - Name: `Sentio Department Routing`
   - Trigger: `Created` on `Sentio Support Task` where `Coordinator Approved is true`.
   - Action: `Update Record` → set `State` to `In Progress` and set `Assignment group` / `Work notes` based on `u_assigned_department`.
   - Activate the flow.
4. **Create Limited-Permission Integration User (`User Administration → Users → New`):**
   - Create user `sentio_api_user` with `Web service access only` checked.
   - Grant ACLs (`read`, `create`, `write`) on `u_sentio_support_task` via a custom role instead of `admin`.
   - Store these credentials in `.env` (`SERVICENOW_USERNAME`, `SERVICENOW_PASSWORD`, `SERVICENOW_INSTANCE_URL`, `SERVICENOW_MODE=live`).
