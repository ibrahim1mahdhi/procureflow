from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import ProcureflowCase


@tagged("post_install", "-at_install", "procureflow")
class TestBudget(ProcureflowCase):
    def test_draft_and_pending_requests_do_not_consume(self):
        request = self._create_request([(self.mouse, 10)])  # 200
        self.assertEqual(self.budget.consumed_amount, 0.0)
        request.with_user(self.requester).action_submit()
        self.budget.invalidate_recordset()
        self.assertEqual(self.budget.consumed_amount, 0.0, "Pending approval does not commit budget")

    def test_approved_request_consumes_budget(self):
        self._approve_fully(self._create_request([(self.mouse, 10)]))  # 200
        self.budget.invalidate_recordset()
        self.assertEqual(self.budget.consumed_amount, 200.0)
        self.assertEqual(self.budget.remaining_amount, 9800.0)
        self.assertAlmostEqual(self.budget.usage_percent, 2.0)

    def test_budget_status_on_request(self):
        ok = self._create_request([(self.mouse, 10)])
        self.assertEqual(ok.budget_status, "ok")
        near = self._create_request([(self.laptop, 9, 950.0)])  # 8550 -> 85.5 %
        self.assertEqual(near.budget_status, "warning")
        over = self._create_request([(self.laptop, 11, 1000.0)])  # 11000 > 10000
        self.assertEqual(over.budget_status, "exceeded")

    def test_no_budget(self):
        dept = self.env["hr.department"].create({"name": "Unbudgeted"})
        request = self._create_request([(self.mouse, 1)], department_id=dept.id)
        self.assertEqual(request.budget_status, "none")
        request.with_user(self.requester).action_submit()  # allowed

    def test_overrun_blocked_by_policy(self):
        self.company.procureflow_budget_policy = "block"
        request = self._create_request([(self.laptop, 11, 1000.0)])
        with self.assertRaises(UserError):
            request.with_user(self.requester).action_submit()
        self.assertEqual(request.state, "draft")

    def test_overrun_needs_justification_then_director(self):
        request = self._create_request([(self.mouse, 600, 20.0)])  # 12000 > budget
        with self.assertRaises(UserError):
            request.with_user(self.requester).action_submit()

        request.with_user(self.requester).exception_reason = "Office move: unavoidable"
        request.with_user(self.requester).action_submit()
        self.assertTrue(request.is_exceptional)
        self.assertEqual(request.approval_level, "director", "Budget exceptions always need a director")
        request.with_user(self.manager).action_approve()
        self.assertEqual(request.state, "director_approval")
        request.with_user(self.director).action_approve()
        self.assertEqual(request.state, "approved")

    def test_small_exceptional_request_still_needs_director(self):
        self._approve_fully(self._create_request([(self.laptop, 10, 990.0)]))  # 9900 committed
        request = self._create_request([(self.mouse, 10, 20.0)])  # 200 -> over by 100
        self.assertEqual(request.budget_status, "exceeded")
        request.with_user(self.requester).exception_reason = "Broken mice"
        request.with_user(self.requester).action_submit()
        self.assertEqual(request.approval_level, "director")

    def test_alert_activity_when_threshold_reached(self):
        self.budget.department_id.manager_id.user_id = self.manager
        self._approve_fully(self._create_request([(self.laptop, 9, 950.0)]))  # 85.5 %
        self.assertTrue(self.budget.alert_sent)
        alert_type = self.env.ref("procureflow.mail_activity_budget_alert")
        self.assertTrue(self.budget.activity_ids.filtered(lambda a: a.activity_type_id == alert_type))

    def test_overlapping_active_budgets_forbidden(self):
        with self.assertRaises(ValidationError):
            self.env["procureflow.budget"].create(
                {
                    "name": "Duplicate",
                    "department_id": self.department.id,
                    "date_from": self.budget.date_from,
                    "date_to": self.budget.date_to,
                    "amount": 1000.0,
                    "state": "active",
                }
            )

    def test_cron_runs(self):
        self.env["procureflow.budget"]._cron_check_budget_alerts()
