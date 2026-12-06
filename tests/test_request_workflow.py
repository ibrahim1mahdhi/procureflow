from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged

from .common import ProcureflowCase


@tagged("post_install", "-at_install", "procureflow")
class TestRequestWorkflow(ProcureflowCase):
    def test_sequence_department_and_manager(self):
        request = self._create_request([(self.mouse, 2)])
        self.assertTrue(request.name.startswith("PR/"))
        self.assertEqual(request.department_id, self.department, "Department comes from the requester's employee")
        self.assertEqual(request.manager_user_id, self.manager)
        self.assertEqual(request.amount_total, 40.0)

    def test_estimated_price_uses_best_vendor_price(self):
        request = self._create_request([(self.laptop, 1)])
        self.assertEqual(request.line_ids.estimated_unit_price, 900.0)

    def test_below_threshold_needs_manager_only(self):
        request = self._create_request([(self.mouse, 10)])  # 200
        self.assertEqual(request.approval_level, "manager")
        request.with_user(self.requester).action_submit()
        self.assertEqual(request.state, "manager_approval")
        self.assertTrue(request.activity_ids.filtered(lambda a: a.user_id == self.manager))

        request.with_user(self.manager).action_approve()
        self.assertEqual(request.state, "approved")
        self.assertTrue(request.approved_date)
        self.assertFalse(request.activity_ids, "Approval activity is closed")
        self.assertEqual(request.approval_log_ids.sorted("id").mapped("decision"), ["submitted", "approved"])

    def test_above_threshold_needs_manager_then_director(self):
        request = self._create_request([(self.laptop, 6, 1000.0)])  # 6000 >= 5000
        self.assertEqual(request.approval_level, "director")
        request.with_user(self.requester).action_submit()
        request.with_user(self.manager).action_approve()
        self.assertEqual(request.state, "director_approval")
        with self.assertRaises(AccessError):
            request.with_user(self.manager).action_approve()
        request.with_user(self.director).action_approve()
        self.assertEqual(request.state, "approved")

    def test_threshold_is_inclusive(self):
        request = self._create_request([(self.laptop, 5, 1000.0)])  # exactly 5000
        self.assertEqual(request.approval_level, "director")

    def test_only_department_manager_or_director_can_approve(self):
        request = self._create_request([(self.mouse, 1)])
        request.with_user(self.requester).action_submit()
        self.assertFalse(request.with_user(self.other_manager).can_approve)
        with self.assertRaises(AccessError):
            request.with_user(self.other_manager).action_approve()
        self.assertTrue(request.with_user(self.director).can_approve)

    def test_requester_cannot_approve_own_request(self):
        request = self._create_request([(self.mouse, 1)], user=self.manager)
        request.with_user(self.manager).action_submit()
        self.assertFalse(request.with_user(self.manager).can_approve)
        with self.assertRaises(AccessError):
            request.with_user(self.manager).action_approve()

    def test_department_without_manager_goes_to_director(self):
        dept = self.env["hr.department"].create({"name": "No Manager Dept"})
        request = self._create_request([(self.mouse, 1)], department_id=dept.id)
        self.assertEqual(request.approval_level, "director")
        request.with_user(self.requester).action_submit()
        self.assertEqual(request.state, "director_approval")

    def test_reject_with_reason_and_reset(self):
        request = self._create_request([(self.mouse, 1)])
        request.with_user(self.requester).action_submit()
        wizard = (
            self.env["procureflow.reject.wizard"]
            .with_user(self.manager)
            .create({"request_ids": [(6, 0, request.ids)], "reason": "Not needed this quarter"})
        )
        wizard.action_reject()
        self.assertEqual(request.state, "rejected")
        self.assertEqual(request.rejection_reason, "Not needed this quarter")
        self.assertEqual(request.approval_log_ids.sorted("id")[-1].decision, "rejected")

        request.with_user(self.requester).action_reset_draft()
        self.assertEqual(request.state, "draft")
        self.assertFalse(request.rejection_reason)

    def test_submit_requires_lines(self):
        request = self.env["procureflow.request"].with_user(self.requester).create({"title": "Empty"})
        with self.assertRaises(UserError):
            request.action_submit()

    def test_lines_locked_after_submission(self):
        request = self._create_request([(self.mouse, 1)])
        request.with_user(self.requester).action_submit()
        with self.assertRaises(UserError):
            request.with_user(self.requester).write({"line_ids": [(5, 0, 0)]})

    def test_needed_by_date_after_request_date(self):
        request = self._create_request([(self.mouse, 1)])
        with self.assertRaises(ValidationError):
            request.date_required = request.date_request.replace(year=request.date_request.year - 1)

    def test_record_rules(self):
        own = self._create_request([(self.mouse, 1)])
        other_dept = self.env["hr.department"].create({"name": "Other Dept"})
        foreign = self._create_request([(self.mouse, 1)], user=self.other_manager, department_id=other_dept.id)
        Request = self.env["procureflow.request"]
        visible_requester = Request.with_user(self.requester).search([("id", "in", (own | foreign).ids)])
        self.assertEqual(visible_requester, own)
        visible_manager = Request.with_user(self.manager).search([("id", "in", (own | foreign).ids)])
        self.assertEqual(visible_manager, own, "Department manager sees only the requests of the departments managed")
        visible_director = Request.with_user(self.director).search([("id", "in", (own | foreign).ids)])
        self.assertEqual(visible_director, own | foreign)

    def test_only_draft_or_cancelled_can_be_deleted(self):
        request = self._create_request([(self.mouse, 1)])
        request.with_user(self.requester).action_submit()
        with self.assertRaises(UserError):
            request.unlink()

    def test_dashboard_data(self):
        self._approve_fully(self._create_request([(self.mouse, 5)]))
        data = self.env["procureflow.request"].with_user(self.director).get_dashboard_data(period="month")
        self.assertEqual(
            set(data),
            {
                "currency_id",
                "period",
                "period_start",
                "departments",
                "kpis",
                "by_state",
                "spend",
                "top_vendors",
                "budgets",
                "alert_threshold",
                "recent",
            },
        )
        self.assertGreaterEqual(data["kpis"]["committed_count"], 1)
        self.assertGreaterEqual(data["kpis"]["lead_time_hours"], 0)
        self.assertTrue(any(b["id"] == self.budget.id for b in data["budgets"]))
        self.assertEqual(len(data["spend"]["months"]), 6)

        other = self.env["hr.department"].create({"name": "Empty Dept"})
        filtered = self.env["procureflow.request"].with_user(self.director).get_dashboard_data(department_id=other.id)
        self.assertEqual(filtered["kpis"]["committed_count"], 0)
        self.assertFalse(filtered["budgets"])

    def test_banner_counters(self):
        self._create_request([(self.mouse, 1)])
        submitted = self._create_request([(self.mouse, 1)])
        submitted.with_user(self.requester).action_submit()
        mine = self.env["procureflow.request"].with_user(self.requester).retrieve_dashboard()
        self.assertEqual(mine["my"]["draft"], 1)
        self.assertEqual(mine["my"]["in_approval"], 1)
        self.assertFalse(mine["is_approver"])
        manager = self.env["procureflow.request"].with_user(self.manager).retrieve_dashboard()
        self.assertEqual(manager["approve"]["manager"], 1)

    def test_late_filter(self):
        request = self._create_request([(self.mouse, 1)])
        request.date_request = request.date_request.replace(year=request.date_request.year - 1)
        request.date_required = request.date_request
        Request = self.env["procureflow.request"]
        self.assertTrue(request.is_late)
        self.assertIn(request, Request.search([("is_late", "=", True)]))
        self.assertNotIn(request, Request.search([("is_late", "=", False)]))

    def test_approval_steps(self):
        request = self._create_request([(self.laptop, 6, 1000.0)])  # director level
        self.assertEqual([s["key"] for s in request.get_approval_steps()], ["submit", "manager", "director", "result"])
        self.assertEqual(request.get_approval_steps()[0]["status"], "current")
        request.with_user(self.requester).action_submit()
        request.with_user(self.manager).action_approve()
        steps = {s["key"]: s["status"] for s in request.get_approval_steps()}
        self.assertEqual(steps, {"submit": "done", "manager": "done", "director": "current", "result": "todo"})
