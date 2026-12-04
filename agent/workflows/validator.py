"""Workflow validator. Reports errors (the workflow must not be saved or trusted) and warnings, each with the node id it is about.

Errors: every action has a compensation node that is wired from a failure or mismatch edge; no write is reachable without passing an approval or a
policy gate; no cycle without an exit; structural problems (duplicate ids, unknown types, dangling edges, illegal conditions, bad parameters).
Warnings: unreachable nodes, and writes that a value or criticality gate alone authorises (no human approval, no auto-approve rule)."""
from collections import defaultdict, deque

from . import catalog


def _issue(code, message, node=None, **extra):
    return {"code": code, "node": node, "message": message, **extra}


def _grants(n, cond):
    """An edge authorises the writes behind it only when it is the approved edge of a human approval or the pass edge of a policy gate."""
    return (n["type"] == "approval" and cond == "approved") or (n["type"] == "gate" and n.get("kind") in catalog.POLICY_GATE_KINDS and cond == "pass")


def _grants_strongly(n, cond):
    """Approved by a person, or passed the auto-approve policy gate (which stands in for a person)."""
    return (n["type"] == "approval" and cond == "approved") or (n["type"] == "gate" and n.get("kind") in catalog.AUTHORISING_GATE_KINDS and cond == "pass")


def _reach(starts, adj, skip_edge=lambda a, b, cond: False):
    """Nodes reachable from starts, never following an edge for which skip_edge(a, b, cond) is true. adj maps a node to [(b, cond)]."""
    seen, queue = set(), deque(starts)
    while queue:
        cur = queue.popleft()
        if cur in seen:
            continue
        seen.add(cur)
        queue.extend(b for b, cond in adj.get(cur, ()) if not skip_edge(cur, b, cond))
    return seen


def _sccs(ids, adj):
    """Tarjan, iterative. Returns the strongly connected components that contain a cycle."""
    index, low, on, stack, out, counter = {}, {}, set(), [], [], [0]
    for root in ids:
        if root in index:
            continue
        work = [(root, iter(adj.get(root, ())))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(adj.get(w, ()))))
                    advanced = True
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                if len(comp) > 1 or v in adj.get(v, ()):
                    out.append(comp)
    return out


def _check_params(n, roles, errors):
    nid, t = n["id"], n["type"]
    if t == "trigger" and n.get("kind") not in catalog.TRIGGER_KINDS:
        errors.append(_issue("unknown_trigger_kind", f"Trigger kind must be one of {', '.join(catalog.TRIGGER_KINDS)}", nid))
    elif t == "detect" and n.get("rule") not in catalog.DETECT_RULES:
        errors.append(_issue("unknown_detect_rule", f"Detect rule must be one of {', '.join(catalog.DETECT_RULES)}", nid))
    elif t == "gate":
        if n.get("kind") not in catalog.GATE_KINDS:
            errors.append(_issue("unknown_gate_kind", f"Gate kind must be one of {', '.join(catalog.GATE_KINDS)}", nid))
        elif n["kind"] == "scope" and not n.get("scope"):
            errors.append(_issue("gate_missing_parameter", "A scope gate needs a scope (intra_plant or cross_plant)", nid))
        elif n["kind"] == "flag" and not n.get("flag"):
            errors.append(_issue("gate_missing_parameter", "A flag gate needs a flag name", nid))
    elif t == "approval":
        if roles is not None and n.get("role") not in roles:
            errors.append(_issue("unknown_role", f"Role '{n.get('role')}' is not a role in the customer profile", nid))
        sla = n.get("sla_hours")
        if isinstance(sla, bool) or not isinstance(sla, (int, float)) or sla <= 0:
            errors.append(_issue("invalid_sla_hours", "An approval needs sla_hours greater than 0", nid))
    elif t == "action" and n.get("action") not in catalog.ACTIONS:
        errors.append(_issue("unknown_action", f"Action must be one of {', '.join(catalog.ACTIONS)}", nid))
    elif t == "reconcile":
        systems = n.get("systems")
        if not isinstance(systems, list) or not systems or any(s not in ("SAP", "MAXIMO") for s in systems):
            errors.append(_issue("invalid_reconcile_systems", "Reconcile needs systems: a list of SAP and/or MAXIMO", nid))
    elif t == "notify":
        if n.get("mode") != "draft":
            errors.append(_issue("notify_must_be_draft", "Notifications are drafts only: set mode to 'draft'. The agent never sends.", nid))
        if roles is not None and n.get("to_role") not in roles:
            errors.append(_issue("unknown_role", f"Role '{n.get('to_role')}' is not a role in the customer profile", nid))
        if n.get("status", catalog.NOTIFY_STATUS.get(n.get("template"))) not in ("planned", "implemented"):
            errors.append(_issue("invalid_notify_status", "A notify node's status is 'planned' or 'implemented'", nid))
        if n.get("template") not in catalog.NOTIFY_TEMPLATES:
            errors.append(_issue("unknown_template", f"Template must be one of {', '.join(catalog.NOTIFY_TEMPLATES)}", nid))


STR_FIELDS = ("type", "kind", "rule", "action", "role", "to_role", "template", "compensates", "scope", "flag", "mode", "status")
NUM_FIELDS = ("threshold", "min_idle_months", "min_confidence", "tolerance")
SELECTOR_KEYS = ("types", "scopes", "flags_any", "flags_none")


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0


def shape_errors(workflow):
    """Type-level problems that would make any later check or the simulator raise. A workflow with these is reported and not analysed further,
    so a hand-edited file or a hostile /save body produces 400 errors, never a 500."""
    if not isinstance(workflow, dict):
        return [_issue("malformed", "A workflow is a JSON object with 'nodes' and 'edges' lists")]
    out = []
    if not isinstance(workflow.get("nodes"), list) or not isinstance(workflow.get("edges"), list):
        return [_issue("malformed", "A workflow needs a 'nodes' list and an 'edges' list")]
    if not isinstance(workflow.get("id"), str) or not workflow.get("id"):
        out.append(_issue("missing_id", "The workflow needs a string id"))
    prio = workflow.get("priority", 100)
    if isinstance(prio, bool) or not isinstance(prio, int):
        out.append(_issue("invalid_priority", "priority must be an integer (lower runs first)"))
    sel = workflow.get("applies_to", {})
    if not isinstance(sel, dict) or any(k not in SELECTOR_KEYS or not isinstance(v, list) or any(not isinstance(x, str) for x in v) for k, v in sel.items()):
        out.append(_issue("invalid_applies_to", f"applies_to is an object whose keys are {', '.join(SELECTOR_KEYS)}, each a list of strings"))
    for n in workflow["nodes"]:
        if not isinstance(n, dict) or not isinstance(n.get("id"), str) or not n["id"]:
            out.append(_issue("malformed_node", "Every node is an object with a string id"))
            continue
        for f in STR_FIELDS:
            if f in n and not isinstance(n[f], str):
                out.append(_issue("invalid_field_type", f"'{f}' must be a string", n["id"]))
        for f in NUM_FIELDS:
            if f in n and not _number(n[f]):
                out.append(_issue("invalid_parameter", f"'{f}' must be a number of at least 0", n["id"]))
        if "levels" in n and (not isinstance(n["levels"], list) or any(not isinstance(x, str) for x in n["levels"])):
            out.append(_issue("invalid_parameter", "'levels' must be a list of strings", n["id"]))
        if "systems" in n and (not isinstance(n["systems"], list) or any(not isinstance(x, str) for x in n["systems"])):
            out.append(_issue("invalid_parameter", "'systems' must be a list of strings", n["id"]))
    for e in workflow["edges"]:
        if not isinstance(e, dict) or any(not isinstance(e.get(k), str) for k in ("from", "to", "condition")):
            out.append(_issue("malformed_edge", "Every edge is an object with string 'from', 'to' and 'condition'"))
    return out


def _coverage(starts, out, by_id):
    """Actions whose compensation node is reached from `starts` by walking compensation nodes (the reverse-order unwind chain)."""
    seen, queue, covered = set(), deque(b for b in starts if by_id[b]["type"] == "compensation"), set()
    while queue:
        c = queue.popleft()
        if c in seen:
            continue
        seen.add(c)
        covered.add(by_id[c].get("compensates"))
        queue.extend(b for b, _ in out.get(c, ()) if by_id[b]["type"] == "compensation")
    return covered


def validate(workflow, roles=None):
    """roles: the set of role names in the customer profile (approval and notify roles are checked when given)."""
    errors, warnings = shape_errors(workflow), []
    if errors:
        return {"valid": False, "errors": errors, "warnings": []}
    nodes, edges = workflow["nodes"], workflow["edges"]

    by_id, seen = {}, set()
    for n in nodes:
        if n["id"] in seen:
            errors.append(_issue("duplicate_node_id", f"Node id '{n['id']}' is used more than once", n["id"]))
            continue
        seen.add(n["id"])
        if n.get("type") not in catalog.NODE_TYPES:
            errors.append(_issue("unknown_node_type", f"Node type must be one of {', '.join(catalog.NODE_TYPES)}", n["id"]))
            continue
        by_id[n["id"]] = n
        _check_params(n, roles, errors)

    out, inc, adj = defaultdict(list), defaultdict(list), defaultdict(list)
    for e in edges:
        a, b, cond = e["from"], e["to"], e["condition"]
        if a not in by_id or b not in by_id:
            errors.append(_issue("edge_unknown_node", f"Edge {a} -> {b} points at a node that does not exist", a if a in by_id else (b if b in by_id else a), edge=[a, b]))
            continue
        if cond not in catalog.CONDITIONS[by_id[a]["type"]]:
            errors.append(_issue("invalid_edge_condition", f"A {by_id[a]['type']} node's edges must use one of: {', '.join(catalog.CONDITIONS[by_id[a]['type']])} (got '{cond}')", a, edge=[a, b]))
            continue
        out[a].append((b, cond))
        inc[b].append((a, cond))
        adj[a].append(b)

    triggers = [i for i, n in by_id.items() if n["type"] == "trigger"]
    if not triggers:
        errors.append(_issue("no_trigger", "A workflow needs at least one trigger node"))
    for t in triggers:
        if inc[t]:
            errors.append(_issue("trigger_has_incoming_edge", "A trigger starts a workflow and cannot have incoming edges", t))
    for i, n in by_id.items():
        if n["type"] in ("trigger", "detect") and not out[i]:
            errors.append(_issue("dead_end", f"A {n['type']} node must lead somewhere", i))

    comp_of = defaultdict(list)
    for i, n in by_id.items():
        if n["type"] == "compensation":
            target = by_id.get(n.get("compensates"))
            if not target or target["type"] != "action":
                errors.append(_issue("compensation_target_not_action", f"A compensation node must name the action it reverses in 'compensates' (got '{n.get('compensates')}')", i))
            else:
                comp_of[target["id"]].append(i)
            if n.get("mode") not in ("automatic", "manual"):
                errors.append(_issue("invalid_compensation_mode", "Compensation mode must be 'automatic' or 'manual'", i))
    fail_targets = [b for a, rows in out.items() for b, c in rows if c in ("failure", "mismatch")]
    unwound = _reach(fail_targets, out)
    for i, n in by_id.items():
        if n["type"] != "action":
            continue
        if not comp_of[i]:
            errors.append(_issue("action_without_compensation", f"Action '{i}' has no compensation node: add one with compensates='{i}'", i))
        if not any(c == "failure" for _, c in out[i]):
            errors.append(_issue("action_without_failure_edge", f"Action '{i}' needs a 'failure' edge so a failed write is unwound", i))
    for i, n in by_id.items():
        if n["type"] == "compensation" and n.get("compensates") in by_id and i not in unwound:
            errors.append(_issue("compensation_not_wired", f"Compensation '{i}' is not reachable from any failure or mismatch edge, so it would never run", i))

    # unwind coverage: like executor._compensate, a failure reverses every leg completed before it, in reverse order
    forward_in = defaultdict(list)
    for a, rows in out.items():
        forward_in_rows = [(b, c) for b, c in rows if c not in ("failure", "mismatch")]
        for b, _ in forward_in_rows:
            forward_in[b].append(a)

    def completed_before(node_id):
        found, queue = set(), deque(forward_in[node_id])
        seen_nodes = set()
        while queue:
            cur = queue.popleft()
            if cur in seen_nodes:
                continue
            seen_nodes.add(cur)
            if by_id[cur]["type"] == "action" and cur != node_id:
                found.add(cur)
            queue.extend(forward_in[cur])
        return found
    for i, n in by_id.items():
        if n["type"] == "action":
            required = completed_before(i) | {i}
            edges_from = [b for b, c in out[i] if c == "failure"]
        elif n["type"] == "reconcile":
            required = completed_before(i)
            edges_from = [b for b, c in out[i] if c == "mismatch"]
        else:
            continue
        if n["type"] == "reconcile" and required and not edges_from:
            errors.append(_issue("unwind_incomplete", f"'{i}' follows {', '.join(sorted(required))} but has no 'mismatch' edge: a mismatch would leave those completed writes unreversed", i, missing=sorted(required)))
        for target in edges_from:
            missing = sorted(required - _coverage([target], out, by_id))
            if missing:
                what = "failure" if n["type"] == "action" else "mismatch"
                errors.append(_issue("unwind_incomplete", f"The {what} edge of '{i}' does not unwind {', '.join(missing)}: every write completed before it needs its compensation, in reverse order", i, missing=missing))

    unguarded = _reach(triggers, out, lambda a, b, c: _grants(by_id[a], c))
    weak = _reach(triggers, out, lambda a, b, c: _grants_strongly(by_id[a], c))
    for i, n in by_id.items():
        if n["type"] == "compensation" and i in unguarded:
            errors.append(_issue("compensation_without_write", f"'{i}' is reachable without a guarded write before it (for example from a rejection): there is nothing to reverse", i))
        elif n["type"] in catalog.WRITE_TYPES and i in unguarded:
            errors.append(_issue("write_before_approval", f"'{i}' can run without an approved edge from an approval or a pass edge from a policy gate", i))
        elif n["type"] == "action" and i in weak:
            warnings.append(_issue("write_without_human_or_auto_approve", f"'{i}' is authorised by a value or criticality gate alone: add a human approval or the auto-approve gate", i))

    for comp in _sccs(list(by_id), adj):
        members = set(comp)
        if not any(b not in members for a in members for b in adj[a]):
            errors.append(_issue("cycle_without_exit", f"Nodes {', '.join(sorted(members))} form a cycle with no edge leaving it", sorted(members)[0], nodes=sorted(members)))

    reachable = _reach(triggers, out)
    for i in by_id:
        if i not in reachable and by_id[i]["type"] != "trigger":
            warnings.append(_issue("unreachable_node", f"'{i}' cannot be reached from any trigger", i))
    return {"valid": not errors, "errors": errors, "warnings": warnings}
