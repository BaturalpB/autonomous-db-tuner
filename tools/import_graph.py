"""Static project imports. Run from the repository root with Python 3.11."""
import ast
import json
from pathlib import Path


def cycles(graph):
    def reachable(start):
        found, stack = set(), [start]
        while stack:
            for target in graph[stack.pop()] - found:
                found.add(target)
                stack.append(target)
        return found

    reach = {name: reachable(name) for name in graph}
    return sorted({tuple(sorted(b for b in reach[a] if a in reach[b]))
                   for a in graph if a in reach[a]})


def audit(root):
    files = {}
    for path in sorted(root.rglob("*.py")):
        parts = path.relative_to(root).with_suffix("").parts
        if any(p.startswith((".", "test_")) or p in {"tests", "tools", "venv"} for p in parts):
            continue
        name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        if name:
            files[name] = path
    direct, all_edges = ({name: set() for name in files} for _ in range(2))
    for name, path in files.items():
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = node.module or ""
                if node.level:
                    package = name.split(".")
                    if path.stem != "__init__":
                        package.pop()
                    prefix = ".".join(package[:len(package)-node.level+1] + ([prefix] if prefix else []))
                targets = [f"{prefix}.{a.name}" if f"{prefix}.{a.name}" in files else prefix
                           for a in node.names]
            else:
                continue
            for target in targets:
                if target in files:
                    all_edges[name].add(target)
                    if node in tree.body:
                        direct[name].add(target)
    return dict(modules=len(files), edges=sum(map(len, all_edges.values())),
                top_level_cycles=cycles(direct), cycles=cycles(all_edges),
                imports={n: dict(top=sorted(direct[n]), nested_only=sorted(v-direct[n]),
                                 fan_in=sum(n in deps for deps in all_edges.values()), fan_out=len(v))
                         for n, v in all_edges.items()})


if __name__ == "__main__":
    print(json.dumps(audit(Path.cwd()), indent=2))
