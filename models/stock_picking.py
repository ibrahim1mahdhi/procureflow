from odoo import models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _action_done(self):
        result = super()._action_done()
        requests = self.purchase_id.procureflow_request_id
        if requests:
            # receipt_status is stored and depends on the orders: make sure it is up to date first.
            requests.invalidate_recordset(["receipt_status"])
            requests._update_receipt_state()
        return result
