import { registry } from "@web/core/registry";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { KanbanRenderer } from "@web/views/kanban/kanban_renderer";
import { listView } from "@web/views/list/list_view";
import { ListRenderer } from "@web/views/list/list_renderer";
import { RequestBanner } from "./request_banner";

export class RequestListRenderer extends ListRenderer {
    static template = "procureflow.RequestListRenderer";
    static components = { ...ListRenderer.components, RequestBanner };
}

export class RequestKanbanRenderer extends KanbanRenderer {
    static template = "procureflow.RequestKanbanRenderer";
    static components = { ...KanbanRenderer.components, RequestBanner };
}

registry.category("views").add("procureflow_request_list", { ...listView, Renderer: RequestListRenderer });
registry.category("views").add("procureflow_request_kanban", { ...kanbanView, Renderer: RequestKanbanRenderer });
