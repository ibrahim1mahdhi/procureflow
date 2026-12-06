from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from .common import ProcureflowCase


@tagged("post_install", "-at_install", "procureflow")
class TestPurchaseIntegration(ProcureflowCase):
    def _source(self, request, vendors):
        wizard = (
            self.env["procureflow.rfq.wizard"]
            .with_user(self.buyer)
            .create({"request_id": request.id, "vendor_ids": [Command.set(vendors.ids)]})
        )
        wizard.action_create_rfqs()
        return request.purchase_order_ids

    def test_rfq_per_vendor_with_vendor_prices(self):
        request = self._approve_fully(self._create_request([(self.laptop, 2)]))
        orders = self._source(request, self.vendor_a | self.vendor_b)
        self.assertEqual(len(orders), 2)
        self.assertEqual(request.state, "sourcing")
        self.assertEqual(request.rfq_count, 2)
        prices = {o.partner_id: o.order_line.price_unit for o in orders}
        self.assertEqual(prices[self.vendor_a], 950.0)
        self.assertEqual(prices[self.vendor_b], 900.0)

    def test_wizard_preselects_suggested_vendors(self):
        request = self._approve_fully(self._create_request([(self.laptop, 1)]))
        wizard = self.env["procureflow.rfq.wizard"].with_user(self.buyer).create({"request_id": request.id})
        self.assertEqual(wizard.vendor_ids, self.vendor_b, "Cheapest seller of the product")

    def test_cannot_source_unapproved_request(self):
        request = self._create_request([(self.laptop, 1)])
        with self.assertRaises(UserError):
            request.action_open_rfq_wizard()

    def test_select_offer_confirms_and_cancels_competitors(self):
        request = self._approve_fully(self._create_request([(self.laptop, 2)]))
        orders = self._source(request, self.vendor_a | self.vendor_b)
        best = orders.filtered(lambda o: o.partner_id == self.vendor_b)
        best.with_user(self.buyer).action_procureflow_select_offer()

        self.assertEqual(best.state, "purchase")
        self.assertTrue(best.procureflow_selected)
        self.assertEqual((orders - best).state, "cancel")
        self.assertEqual(request.state, "ordered")
        self.assertEqual(request.po_count, 1)
        self.assertEqual(request.committed_amount, 1800.0, "Budget now uses the confirmed order amount")

    def test_cannot_confirm_rfq_of_unapproved_request(self):
        request = self._approve_fully(self._create_request([(self.laptop, 1)]))
        orders = self._source(request, self.vendor_a)
        # Request cancelled after sourcing (e.g. need disappeared), then reset to draft
        request.action_cancel()
        self.assertEqual(orders.state, "cancel")
        request.action_reset_draft()

        rfq = self.env["purchase.order"].create(
            {
                "partner_id": self.vendor_a.id,
                "procureflow_request_id": request.id,
                "order_line": [Command.create({"product_id": self.laptop.id, "product_qty": 1, "price_unit": 950})],
            }
        )
        with self.assertRaises(UserError):
            rfq.button_confirm()

    def test_partial_then_full_receipt(self):
        request = self._approve_fully(self._create_request([(self.laptop, 4)]))
        orders = self._source(request, self.vendor_a)
        orders.with_user(self.buyer).action_procureflow_select_offer()
        picking = orders.picking_ids
        self.assertEqual(request.receipt_status, "pending")

        # Receive 1 of 4 → backorder
        picking.move_ids.quantity = 1
        Form.from_action(self.env, picking.button_validate()).save().process()
        self.assertEqual(request.receipt_status, "partial")
        self.assertEqual(request.state, "ordered")

        # Receive the rest
        backorder = orders.picking_ids - picking
        backorder.move_ids.quantity = 3
        backorder.button_validate()
        self.assertEqual(request.receipt_status, "full")
        self.assertEqual(request.state, "received")

    def test_cancel_ordered_request_is_forbidden(self):
        request = self._approve_fully(self._create_request([(self.laptop, 1)]))
        orders = self._source(request, self.vendor_a)
        orders.action_procureflow_select_offer()
        with self.assertRaises(UserError):
            request.action_cancel()

    def test_dashboard_savings_and_top_vendors(self):
        request = self._approve_fully(self._create_request([(self.laptop, 2)]))
        orders = self._source(request, self.vendor_a | self.vendor_b)
        orders.filtered(lambda o: o.partner_id == self.vendor_b).action_procureflow_select_offer()  # 1800 vs 1900
        data = (
            self.env["procureflow.request"]
            .with_user(self.director)
            .get_dashboard_data(period="month", department_id=self.department.id)
        )
        self.assertEqual(data["kpis"]["savings"], 100.0)
        self.assertEqual(data["top_vendors"][0], {"name": "Vendor B", "amount": 1800.0})
