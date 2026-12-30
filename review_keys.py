"""Review hints only. Never synthesize SQL or pass these to an executor."""
from sqlglot import exp
from query_scope import Unresolved, bind, resolve, scalar


def inspect_predicate(tree,tables,path):
    source = tree.args.get("from_")
    where = tree.args.get("where")
    if not source or not where or tree.args.get("joins") or tree.args.get("with_"):
        return ()
    ref = source.this
    if not isinstance(ref,exp.Table) or ref.args.get("pivots"):
        return ()
    node = where.this.unnest()
    try:
        alias, binding = bind(ref,tables,path,{},None)
        aliases = {alias:binding}
        if isinstance(node,exp.Or):
            fields = []
            for arm in node.flatten():
                test = arm.unnest()
                if not isinstance(test,exp.EQ) or not scalar(test.right):
                    return ()
                fields.append(resolve(test.left,aliases)[1][-1])
            fields = tuple(dict.fromkeys(fields))
            if 2<=len(fields)<=8:
                return (("bitmap_or",*binding[0],fields),)
        if isinstance(node,exp.EQ) and scalar(node.right) and isinstance(node.left,(exp.Lower,exp.Upper)):
            field = resolve(node.left.this,aliases)[1][-1]
            table = tables[binding[0]]
            types = table.get("types",())
            if len(types)==len(table["columns"]) and types[table["columns"].index(field)]=="text":
                return ((node.left.key,*binding[0],(field,)),)
    except Unresolved:
        return ()
    return ()
