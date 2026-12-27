"""Validated application inputs shared by both adapters."""
from pydantic import BaseModel, ConfigDict, Field

MAX_BUDGET = 2**40


class Options(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, hide_input_in_errors=True)


class AnalysisOptions(Options):
    verify: bool = False
    full: bool = False
    predict: bool = False

    @classmethod
    def from_args(cls, args):
        if isinstance(args, cls):
            return args
        return cls(verify=args.verify, full=args.full, predict=args.predict)


class CycleOptions(Options):
    verify: bool
    budget_bytes: int = Field(default=5 * 1024**2, ge=0, le=MAX_BUDGET)
    config_trials: int = Field(default=3, ge=1, le=15)
