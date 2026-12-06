from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    procureflow_director_threshold = fields.Monetary(
        string="Director Approval Threshold",
        currency_field="currency_id",
        default=5000.0,
        help="Purchase requests with an estimated total at or above this amount also need a director approval.",
    )
    procureflow_budget_policy = fields.Selection(
        [
            ("block", "Block the request"),
            ("exception", "Allow with exceptional director approval"),
        ],
        string="Budget Overrun Policy",
        default="exception",
        required=True,
    )
    procureflow_budget_alert_threshold = fields.Float(
        string="Budget Alert Threshold (%)",
        default=80.0,
        help="Department managers are notified when a budget usage reaches this percentage.",
    )
