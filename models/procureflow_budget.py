from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# Request states that commit budget (draft, in-approval, rejected and cancelled requests do not).
COMMITTED_STATES = ("approved", "sourcing", "ordered", "received")


class ProcureflowBudget(models.Model):
    _name = "procureflow.budget"
    _description = "Departmental Purchase Budget"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_from desc, department_id"

    name = fields.Char(required=True, tracking=True)
    department_id = fields.Many2one("hr.department", required=True, tracking=True, index=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_from = fields.Date(string="Start Date", required=True, tracking=True)
    date_to = fields.Date(string="End Date", required=True, tracking=True)
    amount = fields.Monetary(string="Budget", required=True, tracking=True)
    state = fields.Selection(
        [("draft", "Draft"), ("active", "Active"), ("closed", "Closed")],
        default="draft",
        required=True,
        tracking=True,
    )
    consumed_amount = fields.Monetary(compute="_compute_consumption", string="Consumed")
    remaining_amount = fields.Monetary(compute="_compute_consumption", string="Remaining")
    usage_percent = fields.Float(compute="_compute_consumption", string="Usage (%)")
    request_count = fields.Integer(compute="_compute_consumption")
    alert_sent = fields.Boolean(copy=False, help="Technical: the usage alert has already been sent for this budget.")

    _check_dates = models.Constraint("CHECK(date_from <= date_to)", "The start date must be before the end date.")
    _check_amount = models.Constraint("CHECK(amount >= 0)", "The budget amount cannot be negative.")

    def _committed_requests(self):
        self.ensure_one()
        # sudo: consumption must include every request of the department, not only the ones the user can read.
        return (
            self.env["procureflow.request"]
            .sudo()
            .search(
                [
                    ("department_id", "=", self.department_id.id),
                    ("company_id", "=", self.company_id.id),
                    ("state", "in", COMMITTED_STATES),
                    ("date_request", ">=", self.date_from),
                    ("date_request", "<=", self.date_to),
                ]
            )
        )

    @api.depends("amount", "date_from", "date_to", "department_id")
    def _compute_consumption(self):
        for budget in self:
            if not budget.department_id or not budget.date_from or not budget.date_to:
                budget.consumed_amount = budget.remaining_amount = budget.usage_percent = budget.request_count = 0
                continue
            requests = budget._committed_requests()
            consumed = sum(requests.mapped("committed_amount"))
            budget.consumed_amount = consumed
            budget.remaining_amount = budget.amount - consumed
            budget.usage_percent = (consumed / budget.amount * 100.0) if budget.amount else 0.0
            budget.request_count = len(requests)

    @api.constrains("department_id", "date_from", "date_to", "state", "company_id")
    def _check_overlap(self):
        for budget in self.filtered(lambda b: b.state == "active"):
            overlapping = self.search_count(
                [
                    ("id", "!=", budget.id),
                    ("state", "=", "active"),
                    ("department_id", "=", budget.department_id.id),
                    ("company_id", "=", budget.company_id.id),
                    ("date_from", "<=", budget.date_to),
                    ("date_to", ">=", budget.date_from),
                ]
            )
            if overlapping:
                raise ValidationError(
                    _("Department %s already has an active budget overlapping this period.", budget.department_id.name)
                )

    @api.model
    def _get_active_budget(self, department, date, company):
        if not department or not date:
            return self.browse()
        return self.search(
            [
                ("state", "=", "active"),
                ("department_id", "=", department.id),
                ("company_id", "=", company.id),
                ("date_from", "<=", date),
                ("date_to", ">=", date),
            ],
            limit=1,
        )

    def action_activate(self):
        self.write({"state": "active"})

    def action_close(self):
        self.write({"state": "closed"})

    def action_reset_draft(self):
        self.write({"state": "draft", "alert_sent": False})

    def action_view_requests(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Committed Requests"),
            "res_model": "procureflow.request",
            "view_mode": "list,form",
            "domain": [("id", "in", self._committed_requests().ids)],
        }

    def _check_usage_alert(self):
        """Notify the department manager once when usage crosses the company alert threshold."""
        for budget in self.filtered(lambda b: b.state == "active" and not b.alert_sent and b.amount):
            threshold = budget.company_id.procureflow_budget_alert_threshold
            if budget.usage_percent < threshold:
                continue
            body = _(
                "Budget usage reached %(usage).0f%% (%(consumed)s of %(amount)s).",
                usage=budget.usage_percent,
                consumed=budget.currency_id.format(budget.consumed_amount),
                amount=budget.currency_id.format(budget.amount),
            )
            budget.message_post(body=body, subtype_xmlid="mail.mt_note")
            manager_user = budget.department_id.manager_id.user_id
            if manager_user:
                budget.activity_schedule(
                    "procureflow.mail_activity_budget_alert",
                    user_id=manager_user.id,
                    summary=_("Budget %(usage).0f%% used", usage=budget.usage_percent),
                    note=body,
                )
            budget.alert_sent = True

    @api.model
    def _cron_check_budget_alerts(self):
        self.search([("state", "=", "active"), ("alert_sent", "=", False)])._check_usage_alert()
