import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

/** Horizontal stepper: Submitted → Manager → Director → Approved, with who / when for each step. */
export class ApprovalSteps extends Component {
    static template = "procureflow.ApprovalSteps";
    static props = { ...standardWidgetProps };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ steps: [] });
        onWillStart(() => this.load(this.props));
        onWillUpdateProps((next) => {
            const { record } = next;
            // Reload only when something that changes the steps changed.
            const key = `${record.resId}|${record.data.state}|${record.data.approval_level}`;
            if (key !== this.loadedKey) {
                return this.load(next);
            }
        });
    }

    async load({ record }) {
        this.loadedKey = `${record.resId}|${record.data.state}|${record.data.approval_level}`;
        this.state.steps = record.resId
            ? await this.orm.call("procureflow.request", "get_approval_steps", [[record.resId]])
            : [];
    }

    formatDate(value) {
        return value ? formatDateTime(deserializeDateTime(value), { format: "dd MMM, HH:mm" }) : "";
    }

    icon(step) {
        return { done: "fa-check", rejected: "fa-times", current: "fa-hourglass-half" }[step.status] || "";
    }
}

registry.category("view_widgets").add("procureflow_approval_steps", { component: ApprovalSteps });
