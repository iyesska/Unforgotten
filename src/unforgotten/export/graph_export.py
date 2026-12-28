from __future__ import annotations

import json

from unforgotten.storage.graph import GraphStore


def export_graph_json(
    *,
    store: GraphStore | None = None,
    root_id: str | None = None,
    depth: int = 2,
    limit: int = 1000,
) -> dict[str, object]:
    """Export full graph or a root subgraph as a JSON-serializable dict."""
    graph_store = store or GraphStore()
    if root_id:
        return graph_store.subgraph(root_id, depth=depth, limit=limit)
    nodes = [e.to_dict() for e in graph_store.list_entities(limit=limit)]
    edges = [e.to_dict() for e in graph_store.list_edges(limit=limit)]
    evidence = [e.to_dict() for e in graph_store.list_evidence(limit=limit)]
    return {"root_id": None, "depth": None, "nodes": nodes, "edges": edges, "evidence": evidence}


def export_graph_graphml(
    *,
    store: GraphStore | None = None,
    root_id: str | None = None,
    depth: int = 2,
    limit: int = 1000,
) -> str:
    """Export graph/subgraph to GraphML (Gephi/Cytoscape/Maltego-adjacent tooling)."""
    data = export_graph_json(store=store, root_id=root_id, depth=depth, limit=limit)
    nodes = data.get("nodes", [])
    edges = data.get("edges", [])

    def esc(value: object) -> str:
        text = "" if value is None else str(value)
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;")
        )

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
        '  <key id="label" for="node" attr.name="label" attr.type="string"/>',
        '  <key id="type" for="node" attr.name="type" attr.type="string"/>',
        '  <key id="value" for="node" attr.name="value" attr.type="string"/>',
        '  <key id="nprops" for="node" attr.name="properties" attr.type="string"/>',
        '  <key id="first_seen" for="node" attr.name="first_seen" attr.type="string"/>',
        '  <key id="last_seen" for="node" attr.name="last_seen" attr.type="string"/>',
        '  <key id="etype" for="edge" attr.name="type" attr.type="string"/>',
        '  <key id="elabel" for="edge" attr.name="label" attr.type="string"/>',
        '  <key id="confidence" for="edge" attr.name="confidence" attr.type="string"/>',
        '  <key id="eprops" for="edge" attr.name="properties" attr.type="string"/>',
        '  <key id="observed_at" for="edge" attr.name="observed_at" attr.type="string"/>',
        '  <key id="run_id" for="edge" attr.name="run_id" attr.type="string"/>',
        '  <graph id="unforgotten" edgedefault="directed">',
    ]

    for node in nodes:  # type: ignore[assignment]
        node_id = esc(node["id"])
        lines.append(f'    <node id="{node_id}">')
        lines.append(f'      <data key="label">{esc(node.get("label"))}</data>')
        lines.append(f'      <data key="type">{esc(node.get("type"))}</data>')
        lines.append(f'      <data key="value">{esc(node.get("value"))}</data>')
        props = node.get("properties") or {}
        if props:
            encoded = json.dumps(props, ensure_ascii=False, sort_keys=True)
            lines.append(f'      <data key="nprops">{esc(encoded)}</data>')
        if node.get("first_seen"):
            lines.append(f'      <data key="first_seen">{esc(node.get("first_seen"))}</data>')
        if node.get("last_seen"):
            lines.append(f'      <data key="last_seen">{esc(node.get("last_seen"))}</data>')
        lines.append("    </node>")

    for edge in edges:  # type: ignore[assignment]
        edge_id = esc(edge["id"])
        source = esc(edge["source_id"])
        target = esc(edge["target_id"])
        lines.append(f'    <edge id="{edge_id}" source="{source}" target="{target}">')
        lines.append(f'      <data key="etype">{esc(edge.get("type"))}</data>')
        lines.append(f'      <data key="elabel">{esc(edge.get("label"))}</data>')
        lines.append(f'      <data key="confidence">{esc(edge.get("confidence"))}</data>')
        props = edge.get("properties") or {}
        if props:
            encoded = json.dumps(props, ensure_ascii=False, sort_keys=True)
            lines.append(f'      <data key="eprops">{esc(encoded)}</data>')
        if edge.get("observed_at"):
            lines.append(f'      <data key="observed_at">{esc(edge.get("observed_at"))}</data>')
        if edge.get("run_id"):
            lines.append(f'      <data key="run_id">{esc(edge.get("run_id"))}</data>')
        lines.append("    </edge>")

    lines.extend(["  </graph>", "</graphml>", ""])
    return "\n".join(lines)


def export_graph_csv_rows(
    *,
    store: GraphStore | None = None,
    limit: int = 5000,
) -> dict[str, list[dict[str, object]]]:
    """Return node/edge/evidence row dicts for CSV export."""
    graph_store = store or GraphStore()
    return {
        "nodes": [e.to_dict() for e in graph_store.list_entities(limit=limit)],
        "edges": [e.to_dict() for e in graph_store.list_edges(limit=limit)],
        "evidence": [e.to_dict() for e in graph_store.list_evidence(limit=limit)],
    }
