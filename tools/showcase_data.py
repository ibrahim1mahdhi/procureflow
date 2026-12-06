"""Build a realistic 6-month procurement history on a demo database (for screenshots and demos).

Run with the Odoo shell on a database where ProcureFlow is installed WITH demo data:

    odoo shell -c odoo.conf -d procureflow_dev --no-http < procureflow/tools/showcase_data.py

Everything goes through the module's business methods (submit, approve, reject, RFQ wizard,
offer selection, receptions), so the resulting data is consistent with real usage.
"""

from datetime import datetime, time, timedelta
import random

from dateutil.relativedelta import relativedelta

from odoo import Command, fields

random.seed(19)
env = env(user=env.ref("base.user_admin"))  # noqa: F821 — provided by `odoo shell`
ref = env.ref
today = fields.Date.today()

departments = [ref("hr.dep_rd"), ref("hr.dep_sales"), ref("hr.dep_management"), ref("hr.dep_ps")]
vendors = [ref("base.res_partner_1"), ref("base.res_partner_4"), ref("base.res_partner_12")]

# Budget for Professional Services (the demo data covers R&D, Sales and Management)
if not env["procureflow.budget"].search([("department_id", "=", ref("hr.dep_ps").id), ("state", "=", "active")]):
    env["procureflow.budget"].create(
        {
            "name": f"Professional Services — {today.year}",
            "department_id": ref("hr.dep_ps").id,
            "date_from": today.replace(month=1, day=1),
            "date_to": today.replace(month=12, day=31),
            "amount": 18000,
            "state": "active",
        }
    )

# Purchasable demo products, each sold by the three vendors at slightly different prices
products = env["product.product"].search([("purchase_ok", "=", True), ("standard_price", ">", 0)], limit=12)
for product in products:
    if len(product.seller_ids) < 2:
        base = product.standard_price or 100.0
        product.seller_ids = [
            Command.create(
                {
                    "partner_id": v.id,
                    "price": round(base * random.uniform(0.85, 1.1), 2),
                    "delay": random.randint(2, 10),
                }
            )
            for v in vendors
        ]

TITLES = [
    "Workstations for new hires",
    "Meeting room furniture",
    "Replacement office chairs",
    "Storage for the archive room",
    "Standing desks pilot",
    "Customer demo equipment",
    "Open space reorganisation",
    "Training room setup",
    "Ergonomic accessories",
    "Reception area refresh",
    "Remote team equipment",
    "Lab furniture",
]
REJECTIONS = [
    "Not a priority this quarter",
    "Please consolidate with the Q3 request",
    "Existing stock can cover this need",
]

# Fate of each request, weighted by age: older requests are mostly completed.
OLD_FATES = ["received"] * 6 + ["partial", "rejected"]
RECENT_FATES = [
    "draft",
    "manager_approval",
    "director_approval",
    "approved",
    "sourcing",
    "ordered",
    "partial",
    "received",
    "rejected",
]


def dt(day, hour=10):
    return datetime.combine(day, time(hour))


def receive(order, ratio):
    for picking in order.picking_ids.filtered(lambda p: p.state not in ("done", "cancel")):
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty if ratio >= 1 else max(1, int(move.product_uom_qty * ratio))
        action = picking.button_validate()
        if isinstance(action, dict) and action.get("res_model") == "stock.backorder.confirmation":
            wizard = env[action["res_model"]].with_context(action["context"]).create({})
            wizard.process()


created = 0
for months_ago in range(5, -1, -1):
    month_start = today.replace(day=1) - relativedelta(months=months_ago)
    for _ in range(random.randint(4, 6)):
        last_day = min(today, month_start + relativedelta(months=1, days=-1))
        day = month_start + timedelta(days=random.randint(0, max(0, (last_day - month_start).days)))
        fate = random.choice(OLD_FATES if months_ago >= 2 else RECENT_FATES)
        lines = [
            Command.create({"product_id": p.id, "quantity": random.randint(1, 6)})
            for p in random.sample(list(products), random.randint(1, 3))
        ]
        request = env["procureflow.request"].create(
            {
                "title": random.choice(TITLES),
                "department_id": random.choice(departments).id,
                "date_request": day,
                "date_required": day + timedelta(days=random.randint(10, 30)),
                "priority": "1" if random.random() < 0.2 else "0",
                "justification": "Created by the ProcureFlow showcase script.",
                "line_ids": lines,
            }
        )
        created += 1
        if fate == "draft":
            continue

        if request.budget_status == "exceeded":
            request.exception_reason = "Unplanned need validated in the monthly operations review."
        request.action_submit()
        if fate == "rejected":
            request._do_reject(random.choice(REJECTIONS))
            continue
        if fate == "manager_approval":
            continue  # left waiting for the department manager (or the directors)
        if fate == "director_approval" and request.state == "manager_approval" and request.approval_level == "director":
            request.action_approve()  # manager approved, now waiting for a director
            continue
        while request.state in ("manager_approval", "director_approval"):
            request.action_approve()
        request.approved_date = dt(day + timedelta(days=1))
        if fate == "approved":
            continue

        wizard = env["procureflow.rfq.wizard"].create(
            {
                "request_id": request.id,
                "vendor_ids": [Command.set([v.id for v in random.sample(vendors, random.randint(2, 3))])],
            }
        )
        wizard.action_create_rfqs()
        if fate == "sourcing":
            continue

        best = min(request.purchase_order_ids, key=lambda o: o.amount_total)
        best.action_procureflow_select_offer()
        best.date_approve = dt(day + timedelta(days=3))
        if fate == "ordered":
            continue
        receive(best, 0.5 if fate == "partial" else 1.0)

env["procureflow.budget"]._cron_check_budget_alerts()
env.cr.commit()
print(f"ProcureFlow showcase: {created} requests created")
