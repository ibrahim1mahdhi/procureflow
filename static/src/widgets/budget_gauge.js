import { Component } from "@odoo/owl";
import { formatCurrency } from "@web/core/currency";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/** Stacked bar: budget already committed by other requests | this request | remaining. */
export class BudgetGauge extends Component {
    static template = "procureflow.BudgetGauge";
    static props = { ...standardWidgetProps };

    get data() {
        return this.props.record.data;
    }

    get hasBudget() {
        return this.data.budget_status !== "none" && this.data.budget_amount > 0;
    }

    /** Bar scale: the budget, or the total consumption when it exceeds the budget (overrun stays visible). */
    get scale() {
        return Math.max(this.data.budget_amount, this.data.budget_committed_others + this.data.committed_amount);
    }

    pct(value) {
        return Math.max(0, Math.min(100, (value / this.scale) * 100));
    }

    get othersPct() {
        return this.pct(this.data.budget_committed_others);
    }

    get requestPct() {
        return Math.min(this.pct(this.data.committed_amount), 100 - this.othersPct);
    }

    get isOver() {
        return this.usagePct > 100;
    }

    /** Position of the budget limit on the bar, when the total exceeds it. */
    get limitPct() {
        return this.pct(this.data.budget_amount);
    }

    get usagePct() {
        return Math.round(((this.data.budget_committed_others + this.data.committed_amount) / this.data.budget_amount) * 100);
    }

    get requestTone() {
        return { exceeded: "bg-danger", warning: "bg-warning" }[this.data.budget_status] || "bg-primary";
    }

    money(value) {
        const currency = this.data.currency_id;
        const currencyId = Array.isArray(currency) ? currency[0] : currency?.id;
        return formatCurrency(value || 0, currencyId, { digits: [69, 0] });
    }
}

registry.category("view_widgets").add("procureflow_budget_gauge", {
    component: BudgetGauge,
    fieldDependencies: [
        { name: "budget_status", type: "selection" },
        { name: "budget_amount", type: "monetary" },
        { name: "budget_committed_others", type: "monetary" },
        { name: "committed_amount", type: "monetary" },
        { name: "budget_remaining", type: "monetary" },
        { name: "currency_id", type: "many2one" },
    ],
});
