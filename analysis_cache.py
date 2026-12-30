"""Bounded offline decisions. No SQL, AST, parameters, timings or DB handles retained."""
from collections import OrderedDict
from hashlib import sha256
import re
from threading import Lock
from sqlglot import Dialect

MAX_ENTRIES = 1024
_cache = OrderedDict()
_lock = Lock()


def clear_analysis_cache():
    with _lock:
        _cache.clear()


def context(tables, path):
    # Physical names depend on the visible key set, column order and search path.
    # Index presence and workload counts are applied after lookup on every call.
    columns = [(k, tuple(t["columns"]), tuple(t.get("types", ()))) for k,t in tables.items()]
    return sha256(repr((tuple(path),columns)).encode()).digest()


def lookup(scope, text, compute):
    if len(text)>4096:
        return compute()
    key = scope, sha256(text.encode()).digest()
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    result = compute()
    if result and len(result[1])<=64:
        with _lock:
            _cache[key] = result
            if len(_cache)>MAX_ENTRIES:
                _cache.popitem(last=False)
    return result


# A projection of bare ASCII identifiers has no indexable predicate. Recognize
# only this complete grammar. Every other token requires the PostgreSQL parser.
_ID = r"[a-z_][a-z0-9_]*"
_FLAT = re.compile(
    rf"\s*select\s+({_ID}(?:\s*,\s*{_ID})*)\s+from\s+({_ID})\.({_ID})"
    r"(?:\s+limit\s+(\$?[0-9]+))?\s*;?\s*", re.ASCII|re.IGNORECASE)
_RESERVED = Dialect.get_or_raise("postgres").tokenizer_class.KEYWORDS


def flat_projection(text,tables):
    match = _FLAT.fullmatch(text)
    if not match:
        return None
    fields,schema,table,limit = match.groups()
    key = schema.lower(),table.lower()
    if key not in tables:
        return None
    columns = [c.strip().lower() for c in fields.split(",")]
    names = set(columns)
    if not names.issubset(tables[key]["columns"]) or any(
            n.upper() in _RESERVED for n in names.union(key)):
        return None
    canonical = 'SELECT "'+'", "'.join(columns)+f'" FROM "{key[0]}"."{key[1]}"'
    if limit:
        canonical += ' LIMIT %s'
    return sha256(canonical.encode()).hexdigest(), (), "no_predicate", ()
