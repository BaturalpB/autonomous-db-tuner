"""Conservative PostgreSQL name resolution for offline B-tree advice."""
from collections import defaultdict
from functools import cache
from sqlglot import exp


def name(identifier):
    return identifier.name if identifier.args.get("quoted") else identifier.name.lower()


class Unresolved(ValueError):
    pass


def physical_table(ref, tables, path):
    if ref.catalog or not isinstance(ref.this, exp.Identifier):
        raise Unresolved("unsupported")
    table = name(ref.this)
    if ref.db:
        key = name(ref.args["db"]), table
    elif path:
        key = next(((s, table) for s in path if (s, table) in tables), None)
    else:
        count = sum(k[1] == table for k in tables)
        raise Unresolved("ambiguous_table" if count > 1 else "unqualified_table")
    if key not in tables:
        raise Unresolved("unknown_table")
    return key


def rename(mapping, alias):
    if not mapping:
        raise Unresolved("unsupported_projection")
    renamed = [name(c) for c in alias.args.get("columns") or []] if alias else []
    visible = renamed + list(mapping)[len(renamed):]
    if len(set(visible)) != len(mapping) or len(visible) != len(mapping):
        raise Unresolved("ambiguous_alias")
    return dict(zip(visible, mapping.values(), strict=True))


def bind(ref, tables, path, ctes, visit):
    alias = ref.args.get("alias")
    if ref.args.get("joins"):
        raise Unresolved("unsupported")
    if isinstance(ref, exp.Subquery):
        if not alias:
            raise Unresolved("ambiguous_alias")
        key, mapping = visit(ref.this, ctes)
    elif isinstance(ref, exp.Table) and isinstance(ref.this, exp.Identifier):
        if not ref.db and name(ref.this) in ctes:
            key, mapping = ctes[name(ref.this)]()
        else:
            key = physical_table(ref, tables, path)
            mapping = {col: col for col in tables[key]["columns"]}
    else:
        raise Unresolved("unsupported")
    return name(alias.this) if alias else name(ref.this), (key, rename(mapping,alias))


def resolve(col, aliases):
    if not isinstance(col, exp.Column) or col.is_star or col.catalog:
        raise Unresolved("unsupported")
    field = name(col.this)
    if col.table:
        alias = name(col.args["table"])
    else:
        matches = [a for a, (_, m) in aliases.items() if field in m]
        if len(matches) > 1:
            raise Unresolved("ambiguous_column")
        alias = matches[0] if matches else None
    if alias not in aliases:
        raise Unresolved("unknown_column")
    key, mapping = aliases[alias]
    if field not in mapping or (col.db and name(col.args["db"]) != key[0]):
        raise Unresolved("unknown_column")
    return alias, (*key, mapping[field])


def projection(tree, aliases):
    # Only direct columns from one source can be pushed through a derived table.
    if len(aliases) != 1 or any(tree.args.get(k) for k in
                                ("limit", "offset", "group", "distinct", "having")):
        return None, None
    key, mapping = next(iter(aliases.values()))
    if len(tree.expressions) == 1:
        star = tree.expressions[0]
        if isinstance(star,exp.Star) or (isinstance(star,exp.Column) and star.is_star
                                         and name(star.args["table"]) in aliases):
            if isinstance(star,exp.Column) and star.db and name(star.args["db"])!=key[0]:
                raise Unresolved("unknown_table")
            return key,mapping
    out = {}
    for item in tree.expressions:
        node = item.this if isinstance(item, exp.Alias) else item
        if not isinstance(node, exp.Column) or node.is_star:
            return None, None
        field = name(item.args["alias"]) if item.alias else name(node.this)
        if field in out:
            return None, None
        out[field] = resolve(node, aliases)[1][-1]
    return key, out


SCALARS = (exp.Literal, exp.Parameter, exp.Placeholder, exp.Boolean)


def scalar(node):
    return isinstance(node, SCALARS) or (isinstance(node,exp.Neg)
        and isinstance(node.this,exp.Literal) and not node.this.is_string)


def simple(node, aliases):
    if node.args.get("negate"):
        raise Unresolved("negated_predicate")
    if isinstance(node,exp.Is) and isinstance(node.expression,exp.Null):
        return [(*resolve(node.this,aliases),"eq")]
    if isinstance(node, exp.Or):
        arms = [simple(arm.unnest(), aliases) for arm in node.flatten()]
        if not all(a == arms[0] and len(a) == 1 and a[0][2] == "eq" for a in arms):
            raise Unresolved("unsupported")
        return arms[0]
    if isinstance(node, exp.Between):
        if all(scalar(node.args[k]) for k in ("low", "high")):
            return [(*resolve(node.this, aliases), "range")]
    if isinstance(node, exp.In) and node.expressions and all(
            scalar(x) for x in node.expressions):
        return [(*resolve(node.this, aliases), "eq")]
    if not isinstance(node, (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
        raise Unresolved("unsupported")
    kind = "eq" if isinstance(node, exp.EQ) else "range"
    refs = []
    for side in (node.left, node.right):
        if isinstance(side, exp.Column):
            refs.append((*resolve(side, aliases), kind))
        elif not scalar(side):
            raise Unresolved("unsupported")
    if not refs:
        raise Unresolved("unsupported")
    if len(refs) == 2 and refs[0][0] == refs[1][0]:
        raise Unresolved("same_relation")
    return refs


def analyze(tree, tables, path=()):
    """Return unique physical index keys and an optional abstention reason."""
    candidates, issues = set(), []
    visited = set()

    def visit(query, inherited):
        if not isinstance(query, exp.Select) or id(query) in visited:
            raise Unresolved("unsupported")
        visited.add(id(query))
        ctes = dict(inherited)
        clause = query.args.get("with_")
        if clause:
            if clause.args.get("recursive"):
                raise Unresolved("unsupported")
            local = set()
            for cte in clause.expressions:
                alias = cte.args["alias"]
                if name(alias.this) in local:
                    raise Unresolved("ambiguous_alias")
                local.add(name(alias.this))
                @cache
                def cte_source(body=cte.this,scope=ctes.copy(),label=alias,
                               materialized=cte.args.get("materialized")):
                    if materialized:
                        raise Unresolved("materialized_cte")
                    key,mapping = visit(body,scope)
                    return key,rename(mapping,label)
                ctes[name(alias.this)] = cte_source
        aliases = {}
        source = query.args.get("from_")
        joins = query.args.get("joins") or []
        for ref in ([source.this] if source else []) + [j.this for j in joins]:
            alias, binding = bind(ref, tables, path, ctes, visit)
            if alias in aliases:
                raise Unresolved("ambiguous_alias")
            aliases[alias] = binding
        groups = defaultdict(lambda: defaultdict(list))

        def record(alias, physical, kind):
            schema, table, col = physical
            cols = groups[(alias, schema, table)][kind]
            if col not in cols:
                cols.append(col)

        pending = [j.args["on"] for j in joins if j.args.get("on")]
        # WHERE equalities keep precedence. For pure multi-column joins the
        # lexical order of visible names breaks ties independently on each side.
        join_keys = defaultdict(set)
        if any(j.args.get("method") for j in joins):
            raise Unresolved("natural_join")
        if any(j.args.get("using") for j in joins):
            if len(joins)!=1:
                raise Unresolved("ambiguous_using")
            for field in joins[0].args["using"]:
                for alias,(key,mapping) in aliases.items():
                    if name(field) not in mapping:
                        raise Unresolved("unknown_column")
                    record(alias,(*key,mapping[name(field)]),"eq")
        if query.args.get("where"):
            pending.append(query.args["where"].this)
        while pending:
            node = pending.pop().unnest()
            if isinstance(node, exp.And):
                pending.extend([node.right, node.left])
                continue
            try:
                refs = simple(node, aliases)
                if len(refs)==2 and refs[0][2]=="eq" and node.find_ancestor(exp.Join):
                    for alias,physical,_ in refs:
                        join_keys[alias].add(physical[-1])
                else:
                    for ref in refs:
                        record(*ref)
            except Unresolved as exc:
                if isinstance(node,exp.Or) or str(exc) in {"ambiguous_column","unknown_column"}:
                    raise
                issues.append(str(exc))
        for alias,fields in join_keys.items():
            key, mapping = aliases[alias]
            for visible in sorted(mapping):
                column = mapping[visible]
                if column in fields:
                    record(alias,(*key,column),"eq")
        for kind in ("group", "order"):
            if not query.args.get(kind):
                continue
            columns = query.args[kind].expressions
            if kind == "order" and len({x.args.get("desc") or False for x in columns}) > 1:
                issues.append("unsupported_order")
                continue
            for item in columns:
                col = item.this if isinstance(item, exp.Ordered) else item
                try:
                    if isinstance(col,exp.Column) and not col.table:
                        outputs = [p.this for p in query.expressions
                                   if p.alias and name(p.args["alias"])==name(col.this)]
                        # PostgreSQL ORDER BY gives the output name precedence.
                        # GROUP BY prefers input fields in the same situation.
                        if kind=="order" and outputs:
                            if len(outputs)!=1 or any(
                                    isinstance(p,exp.Column) and name(p.this)==name(col.this)
                                    for p in query.expressions):
                                raise Unresolved("ambiguous_column")
                            col = outputs[0]
                    if isinstance(item,exp.Ordered) and bool(item.args.get("desc"))!=bool(
                            item.args.get("nulls_first")):
                        raise Unresolved("unsupported_order")
                    record(*resolve(col, aliases), kind)
                except Unresolved as exc:
                    if str(exc) in {"ambiguous_column","unknown_column"}:
                        raise
                    for parts in groups.values():
                        parts[kind].clear()
                    issues.append(str(exc))
                    break
        if query.args.get("having"):
            issues.append("unsupported")
        for (_, schema, table), parts in groups.items():
            equal = parts["eq"]
            for col in equal + parts["range"]:
                candidates.add((schema, table, (col,)))
            # Bound the search: equality prefix, then one range or ordered suffix.
            for suffix in ([], parts["range"][:1], parts["group"], parts["order"]):
                cols = tuple(dict.fromkeys(equal + suffix))[:3]
                if cols:
                    candidates.add((schema, table, cols))
        return projection(query, aliases) if query is not tree else (None, None)

    try:
        visit(tree, {})
        for sub in tree.find_all(exp.Select):
            if id(sub) not in visited and not sub.find_ancestor(exp.CTE):
                parent = sub.find_ancestor(exp.Select)
                if parent and parent.args.get("with_"):
                    raise Unresolved("unsupported")
                visit(sub, {})
                issues.append("unsupported")
    except Unresolved as exc:
        return set(), str(exc)
    if issues:
        return candidates, "partial" if candidates else issues[0]
    return candidates, None if candidates else "no_predicate"
