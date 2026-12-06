from odoo import Command, fields
from odoo.tests import TransactionCase, new_test_user


class ProcureflowCase(TransactionCase):
    """Company, departments, users per role, budget, products and vendors shared by all tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write(
            {
                "procureflow_director_threshold": 5000.0,
                "procureflow_budget_policy": "exception",
                "procureflow_budget_alert_threshold": 80.0,
            }
        )

        groups = "procureflow.group_procureflow_user"
        cls.requester = new_test_user(cls.env, "pf_requester", groups=groups, name="Rita Requester")
        cls.manager = new_test_user(
            cls.env, "pf_manager", groups="procureflow.group_procureflow_manager", name="Max Manager"
        )
        cls.director = new_test_user(
            cls.env, "pf_director", groups="procureflow.group_procureflow_director", name="Diana Director"
        )
        cls.other_manager = new_test_user(
            cls.env, "pf_other", groups="procureflow.group_procureflow_manager", name="Oscar Other"
        )
        cls.buyer = new_test_user(
            cls.env, "pf_buyer", groups="purchase.group_purchase_user,base.group_user", name="Bob Buyer"
        )

        Employee = cls.env["hr.employee"]
        manager_emp = Employee.create({"name": "Max Manager", "user_id": cls.manager.id})
        cls.department = cls.env["hr.department"].create({"name": "PF Engineering", "manager_id": manager_emp.id})
        manager_emp.department_id = cls.department
        cls.requester_emp = Employee.create(
            {"name": "Rita Requester", "user_id": cls.requester.id, "department_id": cls.department.id}
        )

        today = fields.Date.today()
        cls.budget = cls.env["procureflow.budget"].create(
            {
                "name": "Engineering",
                "department_id": cls.department.id,
                "date_from": today.replace(month=1, day=1),
                "date_to": today.replace(month=12, day=31),
                "amount": 10000.0,
                "state": "active",
            }
        )

        cls.vendor_a = cls.env["res.partner"].create({"name": "Vendor A", "is_company": True})
        cls.vendor_b = cls.env["res.partner"].create({"name": "Vendor B", "is_company": True})
        cls.laptop = cls.env["product.product"].create(
            {
                "name": "PF Laptop",
                "is_storable": True,
                "purchase_ok": True,
                "standard_price": 1000.0,
                # Products created as superuser get the default taxes of every company; keep tests tax-neutral.
                "supplier_taxes_id": [Command.clear()],
                "taxes_id": [Command.clear()],
                "seller_ids": [
                    Command.create({"partner_id": cls.vendor_a.id, "price": 950.0}),
                    Command.create({"partner_id": cls.vendor_b.id, "price": 900.0}),
                ],
            }
        )
        cls.mouse = cls.env["product.product"].create(
            {
                "name": "PF Mouse",
                "purchase_ok": True,
                "standard_price": 20.0,
                "supplier_taxes_id": [Command.clear()],
                "taxes_id": [Command.clear()],
            }
        )

    def _create_request(self, lines, user=None, **vals):
        """lines: list of (product, quantity[, price])"""
        line_cmds = []
        for item in lines:
            line = {"product_id": item[0].id, "quantity": item[1]}
            if len(item) > 2:
                line["estimated_unit_price"] = item[2]
            line_cmds.append(Command.create(line))
        values = {"title": "Test request", "line_ids": line_cmds, **vals}
        request = self.env["procureflow.request"].with_user(user or self.requester).create(values)
        return request.with_env(self.env)

    def _approve_fully(self, request):
        request.with_user(self.requester).action_submit()
        if request.state == "manager_approval":
            request.with_user(self.manager).action_approve()
        if request.state == "director_approval":
            request.with_user(self.director).action_approve()
        return request
