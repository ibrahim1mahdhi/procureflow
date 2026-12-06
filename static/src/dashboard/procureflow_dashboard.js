import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { formatCurrency } from "@web/core/currency";
import { deserializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const PALETTE = ["#3b82f6", "#22d3ee", "#a78bfa", "#f59e0b", "#10b981", "#f43f5e", "#64748b"];
const STATE_COLORS = {
    draft: "#94a3b8",
    manager_approval: "#3b82f6",
    director_approval: "#6366f1",
    approved: "#10b981",
    sourcing: "#f59e0b",
    ordered: "#22d3ee",
    received: "#059669",
    rejected: "#f43f5e",
    cancelled: "#cbd5e1",
};

export class ProcureflowDashboard extends Component {
    static template = "procureflow.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null });
        this.spendCanvas = useRef("spendChart");
        this.stateCanvas = useRef("stateChart");
        this.charts = [];

        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.load();
        });
        onMounted(() => this.renderCharts());
        onWillUnmount(() => this.destroyCharts());
    }

    async load() {
        this.state.data = await this.orm.call("procureflow.request", "get_dashboard_data", []);
    }

    async refresh() {
        await this.load();
        this.destroyCharts();
        this.renderCharts();
    }

    // ── Formatting ──
    /** Amount in the company currency, formatted with the user's language (Odoo formatter). */
    money(value, { compact = false } = {}) {
        const currencyId = this.state.data.currency_id;
        if (compact) {
            return formatCurrency(value || 0, currencyId, { humanReadable: true, digits: [69, 0] });
        }
        return formatCurrency(value || 0, currencyId, { digits: [69, value >= 1000 ? 0 : 2] });
    }

    usageClass(usage) {
        if (usage >= 100) {
            return "bg-danger";
        }
        if (usage >= this.state.data.alert_threshold) {
            return "bg-warning";
        }
        return "bg-success";
    }

    barWidth(usage) {
        return Math.min(usage, 100);
    }

    stateColor(state) {
        return STATE_COLORS[state] || "#94a3b8";
    }

    // ── Charts ──
    renderCharts() {
        const data = this.state.data;
        if (!data || !window.Chart) {
            return;
        }
        const textColor = getComputedStyle(document.body).getPropertyValue("--body-color") || "#4a5568";

        if (this.spendCanvas.el) {
            this.charts.push(
                new window.Chart(this.spendCanvas.el, {
                    type: "bar",
                    data: {
                        labels: data.spend.months.map((iso) => deserializeDate(iso).toFormat("LLL yyyy")),
                        datasets: data.spend.datasets.map((ds, i) => ({
                            ...ds,
                            backgroundColor: PALETTE[i % PALETTE.length],
                            borderRadius: 4,
                            maxBarThickness: 38,
                        })),
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend: { position: "bottom", labels: { color: textColor, boxWidth: 12 } },
                            tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label}: ${this.money(ctx.raw)}` } },
                        },
                        scales: {
                            x: { stacked: true, grid: { display: false }, ticks: { color: textColor } },
                            y: {
                                stacked: true,
                                ticks: { color: textColor, callback: (v) => this.money(v, { compact: true }) },
                                grid: { color: "rgba(148,163,184,0.15)" },
                            },
                        },
                    },
                })
            );
        }

        if (this.stateCanvas.el) {
            const states = data.by_state.filter((s) => s.count > 0);
            this.charts.push(
                new window.Chart(this.stateCanvas.el, {
                    type: "doughnut",
                    data: {
                        labels: states.map((s) => s.label),
                        datasets: [
                            {
                                data: states.map((s) => s.count),
                                backgroundColor: states.map((s) => this.stateColor(s.state)),
                                borderWidth: 0,
                            },
                        ],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        cutout: "68%",
                        plugins: { legend: { position: "right", labels: { color: textColor, boxWidth: 12 } } },
                        onClick: (_evt, elements) => {
                            if (elements.length) {
                                this.openRequests(_t("Requests"), [["state", "=", states[elements[0].index].state]]);
                            }
                        },
                    },
                })
            );
        }
    }

    destroyCharts() {
        for (const chart of this.charts) {
            chart.destroy();
        }
        this.charts = [];
    }

    // ── Navigation ──
    openRequests(name, domain) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: "procureflow.request",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain,
        });
    }

    openToApprove() {
        this.action.doAction("procureflow.action_procureflow_request_to_approve");
    }

    openInApproval() {
        this.openRequests(_t("In Approval"), [["state", "in", ["manager_approval", "director_approval"]]]);
    }

    openAwaitingReceipt() {
        this.openRequests(_t("Awaiting Receipt"), [["state", "=", "ordered"]]);
    }

    openApprovedMonth() {
        const start = new Date();
        start.setDate(1);
        const isoStart = `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, "0")}-01 00:00:00`;
        this.openRequests(_t("Approved This Month"), [["approved_date", ">=", isoStart]]);
    }

    openBudgets() {
        this.action.doAction("procureflow.action_procureflow_budget");
    }

    openBudget(id) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "procureflow.budget", res_id: id, views: [[false, "form"]] });
    }

    openRequest(id) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "procureflow.request", res_id: id, views: [[false, "form"]] });
    }

    newRequest() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "procureflow.request",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("procureflow.dashboard", ProcureflowDashboard);
