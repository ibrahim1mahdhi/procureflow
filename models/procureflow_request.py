from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

APPROVAL_STATES = ("manager_approval", "director_approval")
LOCKED_STATES = ("sourcing", "ordered", "received")


class ProcureflowRequest(models.Model):
    _name = "procureflow.request"
    _description = "Purchase Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "priority desc, date_request desc, id desc"
    _rec_names_search = ["name", "title"]

    # ── Identification ──
    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default="New", index=True)
    title = fields.Char(string="Subject", required=True, tracking=True)
    priority = fields.Selection([("0", "Normal"), ("1", "Urgent")], default="0", tracking=True)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("manager_approval", "Manager Approval"),
            ("director_approval", "Director Approval"),
            ("approved", "Approved"),
            ("sourcing", "Sourcing"),
            ("ordered", "Ordered"),
            ("received", "Received"),
            ("rejected", "Rejected"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
        copy=False,
        index=True,
        group_expand=True,
    )

    # ── Who / when ──
    requester_id = fields.Many2one(
        "res.users", string="Requester", required=True, default=lambda self: self.env.user, tracking=True
    )
    employee_id = fields.Many2one("hr.employee", compute="_compute_employee_id", store=True, precompute=True)
    department_id = fields.Many2one(
        "hr.department",
        compute="_compute_department_id",
        store=True,
        readonly=False,
        required=True,
        precompute=True,
        tracking=True,
    )
    manager_user_id = fields.Many2one(
        "res.users", string="Department Manager", compute="_compute_manager_user_id", store=True
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_request = fields.Date(string="Request Date", required=True, default=fields.Date.context_today, tracking=True)
    date_required = fields.Date(string="Needed By", tracking=True)
    approved_date = fields.Datetime(readonly=True, copy=False)
    justification = fields.Text()

    # ── Content ──
    line_ids = fields.One2many("procureflow.request.line", "request_id", string="Lines", copy=True)
    amount_total = fields.Monetary(string="Estimated Total", compute="_compute_amount_total", store=True, tracking=True)

    # ── Approval ──
    approval_level = fields.Selection(
        [("manager", "Department Manager"), ("director", "Director")],
        compute="_compute_approval_level",
        store=True,
    )
    is_exceptional = fields.Boolean(string="Exceptional Approval", readonly=True, copy=False, tracking=True)
    exception_reason = fields.Text(string="Budget Exception Reason", copy=False)
    approval_log_ids = fields.One2many("procureflow.approval.log", "request_id", string="Approval History")
    can_approve = fields.Boolean(compute="_compute_can_approve")
    rejection_reason = fields.Text(readonly=True, copy=False)

    # ── Budget ──
    budget_id = fields.Many2one("procureflow.budget", compute="_compute_budget_info")
    budget_remaining = fields.Monetary(compute="_compute_budget_info", string="Budget Remaining")
    budget_status = fields.Selection(
        [("none", "No Budget"), ("ok", "Within Budget"), ("warning", "Near Limit"), ("exceeded", "Over Budget")],
        compute="_compute_budget_info",
    )
    budget_amount = fields.Monetary(compute="_compute_budget_info", string="Budget Amount")
    budget_committed_others = fields.Monetary(
        compute="_compute_budget_info", help="Budget already committed by the other requests of the department."
    )
    kanban_color = fields.Integer(compute="_compute_budget_info", help="Kanban highlight from the budget status.")
    is_late = fields.Boolean(compute="_compute_is_late", search="_search_is_late")

    # ── Purchasing ──
    purchase_order_ids = fields.One2many("purchase.order", "procureflow_request_id", string="RFQs / Orders")
    rfq_count = fields.Integer(compute="_compute_order_counts")
    po_count = fields.Integer(compute="_compute_order_counts")
    committed_amount = fields.Monetary(
        compute="_compute_committed_amount",
        help="Confirmed purchase order amounts when they exist, otherwise the estimated total.",
    )
    receipt_status = fields.Selection(
        [("pending", "Not Received"), ("partial", "Partially Received"), ("full", "Fully Received")],
        compute="_compute_receipt_status",
        store=True,
    )

    # ───────────────────────── Computes ─────────────────────────

    @api.depends("requester_id")
    def _compute_employee_id(self):
        for request in self:
            request.employee_id = self.env["hr.employee"].search(
                [("user_id", "=", request.requester_id.id), ("company_id", "in", [request.company_id.id, False])],
                limit=1,
            )

    @api.depends("employee_id")
    def _compute_department_id(self):
        for request in self:
            if request.employee_id.department_id:
                request.department_id = request.employee_id.department_id

    @api.depends("department_id.manager_id.user_id")
    def _compute_manager_user_id(self):
        for request in self:
            request.manager_user_id = request.department_id.manager_id.user_id

    @api.depends("line_ids.subtotal")
    def _compute_amount_total(self):
        for request in self:
            request.amount_total = sum(request.line_ids.mapped("subtotal"))

    @api.depends("amount_total", "is_exceptional", "manager_user_id", "company_id.procureflow_director_threshold")
    def _compute_approval_level(self):
        for request in self:
            threshold = request.company_id.procureflow_director_threshold
            needs_director = request.is_exceptional or request.amount_total >= threshold or not request.manager_user_id
            request.approval_level = "director" if needs_director else "manager"

    @api.depends_context("uid")
    @api.depends("state", "manager_user_id", "requester_id")
    def _compute_can_approve(self):
        for request in self:
            request.can_approve = request._user_can_approve(self.env.user)

    @api.depends("department_id", "date_request", "amount_total", "state")
    def _compute_budget_info(self):
        Budget = self.env["procureflow.budget"].sudo()
        for request in self:
            budget = Budget._get_active_budget(request.department_id, request.date_request, request.company_id)
            request.budget_id = budget.sudo(False)
            if not budget:
                request.budget_remaining = request.budget_amount = request.budget_committed_others = 0.0
                request.budget_status = "none"
                request.kanban_color = 0
                continue
            projected = request._projected_budget_consumption(budget)
            request.budget_amount = budget.amount
            request.budget_committed_others = projected - request.committed_amount
            request.budget_remaining = budget.amount - projected
            alert = request.company_id.procureflow_budget_alert_threshold / 100.0
            if projected > budget.amount:
                request.budget_status = "exceeded"
            elif budget.amount and projected >= budget.amount * alert:
                request.budget_status = "warning"
            else:
                request.budget_status = "ok"
            # Odoo color indexes: 1 = red, 2 = orange. Only open requests are highlighted.
            open_request = request.state not in ("received", "rejected", "cancelled")
            request.kanban_color = {"exceeded": 1, "warning": 2}.get(request.budget_status, 0) if open_request else 0

    @api.depends("date_required", "state")
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for request in self:
            request.is_late = bool(
                request.date_required
                and request.date_required < today
                and request.state not in ("received", "rejected", "cancelled")
            )

    def _search_is_late(self, operator, value):
        if operator not in ("=", "!=") or not isinstance(value, bool):
            return NotImplemented
        domain = [
            ("date_required", "<", fields.Date.context_today(self)),
            ("state", "not in", ("received", "rejected", "cancelled")),
        ]
        return domain if (operator == "=") == value else ["!", "&", *domain]

    # Purchase orders are read with sudo(): requesters and approvers usually have no purchase rights,
    # but the counts, committed amount and receipt status must still be correct for them.

    @api.depends("purchase_order_ids.state")
    def _compute_order_counts(self):
        for request in self:
            orders = request.sudo().purchase_order_ids
            request.po_count = len(orders.filtered(lambda o: o.state == "purchase"))
            request.rfq_count = len(orders.filtered(lambda o: o.state in ("draft", "sent", "to approve")))

    @api.depends("amount_total", "purchase_order_ids.state", "purchase_order_ids.amount_untaxed")
    def _compute_committed_amount(self):
        for request in self:
            confirmed = request.sudo().purchase_order_ids.filtered(lambda o: o.state == "purchase")
            if not confirmed:
                request.committed_amount = request.amount_total
                continue
            request.committed_amount = sum(
                order.currency_id._convert(
                    order.amount_untaxed,
                    request.currency_id,
                    request.company_id,
                    order.date_approve or fields.Date.context_today(request),
                )
                for order in confirmed
            )

    @api.depends("purchase_order_ids.state", "purchase_order_ids.receipt_status")
    def _compute_receipt_status(self):
        for request in self:
            statuses = set(
                request.sudo().purchase_order_ids.filtered(lambda o: o.state == "purchase").mapped("receipt_status")
            )
            if not statuses or statuses <= {False, "pending"}:
                request.receipt_status = "pending" if statuses else False
            elif statuses == {"full"}:
                request.receipt_status = "full"
            else:
                request.receipt_status = "partial"

    # ───────────────────────── Helpers ─────────────────────────

    def _projected_budget_consumption(self, budget):
        """Budget consumption including this request, even if it does not commit budget yet."""
        self.ensure_one()
        others = budget._committed_requests() - self
        return sum(others.mapped("committed_amount")) + self.committed_amount

    def _user_is_director(self, user):
        return user.has_group("procureflow.group_procureflow_director")

    def _user_can_approve(self, user):
        self.ensure_one()
        if user == self.requester_id and not user.has_group("procureflow.group_procureflow_admin"):
            return False  # nobody approves their own request (administrators excepted, for support)
        if self.state == "manager_approval":
            return user == self.manager_user_id or self._user_is_director(user)
        if self.state == "director_approval":
            return self._user_is_director(user)
        return False

    def _director_users(self):
        group = self.env.ref("procureflow.group_procureflow_director")
        return group.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)

    def _log(self, level, decision, comment=False):
        self.env["procureflow.approval.log"].create(
            [{"request_id": r.id, "level": level, "decision": decision, "comment": comment} for r in self]
        )

    def _schedule_approval_activity(self):
        for request in self:
            if request.state == "manager_approval":
                users = request.manager_user_id
            else:
                users = request._director_users()
            for user in users:
                request.activity_schedule(
                    "procureflow.mail_activity_request_approval",
                    user_id=user.id,
                    summary=_(
                        "Approve %(ref)s (%(amount)s)",
                        ref=request.name,
                        amount=request.currency_id.format(request.amount_total),
                    ),
                )

    def _close_approval_activities(self, feedback=False):
        activity_type = self.env.ref("procureflow.mail_activity_request_approval")
        activities = self.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
        if feedback:
            activities.action_feedback(feedback=feedback)
        else:
            activities.unlink()

    def _notify_requester(self, body):
        for request in self:
            request.message_post(
                body=body,
                partner_ids=request.requester_id.partner_id.ids,
                subtype_xmlid="mail.mt_comment",
            )

    # ───────────────────────── ORM ─────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("procureflow.request") or "New"
        requests = super().create(vals_list)
        requests.message_subscribe(partner_ids=requests.requester_id.partner_id.ids)
        return requests

    def write(self, vals):
        if "line_ids" in vals and any(r.state != "draft" for r in self):
            raise UserError(_("Lines can only be changed while the request is a draft."))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(r.state not in ("draft", "cancelled") for r in self):
            raise UserError(_("Only draft or cancelled requests can be deleted."))

    # ───────────────────────── Workflow ─────────────────────────

    def action_submit(self):
        for request in self:
            if request.state != "draft":
                raise UserError(_("Only draft requests can be submitted."))
            if not request.line_ids:
                raise UserError(_("Add at least one line before submitting %s.", request.name))
            if request.amount_total <= 0:
                raise UserError(_("The estimated total of %s must be positive.", request.name))

            if request.budget_status == "exceeded":
                policy = request.company_id.procureflow_budget_policy
                if policy == "block":
                    raise UserError(
                        _(
                            "%(ref)s exceeds the %(dept)s budget (remaining after this request: %(remaining)s). "
                            "Reduce the request or ask for a budget increase.",
                            ref=request.name,
                            dept=request.department_id.name,
                            remaining=request.currency_id.format(request.budget_remaining),
                        )
                    )
                if not (request.exception_reason or "").strip():
                    raise UserError(
                        _(
                            "%s exceeds the department budget. Explain why in “Budget Exception Reason” "
                            "to submit it for an exceptional director approval.",
                            request.name,
                        )
                    )
                request.is_exceptional = True

            request._log("submit", "submitted", request.exception_reason if request.is_exceptional else False)
            # No department manager: the request goes straight to the directors.
            request.state = "manager_approval" if request.manager_user_id else "director_approval"
            request._schedule_approval_activity()
        return True

    def action_approve(self):
        for request in self:
            if not request._user_can_approve(self.env.user):
                raise AccessError(_("You are not allowed to approve %s at this stage.", request.name))
            level = "manager" if request.state == "manager_approval" else "director"
            request._log(level, "approved")
            request._close_approval_activities(feedback=_("Approved"))
            if request.state == "manager_approval" and request.approval_level == "director":
                request.state = "director_approval"
                request._schedule_approval_activity()
                continue
            request.write({"state": "approved", "approved_date": fields.Datetime.now()})
            request._notify_requester(_("Your purchase request %s has been approved.", request.name))
            request.budget_id.sudo()._check_usage_alert()
        return True

    def _do_reject(self, reason):
        for request in self:
            if not request._user_can_approve(self.env.user):
                raise AccessError(_("You are not allowed to reject %s at this stage.", request.name))
            level = "manager" if request.state == "manager_approval" else "director"
            request._log(level, "rejected", reason)
            request._close_approval_activities(feedback=_("Rejected: %s", reason))
            request.write({"state": "rejected", "rejection_reason": reason})
            request._notify_requester(
                _("Your purchase request %(ref)s was rejected: %(reason)s", ref=request.name, reason=reason)
            )

    def action_reject(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Reject Request"),
            "res_model": "procureflow.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_ids": self.ids},
        }

    def action_cancel(self):
        for request in self:
            if request.state in ("ordered", "received"):
                raise UserError(_("%s already has a confirmed purchase order; cancel the order first.", request.name))
            # sudo: a requester may cancel their own request, which withdraws the open RFQs.
            request.sudo().purchase_order_ids.filtered(
                lambda o: o.state in ("draft", "sent", "to approve")
            ).button_cancel()
            request._close_approval_activities()
        self.write({"state": "cancelled"})
        return True

    def action_reset_draft(self):
        if any(r.state not in ("rejected", "cancelled") for r in self):
            raise UserError(_("Only rejected or cancelled requests can be reset to draft."))
        self.write({"state": "draft", "is_exceptional": False, "rejection_reason": False, "approved_date": False})
        return True

    def _update_receipt_state(self):
        """Called after receptions: move fully received requests to 'received'."""
        for request in self.filtered(lambda r: r.state == "ordered"):
            if request.receipt_status == "full":
                request.state = "received"
                request._notify_requester(_("All items of %s have been received.", request.name))

    # ───────────────────────── Purchasing ─────────────────────────

    def action_open_rfq_wizard(self):
        self.ensure_one()
        if self.state not in ("approved", "sourcing"):
            raise UserError(_("Quotations can only be requested for approved requests."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Request Quotations"),
            "res_model": "procureflow.rfq.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    def action_view_orders(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("purchase.purchase_rfq")
        action.update(
            {
                "domain": [("procureflow_request_id", "=", self.id)],
                "context": {"default_procureflow_request_id": self.id, "create": False},
            }
        )
        return action

    def action_view_comparison(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Offer Comparison — %s", self.name),
            "res_model": "purchase.order.line",
            "view_mode": "list",
            "views": [(self.env.ref("procureflow.purchase_order_line_comparison_list").id, "list")],
            "domain": [("order_id.procureflow_request_id", "=", self.id), ("order_id.state", "!=", "cancel")],
            # One group per vendor: the group total is the offer total, lines give the price per product.
            "context": {"group_by": ["partner_id"], "create": False, "edit": False},
        }

    # ───────────────────────── List / kanban banner ─────────────────────────

    @api.model
    def retrieve_dashboard(self):
        """Counters for the banner above the request list and kanban (one click = one search filter)."""
        user = self.env.user
        mine = [("requester_id", "=", user.id)]
        count = self.search_count
        to_approve_manager = [
            ("state", "=", "manager_approval"),
            ("manager_user_id", "=", user.id),
            ("requester_id", "!=", user.id),
        ]
        is_director = self._user_is_director(user)
        return {
            "is_approver": user.has_group("procureflow.group_procureflow_manager"),
            "my": {
                "draft": count(mine + [("state", "=", "draft")]),
                "in_approval": count(mine + [("state", "in", APPROVAL_STATES)]),
                "approved": count(mine + [("state", "in", ("approved", "sourcing"))]),
                "ordered": count(mine + [("state", "=", "ordered")]),
                "late": count(mine + [("is_late", "=", True)]),
            },
            "approve": {
                "manager": count(to_approve_manager),
                "director": count([("state", "=", "director_approval")]) if is_director else 0,
                "exceptional": count([("state", "in", APPROVAL_STATES), ("is_exceptional", "=", True)]),
                "urgent": count([("state", "in", APPROVAL_STATES), ("priority", "=", "1")]),
            },
        }

    # ───────────────────────── Approval stepper (form widget) ─────────────────────────

    def get_approval_steps(self):
        """Steps shown by the approval stepper of the form: submitted → manager → director → approved."""
        self.ensure_one()
        logs = self.approval_log_ids.sorted("date")

        def last(level):
            return logs.filtered(lambda log: log.level == level)[-1:]

        def avatar(user):
            return f"/web/image/res.users/{user.id}/avatar_128" if user else False

        rejected = self.state == "rejected"
        steps = []

        submit = last("submit")
        steps.append(
            {
                "key": "submit",
                "label": _("Submitted"),
                "status": "done" if submit else ("current" if self.state == "draft" else "todo"),
                "user": (submit.user_id or self.requester_id).name,
                "avatar": avatar(submit.user_id or self.requester_id),
                "date": fields.Datetime.to_string(submit.date) if submit else False,
            }
        )

        if self.manager_user_id:
            log = last("manager")
            status = "todo"
            if log:
                status = "rejected" if log.decision == "rejected" else "done"
            elif self.state == "manager_approval":
                status = "current"
            steps.append(
                {
                    "key": "manager",
                    "label": _("Manager"),
                    "status": status,
                    "user": (log.user_id or self.manager_user_id).name,
                    "avatar": avatar(log.user_id or self.manager_user_id),
                    "date": fields.Datetime.to_string(log.date) if log else False,
                }
            )

        if self.approval_level == "director":
            log = last("director")
            status = "todo"
            if log:
                status = "rejected" if log.decision == "rejected" else "done"
            elif self.state == "director_approval":
                status = "current"
            steps.append(
                {
                    "key": "director",
                    "label": _("Director"),
                    "status": status,
                    "user": log.user_id.name if log else _("Any director"),
                    "avatar": avatar(log.user_id) if log else False,
                    "date": fields.Datetime.to_string(log.date) if log else False,
                }
            )

        approved = self.state in ("approved", "sourcing", "ordered", "received")
        steps.append(
            {
                "key": "result",
                "label": _("Rejected") if rejected else _("Approved"),
                "status": "rejected" if rejected else ("done" if approved else "todo"),
                "user": False,
                "avatar": False,
                "date": fields.Datetime.to_string(self.approved_date) if self.approved_date else False,
            }
        )
        return steps

    # ───────────────────────── Dashboard ─────────────────────────

    def _period_start(self, period, today):
        if period == "year":
            return today.replace(month=1, day=1)
        if period == "quarter":
            return today.replace(month=3 * ((today.month - 1) // 3) + 1, day=1)
        return today.replace(day=1)

    @api.model
    def get_dashboard_data(self, period="year", department_id=False):
        """Aggregated figures for the OWL dashboard (respects access rights and record rules).

        :param period: "month" | "quarter" | "year" — window for the amounts, lead time and savings
        :param department_id: optional department filter
        """
        company = self.env.company
        today = fields.Date.context_today(self)
        start = self._period_start(period, today)

        domain = [("company_id", "=", company.id)]
        if department_id:
            domain.append(("department_id", "=", department_id))
        requests = self.search(domain)
        in_period = requests.filtered(lambda r: r.date_request >= start)

        to_approve = requests.filtered(lambda r: r.state in APPROVAL_STATES and r._user_can_approve(self.env.user))
        in_approval = requests.filtered(lambda r: r.state in APPROVAL_STATES)
        committed = in_period.filtered(lambda r: r.state in ("approved", "sourcing", "ordered", "received"))
        awaiting_receipt = requests.filtered(lambda r: r.state == "ordered")

        # Average approval lead time (first submission → final approval), in hours
        lead_times = []
        for request in committed.filtered("approved_date"):
            submit = request.approval_log_ids.filtered(lambda log: log.decision == "submitted").sorted("date")[:1]
            if submit and request.approved_date >= submit.date:
                lead_times.append((request.approved_date - submit.date).total_seconds() / 3600)
        lead_time = sum(lead_times) / len(lead_times) if lead_times else 0.0

        # Savings from competition: most expensive competing offer − selected offer (same request)
        savings = 0.0
        vendor_spend = {}
        for request in committed:
            orders = request.sudo().purchase_order_ids
            selected = orders.filtered(lambda o: o.state == "purchase")
            for order in selected:
                vendor = order.partner_id.commercial_partner_id.display_name
                amount = order.currency_id._convert(order.amount_untaxed, company.currency_id, company, today)
                vendor_spend[vendor] = vendor_spend.get(vendor, 0.0) + amount
            competitors = orders.filtered(lambda o: o.state == "cancel")
            if selected and competitors:
                savings += max(competitors.mapped("amount_untaxed")) - sum(selected.mapped("amount_untaxed"))
        top_vendors = sorted(vendor_spend.items(), key=lambda item: item[1], reverse=True)[:6]

        state_labels = dict(self._fields["state"]._description_selection(self.env))
        by_state = [
            {
                "state": state,
                "label": state_labels[state],
                "count": len(in_period.filtered(lambda r, s=state: r.state == s)),
            }
            for state, _label in self._fields["state"].selection
        ]

        # Monthly committed spend over the last 6 months, per department (independent from the period filter)
        month_start = today.replace(day=1)
        months = [(month_start - relativedelta(months=i)) for i in range(5, -1, -1)]
        six_months = requests.filtered(
            lambda r: r.state in ("approved", "sourcing", "ordered", "received") and r.date_request >= months[0]
        )
        spend = {
            "months": [m.isoformat() for m in months],  # formatted client-side in the user's language
            "datasets": [
                {
                    "label": dept.name,
                    "data": [
                        sum(
                            six_months.filtered(
                                lambda r, d=dept, m=m: (
                                    r.department_id == d
                                    and r.date_request.year == m.year
                                    and r.date_request.month == m.month
                                )
                            ).mapped("committed_amount")
                        )
                        for m in months
                    ],
                }
                for dept in six_months.department_id
            ],
        }

        budgets = []
        if self.env["procureflow.budget"].has_access("read"):
            budget_domain = [("company_id", "=", company.id), ("state", "=", "active")]
            if department_id:
                budget_domain.append(("department_id", "=", department_id))
            for budget in self.env["procureflow.budget"].search(budget_domain, order="department_id"):
                budgets.append(
                    {
                        "id": budget.id,
                        "name": budget.name,
                        "department": budget.department_id.name,
                        "amount": budget.amount,
                        "consumed": budget.consumed_amount,
                        "remaining": budget.remaining_amount,
                        "usage": round(budget.usage_percent, 1),
                    }
                )

        recent = [
            {
                "id": r.id,
                "name": r.name,
                "title": r.title,
                "department": r.department_id.name,
                "requester": r.requester_id.name,
                "requester_id": r.requester_id.id,
                "amount": r.amount_total,
                "state": r.state,
                "state_label": state_labels[r.state],
                "priority": r.priority,
                "is_late": r.is_late,
            }
            for r in requests.sorted(lambda r: (r.create_date, r.id), reverse=True)[:7]
        ]

        departments = (
            self.env["hr.department"].search_read([("company_id", "in", [company.id, False])], ["name"], order="name")
            if self.env["hr.department"].has_access("read")
            else []
        )

        alert = company.procureflow_budget_alert_threshold
        return {
            "currency_id": company.currency_id.id,
            "period": period,
            "period_start": start.isoformat(),
            "departments": departments,
            "kpis": {
                "to_approve": len(to_approve),
                "in_approval_amount": sum(in_approval.mapped("amount_total")),
                "in_approval_count": len(in_approval),
                "committed_amount": sum(committed.mapped("committed_amount")),
                "committed_count": len(committed),
                "awaiting_receipt": len(awaiting_receipt),
                "lead_time_hours": round(lead_time, 1),
                "savings": savings,
                "budgets_over_alert": len([b for b in budgets if b["usage"] >= alert]),
            },
            "by_state": by_state,
            "spend": spend,
            "top_vendors": [{"name": name, "amount": amount} for name, amount in top_vendors],
            "budgets": budgets,
            "alert_threshold": alert,
            "recent": recent,
        }

    @api.constrains("date_required", "date_request")
    def _check_dates(self):
        for request in self:
            if request.date_required and request.date_required < request.date_request:
                raise ValidationError(_("The “Needed By” date cannot be before the request date."))
