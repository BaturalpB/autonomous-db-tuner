"""Versioned review of matched, committed mixed loads. No executor."""
from hashlib import sha256
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

OPS = ("insert", "update", "delete")
VERSION = "mixed-43.1"


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False, frozen=True)


class Limits(Contract):
    wal_per_write: PositiveFloat
    wal_per_second: PositiveFloat
    write_p95_ms: PositiveFloat
    index_bytes: PositiveInt
    min_tps: PositiveFloat
    write_weight: float = Field(default=.25, ge=0, le=1)
    wal_weight: float = Field(default=.25, ge=0, le=1)
    storage_weight: float = Field(default=.25, ge=0, le=1)

    def key(self):
        return VERSION + "/" + sha256(self.model_dump_json().encode()).hexdigest()


class Window(Contract):
    workload: str = Field(min_length=1)
    committed: bool
    reads: PositiveInt
    writes: PositiveInt
    read_total_ms: PositiveFloat
    elapsed_s: PositiveFloat
    wal_bytes: PositiveInt
    index_bytes: int = Field(ge=0)
    write_p95_ms: PositiveFloat
    counts: tuple[PositiveInt, PositiveInt, PositiveInt]
    tails: tuple[PositiveFloat, PositiveFloat, PositiveFloat]

    def metrics(self):
        if sum(self.counts) != self.writes:
            raise ValueError("Inconsistent counts")
        values = dict(wal_per_write=self.wal_bytes/self.writes,
                      wal_per_second=self.wal_bytes/self.elapsed_s,
                      tps=(self.reads+self.writes)/self.elapsed_s,
                      write_p95_ms=self.write_p95_ms, index_bytes=self.index_bytes)
        if not all(map(isfinite, values.values())):
            raise ValueError("Invalid rates")
        return values


def measurement(row):
    return Window(workload=row["workload"], committed=row["committed"], reads=row["read_ms"]["n"],
                  writes=row["write_ms"]["n"], read_total_ms=row["read_total_ms"],
                  elapsed_s=row["elapsed_s"], wal_bytes=row["wal_bytes"], index_bytes=row["index_bytes"],
                  write_p95_ms=row["write_ms"]["p95"],
                  counts=tuple(row[k+"_ms"]["n"] for k in OPS),
                  tails=tuple(row[k+"_ms"]["p95"] for k in OPS))


def assess(before: Window, after: Window, limits: Limits):
    if not all(isinstance(w, Window) for w in (before,after)) or not isinstance(limits, Limits):
        raise ValueError("Missing window or budget")
    a, b = before.metrics(), after.metrics()
    if (not before.committed or not after.committed or before.index_bytes or not after.index_bytes
            or (before.workload,before.reads,before.counts) != (after.workload,after.reads,after.counts)):
        raise ValueError("Require committed matched pair with one new index")
    reasons = [k for k in ("wal_per_write","wal_per_second","write_p95_ms","index_bytes")
               if b[k] > getattr(limits,k)]
    if b["tps"] < max(a["tps"],limits.min_tps):
        reasons.append("tps")
    if after.write_p95_ms > before.write_p95_ms*1.1:
        reasons.append("write_regression")
    for op,n,x,y in zip(OPS,before.counts,before.tails,after.tails,strict=True):
        if n<20:
            reasons.append("small_sample_"+op)
        elif y>x*1.1:
            reasons.append("regression_"+op)
    gain = 1-after.read_total_ms/before.read_total_ms
    if gain<=0:
        reasons.append("no_read_gain")
    parts = dict(read_gain=gain,
                 write=limits.write_weight*max(0,after.write_p95_ms/before.write_p95_ms-1),
                 wal=limits.wal_weight*max(b["wal_per_write"]/limits.wal_per_write,
                                           b["wal_per_second"]/limits.wal_per_second),
                 storage=limits.storage_weight*b["index_bytes"]/limits.index_bytes)
    if not all(map(isfinite,parts.values())):
        raise ValueError("Invalid reward")
    net = gain - parts["write"] - parts["wal"] - parts["storage"]
    if net<=0:
        reasons.append("nonpositive_reward")
    return dict(version=limits.key(), before=a, after=b, parts=parts, reasons=reasons,
                reward=-1.0 if reasons else net, applied=False,
                decision="abstain" if reasons else "manual_review")
