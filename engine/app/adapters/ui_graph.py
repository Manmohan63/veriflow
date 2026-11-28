"""Knowledge Graph Track adapter: Neo4j + NetworkX/JSON UI state graph and regression impact analyzer."""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import urldefrag

import networkx as nx
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.schemas import InteractiveElement, RunDetailResponse, StepRecord, utc_now

logger = logging.getLogger(__name__)


def _normalize_url(url: str) -> str:
    cleaned, _ = urldefrag((url or "").strip())
    return cleaned.rstrip("/") if cleaned.count("/") > 2 else cleaned


def _slug_token(value: Optional[str]) -> str:
    if not value:
        return "unknown"
    tokens = re.findall(r"[a-z0-9]+", value.lower())
    return "-".join(tokens[:5]) if tokens else "unknown"


class GraphComponentNode(BaseModel):
    """Interactive UI component discovered or exercised on a Page."""

    selector: str
    role: str = "generic"
    text: str = ""
    aria_label: Optional[str] = None
    healed_from: list[str] = Field(default_factory=list)


class StateTransitionInput(BaseModel):
    """Manual or programmatic transition record (`Page -[:TRIGGERS_ACTION]-> Page`)."""

    from_page: str
    to_page: str
    action: str = "click"
    selector: str
    button_text: Optional[str] = None
    aria_label: Optional[str] = None
    healed_from: Optional[str] = None
    flow: Optional[str] = None
    run_id: Optional[str] = None
    from_title: str = ""
    to_title: str = ""


class TriggeredEdgeImpact(BaseModel):
    """A `Page -[:TRIGGERS_ACTION]-> Page` edge directly or transitively affected by a change."""

    source_page: str
    target_page: str
    relation: Literal["TRIGGERS_ACTION"] = "TRIGGERS_ACTION"
    action: str
    selector: str
    label: str = ""
    flows: list[str] = Field(default_factory=list)


class RegressionImpactReport(BaseModel):
    """Downstream blast-radius report when a UI component or page changes."""

    query_selector: Optional[str] = None
    query_component_text: Optional[str] = None
    query_page_url: Optional[str] = None
    backend: str
    risk_level: Literal["critical", "high", "medium", "low", "none"]
    matched_selectors: list[str] = Field(default_factory=list)
    origin_pages: list[str] = Field(default_factory=list)
    direct_transitions: list[TriggeredEdgeImpact] = Field(default_factory=list)
    downstream_pages: list[str] = Field(default_factory=list)
    impacted_flows: list[str] = Field(default_factory=list)
    impacted_run_ids: list[str] = Field(default_factory=list)
    summary: str


class UIGraphAdapter:
    """Models application pages, buttons, and `Page -[:TRIGGERS_ACTION]-> Page` transitions.

    Persists to Neo4j when `NEO4J_URI` is configured and reachable, while always maintaining
    a synchronized `networkx.DiGraph` persisted to local JSON for zero-config fallback and fast
    reachability/impact queries.
    """

    RELATION_TYPE = "TRIGGERS_ACTION"

    def __init__(
        self,
        settings: Optional[Settings] = None,
        graph_path: Optional[Path] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.graph_path = graph_path or self.settings.ui_graph_path
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._graph: nx.DiGraph = nx.DiGraph()
        self._neo4j_synced_ok: bool = False
        self._load_local_graph()

    @property
    def active_backend(self) -> str:
        if self.settings.resolve_neo4j_uri() and self._neo4j_synced_ok:
            return "neo4j+networkx"
        if self.settings.resolve_neo4j_uri():
            return "networkx_json (neo4j_fallback)"
        return "networkx_json"

    def _load_local_graph(self) -> None:
        with self._lock:
            if not self.graph_path.exists():
                return
            try:
                raw = json.loads(self.graph_path.read_text(encoding="utf-8"))
                self._graph = nx.DiGraph()
                for node in raw.get("nodes", []):
                    page_id = node["page_id"]
                    self._graph.add_node(page_id, **node)
                for edge in raw.get("edges", []):
                    src = edge["source"]
                    dst = edge["target"]
                    attrs = {k: v for k, v in edge.items() if k not in ("source", "target")}
                    self._graph.add_edge(src, dst, **attrs)
            except Exception as exc:
                logger.warning("Failed to load UI state graph from %s: %s", self.graph_path, exc)
                self._graph = nx.DiGraph()

    def _save_local_graph(self) -> None:
        with self._lock:
            nodes_out: list[dict[str, Any]] = []
            for node_id, attrs in self._graph.nodes(data=True):
                payload = dict(attrs)
                payload["page_id"] = node_id
                nodes_out.append(payload)

            edges_out: list[dict[str, Any]] = []
            for src, dst, attrs in self._graph.edges(data=True):
                edge_payload = {"source": src, "target": dst, **attrs}
                edges_out.append(edge_payload)

            doc = {
                "updated_at": utc_now().isoformat(),
                "node_count": len(nodes_out),
                "edge_count": len(edges_out),
                "nodes": nodes_out,
                "edges": edges_out,
            }
            self.graph_path.write_text(
                json.dumps(doc, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def register_page_components(
        self,
        *,
        page_id: str,
        url: str,
        title: str = "",
        elements: Optional[list[InteractiveElement]] = None,
        flow: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> None:
        """Upsert a `Page` node and attach discovered interactive buttons/inputs."""
        with self._lock:
            existing = dict(self._graph.nodes[page_id]) if page_id in self._graph else {}
            components: dict[str, dict[str, Any]] = dict(existing.get("components") or {})
            flows: list[str] = list(existing.get("flows") or [])
            run_ids: list[str] = list(existing.get("run_ids") or [])

            if flow and flow not in flows:
                flows.append(flow)
            if run_id and run_id not in run_ids:
                run_ids.append(run_id)

            for el in elements or []:
                comp = components.get(el.css_selector, {})
                healed_from = list(comp.get("healed_from") or [])
                components[el.css_selector] = {
                    "selector": el.css_selector,
                    "role": el.role,
                    "text": el.text,
                    "aria_label": el.aria_label,
                    "healed_from": healed_from,
                }

            self._graph.add_node(
                page_id,
                page_id=page_id,
                label="Page",
                url=url,
                title=title or existing.get("title", ""),
                components=components,
                flows=flows,
                run_ids=run_ids,
                updated_at=utc_now().isoformat(),
            )
            self._save_local_graph()

        self._sync_page_to_neo4j(page_id=page_id, url=url, title=title)

    def record_transition(self, transition: StateTransitionInput) -> None:
        """Record a directed `Page -[:TRIGGERS_ACTION]-> Page` edge and sync to Neo4j/JSON."""
        src = transition.from_page.strip()
        dst = transition.to_page.strip()
        action_key = f"{transition.action}:{transition.selector}"

        with self._lock:
            self.register_page_components(
                page_id=src,
                url=src.split("#state:")[0],
                title=transition.from_title,
                flow=transition.flow,
                run_id=transition.run_id,
            )
            self.register_page_components(
                page_id=dst,
                url=dst.split("#state:")[0],
                title=transition.to_title,
                flow=transition.flow,
                run_id=transition.run_id,
            )

            # Attach selector & healed lineage onto the source page's component map
            src_components: dict[str, dict[str, Any]] = dict(
                self._graph.nodes[src].get("components") or {}
            )
            comp_entry = dict(
                src_components.get(
                    transition.selector,
                    {
                        "selector": transition.selector,
                        "role": "button" if transition.action == "click" else "Interactive",
                        "text": transition.button_text or "",
                        "aria_label": transition.aria_label,
                        "healed_from": [],
                    },
                )
            )
            if transition.button_text and not comp_entry.get("text"):
                comp_entry["text"] = transition.button_text
            if transition.aria_label and not comp_entry.get("aria_label"):
                comp_entry["aria_label"] = transition.aria_label
            healed_list = list(comp_entry.get("healed_from") or [])
            if transition.healed_from and transition.healed_from not in healed_list:
                healed_list.append(transition.healed_from)
            comp_entry["healed_from"] = healed_list
            src_components[transition.selector] = comp_entry
            self._graph.nodes[src]["components"] = src_components

            edge_data = (
                dict(self._graph.edges[src, dst]) if self._graph.has_edge(src, dst) else {}
            )
            transitions_map: dict[str, dict[str, Any]] = dict(edge_data.get("transitions") or {})
            existing_tr = dict(transitions_map.get(action_key) or {})
            tr_flows = list(existing_tr.get("flows") or [])
            if transition.flow and transition.flow not in tr_flows:
                tr_flows.append(transition.flow)
            tr_runs = list(existing_tr.get("run_ids") or [])
            if transition.run_id and transition.run_id not in tr_runs:
                tr_runs.append(transition.run_id)
            healed_aliases = list(existing_tr.get("healed_from") or [])
            if transition.healed_from and transition.healed_from not in healed_aliases:
                healed_aliases.append(transition.healed_from)

            transitions_map[action_key] = {
                "action": transition.action,
                "selector": transition.selector,
                "button_text": transition.button_text or existing_tr.get("button_text") or "",
                "aria_label": transition.aria_label or existing_tr.get("aria_label"),
                "healed_from": healed_aliases,
                "flows": tr_flows,
                "run_ids": tr_runs,
                "count": int(existing_tr.get("count", 0)) + 1,
                "last_triggered_at": utc_now().isoformat(),
            }

            self._graph.add_edge(
                src,
                dst,
                relation=self.RELATION_TYPE,
                transitions=transitions_map,
                updated_at=utc_now().isoformat(),
            )
            self._save_local_graph()

        self._sync_transition_to_neo4j(transition)

    def ingest_run(self, run: RunDetailResponse) -> dict[str, int]:
        """Automatically populate `Page -[:TRIGGERS_ACTION]-> Page` transitions from a completed run."""
        base_page = _normalize_url(run.url)
        current_page_id = base_page
        current_title = ""
        transitions_recorded = 0

        self.register_page_components(
            page_id=current_page_id,
            url=run.url,
            flow=run.flow,
            run_id=run.id,
        )

        for step in run.steps:
            if step.planned_action.action == "done":
                continue

            selector = step.selector_used or step.planned_action.css_selector or "body"
            next_page_id = self._derive_target_page_id(
                previous_page_id=current_page_id,
                step=step,
            )

            self.record_transition(
                StateTransitionInput(
                    from_page=current_page_id,
                    to_page=next_page_id,
                    action=step.planned_action.action,
                    selector=selector,
                    button_text=step.planned_action.target_text or step.planned_action.expected_text,
                    aria_label=step.planned_action.target_aria_label,
                    healed_from=step.healed_diff.old_selector if step.healed_diff else None,
                    flow=run.flow,
                    run_id=run.id,
                    from_title=current_title,
                    to_title=step.page_title,
                )
            )
            if step.interactive_dom:
                self.register_page_components(
                    page_id=next_page_id,
                    url=step.url or run.url,
                    title=step.page_title,
                    elements=step.interactive_dom,
                    flow=run.flow,
                    run_id=run.id,
                )

            current_page_id = next_page_id
            current_title = step.page_title
            transitions_recorded += 1

        return {
            "pages_total": self._graph.number_of_nodes(),
            "edges_total": self._graph.number_of_edges(),
            "transitions_ingested": transitions_recorded,
        }

    @staticmethod
    def _derive_target_page_id(previous_page_id: str, step: StepRecord) -> str:
        prev_base = previous_page_id.split("#state:")[0]
        step_base = _normalize_url(step.url) if step.url else prev_base
        if step_base and step_base != prev_base:
            return step_base

        # For Single-Page Application (SPA) interactions where URL does not change,
        # model interactive mutations (`click` / `type`) as distinct logical state nodes.
        act = step.planned_action
        if act.action in ("click", "type"):
            target_slug = _slug_token(
                act.target_text or act.target_aria_label or step.selector_used
            )
            return f"{step_base}#state:{act.action}-{target_slug}"
        return previous_page_id

    def analyze_regression_impact(
        self,
        *,
        selector: Optional[str] = None,
        component_text: Optional[str] = None,
        page_url: Optional[str] = None,
    ) -> RegressionImpactReport:
        """Identify downstream pages, transitions, and user flows impacted if a component or page changes."""
        sel_query = (selector or "").strip()
        txt_query = (component_text or "").strip().lower()
        url_query = _normalize_url(page_url) if page_url else ""

        matched_selectors: set[str] = set()
        origin_pages: set[str] = set()
        direct_transitions: list[TriggeredEdgeImpact] = []
        impacted_flows: set[str] = set()
        impacted_runs: set[str] = set()
        seed_downstream_nodes: set[str] = set()

        with self._lock:
            # 1. Match page nodes and hosted components
            for page_id, attrs in self._graph.nodes(data=True):
                node_url = _normalize_url(attrs.get("url", page_id))
                if url_query and (page_id == url_query or node_url == url_query):
                    origin_pages.add(page_id)
                    seed_downstream_nodes.add(page_id)
                    impacted_flows.update(attrs.get("flows") or [])
                    impacted_runs.update(attrs.get("run_ids") or [])

                components: dict[str, dict[str, Any]] = attrs.get("components") or {}
                for comp_sel, comp_info in components.items():
                    if self._component_matches(
                        comp_sel=comp_sel,
                        comp_info=comp_info,
                        sel_query=sel_query,
                        txt_query=txt_query,
                    ):
                        matched_selectors.add(comp_sel)
                        origin_pages.add(page_id)

            # 2. Match `Page -[:TRIGGERS_ACTION]-> Page` edges triggered by the target component/page
            for src, dst, edge_attrs in self._graph.edges(data=True):
                transitions_map: dict[str, dict[str, Any]] = edge_attrs.get("transitions") or {}
                for tr in transitions_map.values():
                    tr_sel = tr.get("selector", "")
                    tr_match = self._component_matches(
                        comp_sel=tr_sel,
                        comp_info={
                            "text": tr.get("button_text", ""),
                            "aria_label": tr.get("aria_label", ""),
                            "healed_from": tr.get("healed_from", []),
                        },
                        sel_query=sel_query,
                        txt_query=txt_query,
                    )
                    from_matched_page = bool(url_query and src in origin_pages)

                    if tr_match or from_matched_page or (tr_sel and tr_sel in matched_selectors):
                        if tr_sel:
                            matched_selectors.add(tr_sel)
                        origin_pages.add(src)
                        seed_downstream_nodes.add(dst)
                        tr_flows = list(tr.get("flows") or [])
                        tr_runs = list(tr.get("run_ids") or [])
                        impacted_flows.update(tr_flows)
                        impacted_runs.update(tr_runs)
                        direct_transitions.append(
                            TriggeredEdgeImpact(
                                source_page=src,
                                target_page=dst,
                                action=tr.get("action", "click"),
                                selector=tr_sel,
                                label=tr.get("button_text") or tr.get("aria_label") or "",
                                flows=tr_flows,
                            )
                        )

            # 3. Traverse directed state graph to collect all transitive downstream pages & flows
            downstream_pages: set[str] = set()
            for seed in seed_downstream_nodes:
                if seed in self._graph:
                    downstream_pages.add(seed)
                    descendants = nx.descendants(self._graph, seed)
                    downstream_pages.update(descendants)

            for d_page in downstream_pages:
                d_attrs = self._graph.nodes.get(d_page, {})
                impacted_flows.update(d_attrs.get("flows") or [])
                impacted_runs.update(d_attrs.get("run_ids") or [])

        flow_count = len(impacted_flows)
        downstream_count = len(downstream_pages)
        if flow_count >= 3 or downstream_count >= 4:
            risk: Literal["critical", "high", "medium", "low", "none"] = "critical"
        elif flow_count >= 2 or downstream_count >= 2:
            risk = "high"
        elif flow_count == 1 or downstream_count == 1 or origin_pages:
            risk = "medium"
        elif sel_query or txt_query or url_query:
            risk = "none"
        else:
            risk = "low"

        target_desc = sel_query or txt_query or url_query or "<unspecified>"
        summary = (
            f"Changing '{target_desc}' affects {len(origin_pages)} origin page(s), "
            f"{len(direct_transitions)} direct TRIGGERS_ACTION transition(s), "
            f"{downstream_count} downstream page state(s), and {flow_count} E2E user flow(s)."
        )

        return RegressionImpactReport(
            query_selector=sel_query or None,
            query_component_text=component_text or None,
            query_page_url=page_url or None,
            backend=self.active_backend,
            risk_level=risk,
            matched_selectors=sorted(matched_selectors),
            origin_pages=sorted(origin_pages),
            direct_transitions=direct_transitions,
            downstream_pages=sorted(downstream_pages),
            impacted_flows=sorted(impacted_flows),
            impacted_run_ids=sorted(impacted_runs),
            summary=summary,
        )

    @staticmethod
    def _component_matches(
        *,
        comp_sel: str,
        comp_info: dict[str, Any],
        sel_query: str,
        txt_query: str,
    ) -> bool:
        healed_from: list[str] = comp_info.get("healed_from") or []
        if sel_query:
            if (
                comp_sel == sel_query
                or sel_query in comp_sel
                or sel_query in healed_from
                or any(sel_query in h for h in healed_from)
            ):
                return True
        if txt_query:
            haystack = f"{comp_info.get('text', '')} {comp_info.get('aria_label', '')}".lower()
            if txt_query in haystack:
                return True
        return False

    def export_graph(self) -> dict[str, Any]:
        """Export full UI Knowledge Graph including Cypher statements for Neo4j visualization."""
        with self._lock:
            pages = [
                {"page_id": n, **attrs}
                for n, attrs in self._graph.nodes(data=True)
            ]
            edges = [
                {"source": u, "target": v, **attrs}
                for u, v, attrs in self._graph.edges(data=True)
            ]

        cypher_statements: list[str] = []
        for p in pages:
            pid = json.dumps(p["page_id"])
            purl = json.dumps(p.get("url", ""))
            ptitle = json.dumps(p.get("title", ""))
            cypher_statements.append(
                f"MERGE (:Page {{page_id: {pid}, url: {purl}, title: {ptitle}}});"
            )
        for e in edges:
            src = json.dumps(e["source"])
            dst = json.dumps(e["target"])
            for key, tr in (e.get("transitions") or {}).items():
                ak = json.dumps(key)
                sel = json.dumps(tr.get("selector", ""))
                act = json.dumps(tr.get("action", "click"))
                cypher_statements.append(
                    f"MATCH (a:Page {{page_id: {src}}}), (b:Page {{page_id: {dst}}}) "
                    f"MERGE (a)-[:TRIGGERS_ACTION {{action_key: {ak}, action: {act}, selector: {sel}}}]->(b);"
                )

        return {
            "backend": self.active_backend,
            "neo4j_configured": bool(self.settings.resolve_neo4j_uri()),
            "node_count": len(pages),
            "edge_count": len(edges),
            "pages": pages,
            "edges": edges,
            "cypher_export": cypher_statements,
        }

    def _sync_page_to_neo4j(self, *, page_id: str, url: str, title: str) -> None:
        uri = self.settings.resolve_neo4j_uri()
        if not uri:
            return
        try:
            from neo4j import GraphDatabase

            auth = (
                (self.settings.neo4j_username, self.settings.neo4j_password or "")
                if self.settings.neo4j_password is not None
                else None
            )
            with GraphDatabase.driver(uri, auth=auth) as driver:
                with driver.session(database=self.settings.neo4j_database) as session:
                    session.run(
                        """
                        MERGE (p:Page {page_id: $page_id})
                        SET p.url = $url,
                            p.title = CASE WHEN $title <> '' THEN $title ELSE coalesce(p.title, '') END,
                            p.updated_at = $updated_at
                        """,
                        page_id=page_id,
                        url=url,
                        title=title,
                        updated_at=utc_now().isoformat(),
                    )
            self._neo4j_synced_ok = True
        except Exception as exc:
            self._neo4j_synced_ok = False
            logger.warning(
                "Neo4j sync unavailable at %s (%s); continuing with local NetworkX/JSON fallback.",
                uri,
                exc,
            )

    def _sync_transition_to_neo4j(self, transition: StateTransitionInput) -> None:
        uri = self.settings.resolve_neo4j_uri()
        if not uri:
            return
        try:
            from neo4j import GraphDatabase

            auth = (
                (self.settings.neo4j_username, self.settings.neo4j_password or "")
                if self.settings.neo4j_password is not None
                else None
            )
            action_key = f"{transition.action}:{transition.selector}"
            with GraphDatabase.driver(uri, auth=auth) as driver:
                with driver.session(database=self.settings.neo4j_database) as session:
                    session.run(
                        """
                        MERGE (src:Page {page_id: $src})
                        MERGE (dst:Page {page_id: $dst})
                        MERGE (src)-[r:TRIGGERS_ACTION {action_key: $action_key}]->(dst)
                        SET r.action = $action,
                            r.selector = $selector,
                            r.button_text = $button_text,
                            r.flow = $flow,
                            r.run_id = $run_id,
                            r.updated_at = $updated_at
                        """,
                        src=transition.from_page,
                        dst=transition.to_page,
                        action_key=action_key,
                        action=transition.action,
                        selector=transition.selector,
                        button_text=transition.button_text or "",
                        flow=transition.flow or "",
                        run_id=transition.run_id or "",
                        updated_at=utc_now().isoformat(),
                    )
            self._neo4j_synced_ok = True
        except Exception as exc:
            self._neo4j_synced_ok = False
            logger.warning(
                "Neo4j transition sync failed (%s); retained in local NetworkX/JSON graph.",
                exc,
            )


def create_ui_graph_router(graph_adapter: UIGraphAdapter) -> APIRouter:
    """FastAPI router exposing UI State Knowledge Graph inspection and regression impact analysis."""
    router = APIRouter(prefix="/api/adapters/graph", tags=["adapter:ui-graph"])

    @router.get("", summary="Export discovered Page -[:TRIGGERS_ACTION]-> Page state graph")
    async def get_state_graph() -> dict[str, Any]:
        return graph_adapter.export_graph()

    @router.post("/transitions", summary="Record a Page -[:TRIGGERS_ACTION]-> Page transition")
    async def add_transition(payload: StateTransitionInput) -> dict[str, Any]:
        graph_adapter.record_transition(payload)
        return {
            "status": "recorded",
            "backend": graph_adapter.active_backend,
            "node_count": graph_adapter._graph.number_of_nodes(),
            "edge_count": graph_adapter._graph.number_of_edges(),
        }

    @router.get(
        "/impact",
        response_model=RegressionImpactReport,
        summary="Analyze downstream broken flows when a component selector, button, or page changes",
    )
    async def analyze_impact(
        selector: Optional[str] = Query(default=None, description="CSS/ID selector of changed component"),
        component_text: Optional[str] = Query(default=None, description="Button or accessible label text"),
        page_url: Optional[str] = Query(default=None, description="Page URL or state ID"),
    ) -> RegressionImpactReport:
        return graph_adapter.analyze_regression_impact(
            selector=selector,
            component_text=component_text,
            page_url=page_url,
        )

    return router
