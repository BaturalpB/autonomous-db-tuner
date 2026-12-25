"""Compare JSON plans without executing submitted SQL."""
from math import isfinite

from simulator import gain


def root(value):
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if isinstance(value, dict):
        node = value.get("Plan", value)
        if isinstance(node, dict):
            return node
    raise ValueError("Invalid EXPLAIN JSON")


def summary(node):
    if not isinstance(node, dict):
        raise ValueError("Expected plan node")
    name, cost = node.get("Node Type"), node.get("Total Cost")
    if (not isinstance(name, str) or not name or type(cost) not in (int, float)
            or not 0 <= cost <= 1e100 or 0 < cost < 1e-100 or not isfinite(cost)
            or not isinstance(node.get("Plans", []), list)):
        raise ValueError("Expected Node Type, Total Cost and optional Plans array")
    return dict(node_type=name, cost=cost, relation=node.get("Relation Name"),
                index=node.get("Index Name"), scan_type=name if "Scan" in name else None)


def plan_diff(before, after):
    count = 0

    def visit(left, right, depth):
        nonlocal count
        count += 1
        if count > 2000 or depth > 64:
            raise ValueError("Plan too large")
        a = summary(left) if left is not None else None
        b = summary(right) if right is not None else None
        paired = a is not None and b is not None
        children = []
        old = left.get("Plans", []) if a else []
        new = right.get("Plans", []) if b else []
        if any(not isinstance(n, dict) for n in old + new):
            raise ValueError("Invalid child")
        # Match repeated relations in occurrence order, then pair remaining slots.
        available = set(range(len(new)))
        matches = {}
        by_relation = {}
        for i in reversed(range(len(new))):
            rel = new[i].get("Relation Name")
            if isinstance(rel, str):
                by_relation.setdefault(rel, []).append(i)
        for i, child in enumerate(old):
            rel = child.get("Relation Name")
            if isinstance(rel, str) and by_relation.get(rel):
                matches[i] = by_relation[rel].pop()
                available.remove(matches[i])
        remaining = iter(sorted(available))
        for i, child in enumerate(old):
            j = matches[i] if i in matches else next(remaining, None)
            children.append(visit(child, new[j] if j is not None else None, depth+1))
        children.extend(visit(None, new[j], depth+1) for j in remaining)
        return dict(before=a, after=b, children=children,
                    status="added" if not a else "removed" if not b else "changed" if a != b else "same",
                    node_type_changed=paired and a["node_type"] != b["node_type"],
                    scan_changed=paired and a["scan_type"] != b["scan_type"],
                    cost_drop=round(a["cost"]-b["cost"], 6) if paired else None,
                    cost_drop_pct=round(gain(a["cost"], b["cost"]), 2)
                    if paired and a["cost"] else None)

    return visit(root(before), root(after), 0)
