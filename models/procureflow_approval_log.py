from odoo import fields, models


class ProcureflowApprovalLog(models.Model):
    _name = "procureflow.approval.log"
    _description = "Purchase Request Approval History"
    _order = "date desc, id desc"

    request_id = fields.Many2one("procureflow.request", required=True, ondelete="cascade", index=True)
    user_id = fields.Many2one("res.users", string="By", required=True, default=lambda self: self.env.user)
    date = fields.Datetime(required=True, default=fields.Datetime.now)
    level = fields.Selection(
        [("submit", "Submission"), ("manager", "Manager"), ("director", "Director")], required=True
    )
    decision = fields.Selection(
        [("submitted", "Submitted"), ("approved", "Approved"), ("rejected", "Rejected")], required=True
    )
    comment = fields.Text()
