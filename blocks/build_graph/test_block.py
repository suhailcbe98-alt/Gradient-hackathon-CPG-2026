from __future__ import annotations

from contract.block import make_context
from contract.graph import Graph
from contract.store import Store

from .block import BuildGraph, BuildGraphInput

SETTINGS = {
    "nodes": [
        {"table": "raw.stores", "id_column": "store_id", "type": "store", "props": ["region"]},
        {"table": "raw.stores", "id_column": "cluster", "type": "cluster", "id_prefix": "cluster:"},
        {"table": "raw.retailers", "id_column": "retailer_id", "type": "retailer", "props": ["name"]},
        {"table": "raw.missing", "id_column": "x", "type": "x"},
    ],
    "edges": [
        {"table": "raw.stores", "source_column": "store_id", "target_column": "cluster",
         "type": "in_cluster", "target_prefix": "cluster:"},
        {"table": "raw.stores", "source_column": "store_id", "target_column": "retailer_id",
         "type": "belongs_to"},
    ],
}  # fmt: skip


def test_builds_typed_nodes_and_edges_and_skips_dangling() -> None:
    store = Store()
    store.load_rows("raw.retailers", [{"retailer_id": "R1", "name": "Navya"}])
    store.load_rows(
        "raw.stores",
        [
            {"store_id": "S1", "retailer_id": "R1", "region": "North", "cluster": "C1"},
            {"store_id": "S2", "retailer_id": "R1", "region": "North", "cluster": "C1"},
            {"store_id": "S3", "retailer_id": "R9", "region": "East", "cluster": "C2"},
        ],
    )
    out = (
        BuildGraph()
        .run(BuildGraphInput(), make_context(store=store, settings=SETTINGS))
        .output
    )
    assert out.node_counts == {"store": 3, "cluster": 2, "retailer": 1}
    assert out.edge_counts == {"in_cluster": 3, "belongs_to": 2}
    assert out.skipped_edges == 1  # S3 -> R9: no retailer R9
    graph = Graph(out.graph)
    assert {n["id"] for n in graph.neighbors("cluster:C1")} == {"S1", "S2"}
    path = graph.path("S1", "S2")  # two shortest paths: via the cluster or the retailer
    assert len(path) == 3 and path[1] in {"cluster:C1", "R1"}
    assert graph.node("S1")["props"] == {"region": "North"}
