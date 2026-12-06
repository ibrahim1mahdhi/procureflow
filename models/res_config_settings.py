from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    procureflow_director_threshold = fields.Monetary(
        related="company_id.procureflow_director_threshold",
        currency_field="company_currency_id",
        readonly=False,
    )
    procureflow_budget_policy = fields.Selection(related="company_id.procureflow_budget_policy", readonly=False)
    procureflow_budget_alert_threshold = fields.Float(
        related="company_id.procureflow_budget_alert_threshold", readonly=False
    )
