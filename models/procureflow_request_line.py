from odoo import api, fields, models


class ProcureflowRequestLine(models.Model):
    _name = "procureflow.request.line"
    _description = "Purchase Request Line"
    _order = "request_id, sequence, id"

    request_id = fields.Many2one("procureflow.request", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    product_id = fields.Many2one(
        "product.product", string="Product", required=True, domain=[("purchase_ok", "=", True)]
    )
    name = fields.Char(string="Description", compute="_compute_name", store=True, readonly=False, precompute=True)
    quantity = fields.Float(default=1.0, required=True, digits="Product Unit")
    uom_id = fields.Many2one(
        "uom.uom", string="Unit", compute="_compute_uom_id", store=True, readonly=False, required=True, precompute=True
    )
    estimated_unit_price = fields.Monetary(
        compute="_compute_estimated_unit_price",
        store=True,
        readonly=False,
        precompute=True,
        currency_field="currency_id",
    )
    subtotal = fields.Monetary(compute="_compute_subtotal", store=True, precompute=True, currency_field="currency_id")
    suggested_vendor_id = fields.Many2one(
        "res.partner",
        compute="_compute_suggested_vendor",
        store=True,
        readonly=False,
        help="Main vendor of the product, preselected when requesting quotations.",
    )
    currency_id = fields.Many2one(related="request_id.currency_id")
    company_id = fields.Many2one(related="request_id.company_id", store=True)

    _positive_quantity = models.Constraint("CHECK(quantity > 0)", "The quantity must be positive.")

    @api.depends("product_id")
    def _compute_name(self):
        for line in self:
            if line.product_id:
                line.name = line.product_id.display_name

    @api.depends("product_id")
    def _compute_uom_id(self):
        for line in self:
            line.uom_id = line.product_id.uom_id

    @api.depends("product_id", "quantity")
    def _compute_estimated_unit_price(self):
        for line in self:
            if not line.product_id:
                line.estimated_unit_price = 0.0
                continue
            seller = line.product_id._select_seller(quantity=line.quantity, uom_id=line.uom_id)
            line.estimated_unit_price = seller.price if seller else line.product_id.standard_price

    @api.depends("quantity", "estimated_unit_price")
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.quantity * line.estimated_unit_price

    @api.depends("product_id", "quantity")
    def _compute_suggested_vendor(self):
        for line in self:
            # Best (cheapest valid) vendor for this quantity, not just the first one listed.
            line.suggested_vendor_id = line.product_id._select_seller(
                quantity=line.quantity, uom_id=line.uom_id
            ).partner_id
