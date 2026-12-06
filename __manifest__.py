{
    "name": "ProcureFlow — Advanced Procurement Management",
    "version": "19.0.1.0.0",
    "summary": "Purchase requests, multi-level approvals, departmental budgets and vendor offer comparison",
    "description": """
ProcureFlow adds a complete purchase request process on top of Odoo Purchase:

* Purchase requests by department, with estimated lines
* Multi-level approval: department manager, then director above a configurable amount
* Departmental budgets with consumption tracking, alerts and exceptional approvals
* Request for quotations to several vendors and side-by-side offer comparison
* Purchase orders can only be confirmed for approved requests
* Receipt tracking (partial / full) back on the request
* OWL dashboard, PDF report with QR code
""",
    "author": "Ibrahim Mahdhi",
    "website": "https://github.com/ibrahim1mahdhi",
    "category": "Supply Chain/Purchase",
    "license": "LGPL-3",
    "depends": ["purchase_stock", "hr", "mail"],
    "data": [
        "security/procureflow_security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/mail_activity_type_data.xml",
        "data/ir_cron_data.xml",
        "wizard/procureflow_rfq_wizard_views.xml",
        "wizard/procureflow_reject_wizard_views.xml",
        "views/procureflow_request_views.xml",
        "views/procureflow_budget_views.xml",
        "views/purchase_order_views.xml",
        "views/res_config_settings_views.xml",
        "views/procureflow_dashboard_views.xml",
        "views/procureflow_menus.xml",
        "report/procureflow_request_report.xml",
    ],
    "demo": ["demo/procureflow_demo.xml"],
    "assets": {
        "web.assets_backend": [
            "procureflow/static/src/dashboard/**/*",
        ],
    },
    "application": True,
    "installable": True,
}
