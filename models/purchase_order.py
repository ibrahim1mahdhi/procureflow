from odoo import _, fields, models
from odoo.exceptions import UserError

# Request states in which an RFQ may be turned into a purchase order.
ORDERABLE_STATES = ("approved", "sourcing", "ordered")


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    procureflow_request_id = fields.Many2one(
        "procureflow.request", string="Purchase Request", index=True, copy=False, readonly=True
    )
    procureflow_selected = fields.Boolean(string="Selected Offer", copy=False, readonly=True)

    def _confirmation_error_message(self):
        """Block confirmation of RFQs linked to a request that is not approved."""
        error = super()._confirmation_error_message()
        if error:
            return error
        request = self.procureflow_request_id
        if request and request.state not in ORDERABLE_STATES:
            return _(
                "%(order)s comes from purchase request %(request)s, which is not approved (status: %(state)s). "
                "It cannot be confirmed.",
                order=self.name,
                request=request.name,
                state=dict(request._fields["state"]._description_selection(self.env))[request.state],
            )
        return False

    def button_approve(self, force=False):
        result = super().button_approve(force=force)
        requests = self.filtered(lambda o: o.state == "purchase").procureflow_request_id
        requests.filtered(lambda r: r.state in ("approved", "sourcing")).write({"state": "ordered"})
        for request in requests:
            request.budget_id.sudo()._check_usage_alert()
        return result

    def action_procureflow_select_offer(self):
        """Confirm this offer and cancel the competing RFQs of the same request."""
        self.ensure_one()
        request = self.procureflow_request_id
        if not request:
            raise UserError(_("This order is not linked to a purchase request."))
        if self.state not in ("draft", "sent"):
            raise UserError(_("Only RFQs can be selected."))
        competitors = request.purchase_order_ids.filtered(
            lambda o: o != self and o.state in ("draft", "sent", "to approve")
        )
        self.procureflow_selected = True
        self.button_confirm()
        competitors.button_cancel()
        request.message_post(
            body=_(
                "Offer %(order)s from %(vendor)s selected (%(amount)s). %(count)s competing RFQ(s) cancelled.",
                order=self.name,
                vendor=self.partner_id.display_name,
                amount=self.currency_id.format(self.amount_total),
                count=len(competitors),
            )
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "procureflow.request",
            "res_id": request.id,
            "view_mode": "form",
            "target": "current",
        }
