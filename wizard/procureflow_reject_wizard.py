from odoo import fields, models


class ProcureflowRejectWizard(models.TransientModel):
    _name = "procureflow.reject.wizard"
    _description = "Reject Purchase Requests"

    request_ids = fields.Many2many("procureflow.request", required=True)
    reason = fields.Text(required=True)

    def action_reject(self):
        self.request_ids._do_reject(self.reason)
        return {"type": "ir.actions.act_window_close"}
