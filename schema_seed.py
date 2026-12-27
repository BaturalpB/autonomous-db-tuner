"""Compatibility exports for callers predating the 3.9 package split."""
from demo.schema import DDL
from demo.seed import seed
from workloads.basic import WORKLOAD, run_workload

__all__ = ["DDL", "seed", "WORKLOAD", "run_workload"]
