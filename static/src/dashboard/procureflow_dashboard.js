import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { cookie } from "@web/core/browser/cookie";
import { getColor } from "@web/core/colors/colors";
import { formatCurrency } from "@web/core/currency";
import { deserializeDate } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const STATE_TONES = {
    draft: "secondary",
    manager_approval: "info",
    director_approval: "info",
    approved: "success",
    sourcing: "warning",
    ordered: "primary",
    received: "success",
    rejected: "danger",
    cancelled: "secondary",
};

export class ProcureflowDashboard extends Component {
    static template = "procureflow.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.colorScheme = cookie.get("color_scheme") === "dark" ? "dark" : "light";
        this.state = useState({ data: null, period: "year", departmentId: false, loading: true });
        this.canvases = { spend: useRef("spendChart"), status: useRef("statusChart"), vendors: useRef("vendorChart") };
        this.charts = [];
        this.periods = [
            { id: "month", label: _t("Month") },
            { id: "quarter", label: _t("Quarter") },
            { id: "year", label: _t("Year") },
        ];

        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.load();
        });
        onMounted(() => this.renderCharts());
        onWillUnmount(() => this.destroyCharts());
    }

    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("procureflow.request", "get_dashboard_data", [], {
            period: this.state.period,
            department_id: this.state.departmentId || false,
        });
        this.state.loading = false;
    }

    async reload() {
        await this.load();
        this.destroyCharts();
        // Wait for OWL to patch the DOM before drawing on the canvases again.
        requestAnimationFrame(() => this.renderCharts());
    }

    setPeriod(period) {
        this.state.period = period;
        this.reload();
    }

    setDepartment(ev) {
        this.state.departmentId = parseInt(ev.target.value) || false;
        this.reload();
    }

    // ── Formatting ──
    money(value, { compact = false } = {}) {
        const currencyId = this.state.data.currency_id;
        if (compact) {
            return formatCurrency(value || 0, currencyId, { humanReadable: true, digits: [69, 0] });
        }
        return formatCurrency(value || 0, currencyId, { digits: [69, value >= 1000 ? 0 : 2] });
    }

    get leadTime() {
        const hours = this.state.data.kpis.lead_time_hours;
        if (!hours) {
            return "—";
        }
        return hours < 48 ? `${hours.toFixed(1)} h` : `${(hours / 24).toFixed(1)} ${_t("days")}`;
    }

    get periodLabel() {
        const start = deserializeDate(this.state.data.period_start);
        return _t("Since %s", start.toFormat("dd MMM yyyy"));
    }

    stateTone(state) {
        return STATE_TONES[state] || "secondary";
    }

    usageTone(usage) {
        if (usage >= 100) {
            return "danger";
        }
        return usage >= this.state.data.alert_threshold ? "warning" : "success";
    }

    barWidth(usage) {
        return Math.min(usage, 100);
    }

    avatar(userId) {
        return `/web/image/res.users/${userId}/avatar_128`;
    }

    // ── Charts (Odoo palette, light / dark aware) ──
    /** Odoo graph-view colors: palette sized to the number of series, so neighbours stay distinct. */
    color(index, count = 6) {
        return getColor(index, this.colorScheme, count);
    }

    chartTheme() {
        const dark = this.colorScheme === "dark";
        return { text: dark ? "#d1d5db" : "#4b5563", grid: dark ? "rgba(255,255,255,.08)" : "rgba(0,0,0,.06)" };
    }

    renderCharts() {
        const data = this.state.data;
        if (!data || !window.Chart) {
            return;
        }
        const theme = this.chartTheme();
        const Chart = window.Chart;
        const legend = { position: "bottom", labels: { color: theme.text, usePointStyle: true, boxWidth: 8 } };
        const moneyAxis = {
            border: { display: false },
            grid: { color: theme.grid },
            ticks: { color: theme.text, callback: (v) => this.money(v, { compact: true }) },
        };

        if (this.canvases.spend.el) {
            this.charts.push(
                new Chart(this.canvases.spend.el, {
                    type: "bar",
                    data: {
                        labels: data.spend.months.map((iso) => deserializeDate(iso).toFormat("LLL yyyy")),
                        datasets: data.spend.datasets.map((ds, i) => ({
                            ...ds,
                            backgroundColor: this.color(i, data.spend.datasets.length),
                            borderRadius: 6,
                            maxBarThickness: 36,
                        })),
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend,
                            tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label}: ${this.money(ctx.raw)}` } },
                        },
                        scales: {
                            x: { stacked: true, grid: { display: false }, ticks: { color: theme.text } },
                            y: { stacked: true, ...moneyAxis },
                        },
                    },
                })
            );
        }

        if (this.canvases.status.el) {
            const states = data.by_state.filter((s) => s.count > 0);
            this.charts.push(
                new Chart(this.canvases.status.el, {
                    type: "doughnut",
                    data: {
                        labels: states.map((s) => s.label),
                        datasets: [
                            {
                                data: states.map((s) => s.count),
                                backgroundColor: states.map((_s, i) => this.color(i, states.length)),
                                borderWidth: 0,
                            },
                        ],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        cutout: "70%",
                        plugins: { legend },
                        onClick: (_evt, elements) => {
                            if (elements.length) {
                                const s = states[elements[0].index];
                                this.openRequests(s.label, [["state", "=", s.state]]);
                            }
                        },
                    },
                })
            );
        }

        if (this.canvases.vendors.el && data.top_vendors.length) {
            this.charts.push(
                new Chart(this.canvases.vendors.el, {
                    type: "bar",
                    data: {
                        labels: data.top_vendors.map((v) => v.name),
                        datasets: [
                            {
                                data: data.top_vendors.map((v) => v.amount),
                                backgroundColor: this.color(0),
                                borderRadius: 6,
                                maxBarThickness: 18,
                            },
                        ],
                    },
                    options: {
                        indexAxis: "y",
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { legend: { display: false }, tooltip: { callbacks: { label: (ctx) => this.money(ctx.raw) } } },
                        scales: { x: moneyAxis, y: { grid: { display: false }, ticks: { color: theme.text } } },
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
    baseDomain() {
        return this.state.departmentId ? [["department_id", "=", this.state.departmentId]] : [];
    }

    openRequests(name, domain) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: "procureflow.request",
            views: [
                [false, "list"],
                [false, "kanban"],
                [false, "form"],
            ],
            domain: [...this.baseDomain(), ...domain],
        });
    }

    openAllRequests() {
        this.openRequests(_t("Requests"), []);
    }

    openToApprove() {
        this.action.doAction("procureflow.action_procureflow_request_to_approve");
    }

    openInApproval() {
        this.openRequests(_t("In Approval"), [["state", "in", ["manager_approval", "director_approval"]]]);
    }

    openCommitted() {
        this.openRequests(_t("Committed"), [
            ["state", "in", ["approved", "sourcing", "ordered", "received"]],
            ["date_request", ">=", this.state.data.period_start],
        ]);
    }

    openAwaitingReceipt() {
        this.openRequests(_t("Awaiting Receipt"), [["state", "=", "ordered"]]);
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
        this.action.doAction({ type: "ir.actions.act_window", res_model: "procureflow.request", views: [[false, "form"]] });
    }
}

registry.category("actions").add("procureflow.dashboard", ProcureflowDashboard);
