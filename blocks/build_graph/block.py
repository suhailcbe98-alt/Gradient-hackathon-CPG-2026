"""build_graph: build the knowledge graph from tables, for any data dir.

Node specs say which table and column give nodes of a type (and which columns
become props); edge specs say which two columns of a table are linked. Ids can
be prefixed ("cluster:") so two types never clash. Edges whose end is missing
are skipped and counted, never invented. The graph comes out as a GraphFile, so
a later block (an agent) wraps it with contract.graph.Graph and queries it.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from contract.block import Block, BlockContext, BlockResult
from contract.graph import EdgeSpec as GraphEdge
from contract.graph import GraphFile
from contract.graph import NodeSpec as GraphNode

_TABLE = re.compile(r"^(raw|clean|kpi)\.[a-z_][a-z0-9_]*$")
_COLUMN = re.compile(r"^[a-z_][a-z0-9_]*$")


class NodeRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str
    id_column: str
    type: str
    id_prefix: str = ""
    props: list[str] = Field(default_factory=list)


class EdgeRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str
    source_column: str
    target_column: str
    type: str
    source_prefix: str = ""
    target_prefix: str = ""


class BuildGraphInput(BaseModel):
    """No inputs: it reads the tables named in its settings."""

    model_config = ConfigDict(extra="forbid")


class BuildGraphOutput(BaseModel):
    graph: GraphFile
    node_counts: dict[str, int]
    edge_counts: dict[str, int]
    skipped_edges: int
    summary: str


class BuildGraphSettings(BaseModel):
    nodes: list[NodeRule] = Field(default_factory=list)
    edges: list[EdgeRule] = Field(default_factory=list)
    skip_missing_tables: bool = True


def _plain(value: Any) -> Any:
    if isinstance(value, dt.date | dt.datetime):
        return value.isoformat()
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


class BuildGraph(Block[BuildGraphInput, BuildGraphOutput]):
    name = "build_graph"
    input_model = BuildGraphInput
    output_model = BuildGraphOutput
    settings_model = BuildGraphSettings

    def run(
        self, inputs: BuildGraphInput, ctx: BlockContext
    ) -> BlockResult[BuildGraphOutput]:
        settings = BuildGraphSettings.model_validate(ctx.settings)
        tables = set(ctx.store.tables())
        nodes: dict[str, GraphNode] = {}
        node_counts: dict[str, int] = {}
        for rule in settings.nodes:
            if not self._usable(
                rule.table, [rule.id_column, *rule.props], tables, settings, ctx
            ):
                continue
            columns = ", ".join(dict.fromkeys([rule.id_column, *rule.props]))
            for row in ctx.store.query(f"SELECT DISTINCT {columns} FROM {rule.table}"):
                raw_id = row[rule.id_column]
                if raw_id is None or raw_id == "":
                    continue
                node_id = f"{rule.id_prefix}{raw_id}"
                props = {p: _plain(row[p]) for p in rule.props}
                if node_id in nodes:
                    nodes[node_id].props.update(
                        {k: v for k, v in props.items() if v is not None}
                    )
                    continue
                nodes[node_id] = GraphNode(id=node_id, type=rule.type, props=props)
                node_counts[rule.type] = node_counts.get(rule.type, 0) + 1
        edges: dict[tuple[str, str, str], GraphEdge] = {}
        edge_counts: dict[str, int] = {}
        skipped = 0
        for erule in settings.edges:
            cols = [erule.source_column, erule.target_column]
            if not self._usable(erule.table, cols, tables, settings, ctx):
                continue
            sql = f"SELECT DISTINCT {cols[0]} AS s, {cols[1]} AS t FROM {erule.table}"
            for row in ctx.store.query(sql):
                if row["s"] is None or row["t"] is None:
                    continue
                source = f"{erule.source_prefix}{row['s']}"
                target = f"{erule.target_prefix}{row['t']}"
                if source not in nodes or target not in nodes:
                    skipped += 1
                    continue
                key = (source, target, erule.type)
                if key not in edges:
                    edges[key] = GraphEdge(
                        source=source, target=target, type=erule.type
                    )
                    edge_counts[erule.type] = edge_counts.get(erule.type, 0) + 1
        if skipped:
            ctx.decide(
                "graph", "skipped edges", f"{skipped} edges pointed at missing nodes"
            )
        graph = GraphFile(nodes=list(nodes.values()), edges=list(edges.values()))
        summary = (
            f"graph: {len(nodes)} nodes {node_counts}, {len(edges)} edges {edge_counts}"
        )
        ctx.note(summary)
        return ctx.result(
            BuildGraphOutput(
                graph=graph,
                node_counts=node_counts,
                edge_counts=edge_counts,
                skipped_edges=skipped,
                summary=summary,
            )
        )

    @staticmethod
    def _usable(
        table: str,
        columns: list[str],
        tables: set[str],
        settings: BuildGraphSettings,
        ctx: BlockContext,
    ) -> bool:
        if not _TABLE.match(table) or not all(_COLUMN.match(c) for c in columns):
            raise ValueError(f"bad table or column in graph rule: {table} {columns}")
        if table not in tables:
            if not settings.skip_missing_tables:
                raise ValueError(f"{table} is not loaded")
            ctx.decide(
                table, "skipped", "table not loaded; its nodes or edges are left out"
            )
            return False
        return True
