from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class ProcureflowRfqWizard(models.TransientModel):
    _name = "procureflow.rfq.wizard"
    _description = "Request Quotations from Vendors"

    request_id = fields.Many2one("procureflow.request", required=True, readonly=True)
    vendor_ids = fields.Many2many(
        "res.partner",
        string="Vendors",
        required=True,
        compute="_compute_vendor_ids",
        store=True,
        readonly=False,
        help="One request for quotation is created per vendor, with all the request lines.",
    )
    send_by_email = fields.Boolean(
        help="Mark the RFQs as sent. Use the Send by Email button on each RFQ to actually email the vendors."
    )

    @api.depends("request_id")
    def _compute_vendor_ids(self):
        for wizard in self:
            wizard.vendor_ids = wizard.request_id.line_ids.suggested_vendor_id

    def _prepare_order_line(self, line, vendor):
        seller = line.product_id._select_seller(partner_id=vendor, quantity=line.quantity, uom_id=line.uom_id)
        price = seller.price if seller else line.estimated_unit_price
        return {
            "product_id": line.product_id.id,
            "name": line.name,
            "product_qty": line.quantity,
            "product_uom_id": line.uom_id.id,
            "price_unit": price,
            "date_planned": fields.Datetime.to_datetime(line.request_id.date_required) or fields.Datetime.now(),
        }

    def action_create_rfqs(self):
        self.ensure_one()
        request = self.request_id
        if request.state not in ("approved", "sourcing"):
            raise UserError(_("Quotations can only be requested for approved requests."))
        if not self.vendor_ids:
            raise UserError(_("Select at least one vendor."))

        orders = self.env["purchase.order"].create(
            [
                {
                    "partner_id": vendor.id,
                    "procureflow_request_id": request.id,
                    "origin": request.name,
                    "company_id": request.company_id.id,
                    "order_line": [Command.create(self._prepare_order_line(line, vendor)) for line in request.line_ids],
                }
                for vendor in self.vendor_ids
            ]
        )
        if self.send_by_email:
            orders.write({"state": "sent"})
        request.state = "sourcing"
        request.message_post(
            body=_(
                "%(count)s request(s) for quotation created: %(orders)s",
                count=len(orders),
                orders=", ".join(orders.mapped("name")),
            )
        )
        return request.action_view_comparison() if len(orders) > 1 else request.action_view_orders()
