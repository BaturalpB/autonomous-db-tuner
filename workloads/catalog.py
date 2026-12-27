"""Stable query labels, independent of database setup and analysis."""
from .basic import WORKLOAD as BASIC
from .complex import WORKLOAD as COMPLEX

if BASIC.keys() & COMPLEX.keys():
    raise ValueError("Duplicate workload labels")

QUERIES = {**BASIC, **COMPLEX}
