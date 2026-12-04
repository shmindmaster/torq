"""Automatic layered layout of a workflow graph, top to bottom, computed here so it is testable and the browser only draws.

Longest-path layering over the acyclic part of the graph (back edges of cycles are drawn around the side), long edges routed through
invisible dummy nodes so they do not cross boxes, barycentre ordering sweeps, then horizontal placement that pulls each node toward its neighbours."""
import sys
from collections import defaultdict

NODE_W, NODE_H, H_GAP, V_GAP, DUMMY_W, MARGIN = 184, 58, 34, 52, 26, 24


def _split_back_edges(ids, edges):
    """DFS from the sources; an edge to a node still on the stack closes a cycle and is a back edge."""
    adj = defaultdict(list)
    for e in edges:
        adj[e["from"]].append(e["to"])
    indeg = defaultdict(int)
    for e in edges:
        indeg[e["to"]] += 1
    state, back = {}, set()
    for root in [i for i in ids if not indeg[i]] + list(ids):
        if root in state:
            continue
        stack = [(root, iter(adj[root]))]
        state[root] = 1
        while stack:
            v, it = stack[-1]
            for w in it:
                if state.get(w) == 1:
                    back.add((v, w))
                elif w not in state:
                    state[w] = 1
                    stack.append((w, iter(adj[w])))
                    break
            else:
                state[v] = 2
                stack.pop()
    return back


def _layers(ids, forward):
    preds = defaultdict(list)
    for a, b in forward:
        preds[b].append(a)
    layer = {}

    def depth(n):
        if n not in layer:
            layer[n] = max((depth(p) + 1 for p in preds[n]), default=0)
        return layer[n]
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * len(ids) + 100))
    for n in ids:
        depth(n)
    return layer


def layout(workflow):
    nodes, edges = workflow.get("nodes", []), workflow.get("edges", [])
    ids = [n["id"] for n in nodes]
    known = set(ids)
    edges = [e for e in edges if e.get("from") in known and e.get("to") in known]
    back = _split_back_edges(ids, edges)
    forward = [(e["from"], e["to"]) for e in edges if (e["from"], e["to"]) not in back and e["from"] != e["to"]]
    layer = _layers(ids, forward)

    # long edges become chains through dummy nodes, one per intermediate layer
    chains, rows = {}, defaultdict(list)
    for n in ids:
        rows[layer[n]].append(n)
    nxt, prv = defaultdict(list), defaultdict(list)
    for k, (a, b) in enumerate(dict.fromkeys(forward)):
        chain = [a]
        for lv in range(layer[a] + 1, layer[b]):
            d = f"~{k}:{lv}"
            rows[lv].append(d)
            layer[d] = lv
            chain.append(d)
        chain.append(b)
        chains[(a, b)] = chain
        for x, y in zip(chain, chain[1:]):
            nxt[x].append(y)
            prv[y].append(x)

    top = max(rows) if rows else 0
    pos = {}

    def reindex():
        for lv in rows:
            for i, n in enumerate(rows[lv]):
                pos[n] = i

    def sweep(levels, nbrs):
        for lv in levels:
            keyed = [(sum(pos[m] for m in nbrs[n]) / len(nbrs[n]) if nbrs[n] else pos[n], pos[n], n) for n in rows[lv]]
            rows[lv] = [n for _, _, n in sorted(keyed)]
            for i, n in enumerate(rows[lv]):
                pos[n] = i
    reindex()
    for _ in range(4):
        sweep(range(1, top + 1), prv)
        sweep(range(top - 1, -1, -1), nxt)

    width = lambda n: DUMMY_W if n.startswith("~") else NODE_W  # noqa: E731
    cx = {}
    for lv in sorted(rows):
        x = 0.0
        for n in rows[lv]:
            cx[n] = x + width(n) / 2
            x += width(n) + H_GAP
    for _ in range(6):  # pull toward neighbours, keep order and spacing, down then up
        for levels, nbrs in ((range(1, top + 1), prv), (range(top - 1, -1, -1), nxt)):
            for lv in levels:
                want = {n: (sum(cx[m] for m in nbrs[n]) / len(nbrs[n]) if nbrs[n] else cx[n]) for n in rows[lv]}
                prev = None
                for n in rows[lv]:
                    cx[n] = want[n] if prev is None else max(want[n], cx[prev] + (width(prev) + width(n)) / 2 + H_GAP)
                    prev = n
    left = min((cx[n] - width(n) / 2 for n in cx), default=0)
    for n in cx:
        cx[n] += MARGIN - left
    right = max((cx[n] + width(n) / 2 for n in cx), default=0)

    out_nodes = {n: {"x": round(cx[n] - NODE_W / 2, 1), "y": MARGIN + layer[n] * (NODE_H + V_GAP), "w": NODE_W, "h": NODE_H, "layer": layer[n]} for n in ids}
    height = MARGIN * 2 + (top + 1) * NODE_H + top * V_GAP
    side = right + 46
    out_edges = []
    for e in edges:
        a, b = e["from"], e["to"]
        A, B = out_nodes[a], out_nodes[b]
        if (a, b) in back or a == b:
            sx, sy, tx, ty = A["x"] + NODE_W, A["y"] + NODE_H / 2, B["x"] + NODE_W, B["y"] + NODE_H / 2
            d = f"M{sx:g},{sy:g} C{side:g},{sy:g} {side:g},{ty:g} {tx:g},{ty:g}"
            out_edges.append({**e, "d": d, "lx": round(side - 6, 1), "ly": round((sy + ty) / 2, 1), "back": True})
            continue
        chain = chains[(a, b)]
        x_from, y_from = cx[a], A["y"] + NODE_H
        d = f"M{x_from:g},{y_from:g}"
        for m in chain[1:]:
            x_to, y_to = cx[m], MARGIN + layer[m] * (NODE_H + V_GAP)
            mid = (y_from + y_to) / 2
            d += f" C{x_from:g},{mid:g} {x_to:g},{mid:g} {x_to:g},{y_to:g}"
            x_from, y_from = x_to, y_to
            if m.startswith("~"):  # straight through the row of the dummy node
                y_from = y_to + NODE_H
                d += f" L{x_to:g},{y_from:g}"
        first_x = cx[chain[1]]
        out_edges.append({**e, "d": d, "lx": round(cx[a] + (first_x - cx[a]) * 0.25, 1), "ly": round(A["y"] + NODE_H + 15, 1), "back": False})
    return {"nodes": out_nodes, "edges": out_edges, "width": round(max(right, side if back else 0) + MARGIN, 1), "height": height}

