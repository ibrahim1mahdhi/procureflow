import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

/**
 * Counters shown above the purchase request list and kanban, in the style of the native
 * Purchase / Expenses banners. Each tile applies the corresponding search filters.
 */
export class RequestBanner extends Component {
    static template = "procureflow.RequestBanner";
    static props = { "*": true };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null });
        onWillStart(() => this.load());
        onWillUpdateProps(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("procureflow.request", "retrieve_dashboard", []);
    }

    get myTiles() {
        const my = this.state.data.my;
        return [
            { label: _t("Draft"), value: my.draft, filters: "my_requests,draft", tone: "info" },
            { label: _t("In Approval"), value: my.in_approval, filters: "my_requests,in_approval", tone: "info" },
            { label: _t("Approved"), value: my.approved, filters: "my_requests,approved", tone: "success" },
            { label: _t("Ordered"), value: my.ordered, filters: "my_requests,to_receive", tone: "success" },
            { label: _t("Late"), value: my.late, filters: "my_requests,late", tone: "danger" },
        ];
    }

    get approveTiles() {
        const a = this.state.data.approve;
        return [
            { label: _t("Waiting for me"), value: a.manager, filters: "to_approve_manager", tone: "warning" },
            { label: _t("Director level"), value: a.director, filters: "to_approve_director", tone: "warning" },
            { label: _t("Budget exceptions"), value: a.exceptional, filters: "in_approval,exceptional", tone: "danger" },
            { label: _t("Urgent"), value: a.urgent, filters: "in_approval,urgent", tone: "danger" },
        ];
    }

    tileClass(tile) {
        return tile.value ? `bg-${tile.tone}-subtle text-${tile.tone}-emphasis` : "bg-secondary-subtle text-secondary-emphasis";
    }

    applyFilters(filters) {
        const names = filters.split(",");
        const searchModel = this.env.searchModel;
        const items = searchModel.getSearchItems((item) => names.includes(item.name));
        searchModel.query = [];
        for (const item of items) {
            searchModel.toggleSearchItem(item.id);
        }
    }
}
