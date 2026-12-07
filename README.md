# ProcureFlow — Advanced Procurement Management (Odoo 19)

A purchase request and approval process on top of Odoo Purchase: departmental requests, multi-level approval, budgets with exceptional approvals, multi-vendor RFQs with offer comparison, receipt tracking, an OWL dashboard and a PDF report with QR code.

Works on **Odoo 19 Community and Enterprise** (depends only on `purchase_stock`, `hr`, `mail`).

![Dashboard](docs/screenshots/dashboard.webp)

## Business process

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> ManagerApproval: Submit
    Draft --> DirectorApproval: Submit (department without manager)
    ManagerApproval --> Approved: Manager approves (amount < threshold)
    ManagerApproval --> DirectorApproval: Manager approves (amount ≥ threshold or budget exception)
    DirectorApproval --> Approved: Director approves
    ManagerApproval --> Rejected: Reject (with reason)
    DirectorApproval --> Rejected
    Approved --> Sourcing: Request quotations (1 RFQ per vendor)
    Sourcing --> Ordered: Select best offer (others cancelled)
    Ordered --> Received: All receipts validated
    Rejected --> Draft: Reset
    Draft --> Cancelled
    Approved --> Cancelled
    Sourcing --> Cancelled
```

## Business rules

| Rule | Implementation |
|------|----------------|
| Request below the threshold → department manager approval | `approval_level = manager` |
| Request at or above the threshold (default 5,000) → manager, then director | `approval_level = director`, threshold in Settings |
| Department without a manager user → directors approve directly | `action_submit` |
| Nobody approves their own request | `_user_can_approve` (administrators excepted) |
| Budget exceeded → **blocked**, or allowed with a written justification and a **mandatory director approval** | Company policy `procureflow_budget_policy` |
| Budget usage ≥ alert threshold (default 80 %) → activity for the department manager, once | `_check_usage_alert` + daily cron |
| A purchase order coming from a request cannot be confirmed unless the request is approved | `purchase.order._confirmation_error_message` |
| Selecting an offer confirms it and cancels the competing RFQs | `action_procureflow_select_offer` |
| Budget consumption = estimated amount while sourcing, then the **confirmed order amount** | `committed_amount` |
| Partial / full receipts are reflected on the request; fully received → `Received` | `stock.picking._action_done` |
| Lines are locked after submission; only draft/cancelled requests can be deleted | `write`, `_unlink_only_draft` |

## Features

- **Purchase requests**: lines with estimated price (best vendor price, else cost), suggested vendor, priority, needed-by date, justification, approval history, chatter and activities.
- **Approvals**: activities scheduled for the right approver, closed with feedback; rejection wizard with mandatory reason; requester notified.
- **Budgets** per department and period: consumed / remaining / usage %, overlap protection, alert activity, list with progress bars.
- **Sourcing**: RFQ wizard (vendors preselected from the products' best sellers), comparison view grouped by vendor, one-click offer selection.
- **Dashboard** (OWL + Chart.js, Odoo palette, light/dark): period (month / quarter / year) and department filters; KPIs (to approve, in approval, committed, average approval time, savings vs. the most expensive competing offer, awaiting receipt); committed spend by department over 6 months, requests by status, top vendors, budget usage, recent requests — all clickable.
- **Native Odoo UI**: counter banner on the request list and kanban (my requests / to approve, each tile applies the matching filter), approval stepper and budget gauge on the request form, kanban cards coloured by budget status, budget kanban with usage bars.
- **Reporting**: kanban by status, pivot and graph views, PDF request with **QR code** and approval history.
- **Security**: groups *Requester → Approver → Director → Administrator*; record rules (requesters see their requests, managers those of the departments they manage, directors and buyers everything); multi-company rules.

## Screenshots

| Requests (list + counters) | Requests (kanban) |
|---|---|
| ![List](docs/screenshots/requests-list.webp) | ![Kanban](docs/screenshots/requests-kanban.webp) |
| **Request form: approval stepper and budget gauge** | **Budgets** |
| ![Form](docs/screenshots/request-form.webp) | ![Budgets](docs/screenshots/budgets.webp) |

## Installation

```bash
# addons path must include the folder containing procureflow/
odoo -d mydb -i procureflow
```

Then: *Settings → ProcureFlow* (threshold, budget policy, alert %), *ProcureFlow → Budgets*, and assign the ProcureFlow groups to users. Department managers are taken from *Employees → Departments → Manager* (the manager must have a user).

> QR codes in PDF reports need ReportLab's rendering backend. On a pip-installed Odoo 19 under Linux, install `rl-renderPM==4.0.3` in the virtualenv.

## Tests

36 automated tests (workflow, permissions, record rules, budgets, purchase integration, partial receipts, dashboard, counters, approval steps):

```bash
odoo -d test_db -i procureflow --test-tags /procureflow --stop-after-init
```

## Demo data

Installing with demo data creates budgets for R&D, Sales and Management and two draft requests. For a realistic 6-month history (approvals, RFQs, orders, partial receipts), run:

```bash
odoo shell -d mydb --no-http < procureflow/tools/showcase_data.py
```

## Author

Ibrahim Mahdhi — LGPL-3
