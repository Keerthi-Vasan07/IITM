"""Undirected Breadth-First Search (BFS) integrated with the Dynamic Attribute Index.

Pipeline:
    USER QUERY
      ↓
    ATTRIBUTE INDEX (O(1) exact / normalized / token-assisted lookup)
      ↓
    STARTING NODE(S)
      ↓
    UNDIRECTED GRAPH (forward + reverse adjacency lists, preserving semantic labels)
      ↓
    BFS TRAVERSAL (queue + visited set, cycle-safe, configurable max_depth)
      ↓
    CONNECTED INFRASTRUCTURE RESULTS
"""
from __future__ import annotations

from collections import deque

from .util import natural_key


def undirected_neighbors(ds, node_id: str, relations: set[str] | None = None) -> list[tuple[str, str, str]]:
    """Return sorted ``(neighbor_id, relation, direction)`` across both edge directions."""
    if not ds.has(node_id):
        return []
    etype = ds.type(node_id)
    out: list[tuple[str, str, str]] = []
    for direction in ("forward", "reverse"):
        for triple in ds.triples_for(etype, None, direction):
            rel = triple[1]
            if relations and rel not in relations:
                continue
            for nid in ds.neighbors(node_id, triple, direction):
                out.append((nid, rel, direction))
    return sorted(out, key=lambda x: (natural_key(x[0]), x[1], x[2]))


def bfs_traverse(
    ds,
    start_id: str,
    max_depth: int | None = 2,
    relations: set[str] | None = None,
    entity_types: set[str] | None = None,
) -> dict:
    """Execute cycle-safe BFS on the undirected graph starting at ``start_id``."""
    if not ds.has(start_id):
        return dict(start=None, max_depth=max_depth, visited_count=0, levels={}, nodes=[], edges=[])

    visited: set[str] = {start_id}
    queue: deque[tuple[str, int, list[dict]]] = deque([(start_id, 0, [])])
    levels: dict[int, list[dict]] = {}
    discovered_nodes: list[dict] = []
    traversed_edges: list[dict] = []

    while queue:
        cur_id, depth, path = queue.popleft()
        ref = ds.ref(cur_id)
        node_info = dict(
            ref,
            depth=depth,
            path=path,
            attributes=dict(ds.records[cur_id]),
        )
        if not entity_types or ref["type"] in entity_types or cur_id == start_id:
            levels.setdefault(depth, []).append(node_info)
            discovered_nodes.append(node_info)

        if max_depth is not None and depth >= max_depth:
            continue

        for nid, rel, direction in undirected_neighbors(ds, cur_id, relations=relations):
            traversed_edges.append(
                dict(
                    from_id=cur_id,
                    to_id=nid,
                    relation=rel,
                    direction=direction,
                    depth=depth + 1,
                )
            )
            if nid not in visited:
                visited.add(nid)
                step = dict(
                    from_id=cur_id,
                    to_id=nid,
                    to_display=ds.display(nid),
                    to_type=ds.type(nid),
                    relation=rel,
                    direction=direction,
                )
                queue.append((nid, depth + 1, path + [step]))

    return dict(
        start=ds.ref(start_id),
        max_depth=max_depth,
        visited_count=len(visited),
        levels={str(k): v for k, v in sorted(levels.items())},
        nodes=discovered_nodes,
        edges=traversed_edges,
    )


def search_with_bfs(
    ds,
    query: str,
    start_id: str | None = None,
    max_depth: int | None = 2,
    entity_types: set[str] | None = None,
    relations: set[str] | None = None,
) -> dict:
    """Full pipeline: AttributeIndex -> Starting Node(s) -> Undirected BFS."""
    if start_id and ds.has(start_id):
        matches = [dict(ds.ref(start_id), matched_fields=["id"], match_type="id")]
        match_type = "id"
        chosen = start_id
    else:
        match_type, raw_hits = ds.attr_index.lookup(query, entity_types=entity_types)
        ids = sorted(raw_hits, key=natural_key)
        matches = [dict(ds.ref(i), matched_fields=sorted(raw_hits[i]), match_type=match_type) for i in ids]
        chosen = ids[0] if ids else None

    status = "none" if not matches else ("unique" if len(matches) == 1 else "ambiguous")
    bfs = bfs_traverse(ds, chosen, max_depth=max_depth, relations=relations, entity_types=entity_types) if chosen else None
    return dict(
        query=query,
        status=status,
        match_type=match_type,
        matches=matches,
        selected_start=ds.ref(chosen) if chosen else None,
        bfs=bfs,
    )
