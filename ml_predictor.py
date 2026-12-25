"""Plan-based runtime estimates in milliseconds."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models" / "runtime_model.joblib"


def features(plan):
    stack = [(plan, 1)]
    depth = 0
    nodes = []
    while stack:
        node, level = stack.pop()
        depth = max(depth, level)
        nodes.append(node)
        stack.extend((child, level + 1) for child in node.get("Plans", []))
    types = {node["Node Type"] for node in nodes}
    # Buffer counts include descendants. Filter counts are averages per loop.
    return dict(plan_depth=depth,
                rows_removed_by_filter=sum(n.get("Rows Removed by Filter", 0) * n.get("Actual Loops", 1) for n in nodes),
                shared_hit_blocks=plan.get("Shared Hit Blocks", 0),
                shared_read_blocks=plan.get("Shared Read Blocks", 0),
                temp_read_blocks=plan.get("Temp Read Blocks", 0),
                has_hash_join=int("Hash Join" in types),
                has_nested_loop=int("Nested Loop" in types),
                has_merge_join=int("Merge Join" in types),
                has_aggregate=int(any("Aggregate" in t for t in types)),
                total_cost=plan["Total Cost"], startup_cost=plan["Startup Cost"],
                plan_rows=plan["Plan Rows"], plan_width=plan["Plan Width"],
                has_seq_scan=int("Seq Scan" in types),
                has_index_scan=int(any("Index" in t and "Scan" in t for t in types)),
                has_sort=int(any("Sort" in t for t in types)),
                has_join=int("Nested Loop" in types or any("Join" in t for t in types)),
                has_limit=int("Limit" in types), node_count=len(nodes),
                max_rows=max(n["Plan Rows"] for n in nodes),
                max_cost=max(n["Total Cost"] for n in nodes))


def read_model():
    import joblib
    if not MODEL.exists():
        raise SystemExit("Run dataset_builder.py and ml_predictor.py first.")
    return joblib.load(MODEL)


def load_predictor(bundle=None):
    names, model = bundle or read_model()

    def predict(plan):
        row = features(plan)
        # HypoPG plans have no execution counters.
        columns, estimator = names, model
        if "Shared Hit Blocks" not in plan and hasattr(model, "planner_model_"):
            columns, estimator = model.planner_model_
        return max(0.0, float(estimator.predict([[row[k] for k in columns]])[0]))
    return predict


def train():
    import csv
    import joblib
    from sklearn.base import clone
    from sklearn.inspection import permutation_importance
    import numpy as np
    from sklearn.linear_model import LinearRegression
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    from sklearn.model_selection import GroupKFold, KFold, cross_val_predict
    from sklearn.ensemble import RandomForestRegressor
    from xgboost import XGBRegressor
    with (ROOT / "data/query_metrics.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    groups = np.array([row["query_id"].split("-", 1)[0] for row in rows])
    folds = min(5, len(set(groups)))
    if folds < 2:
        raise SystemExit("At least two query templates required.")
    names = [k for k in rows[0] if k not in ("query_id", "indexed", "execution_time_ms")]
    x = np.array([[float(row[k]) for k in names] for row in rows])
    y = np.array([float(row["execution_time_ms"]) for row in rows])
    random_cv = list(KFold(folds, shuffle=True, random_state=42).split(x))
    template_cv = list(GroupKFold(folds).split(x, y, groups))
    for fit, test in template_cv:
        if set(groups[fit]).intersection(groups[test]):
            raise RuntimeError("Template leakage")
    scores = []
    results = {}
    models = [LinearRegression(),
              RandomForestRegressor(n_estimators=80, max_depth=8, random_state=42),
              XGBRegressor(n_estimators=80, max_depth=4, n_jobs=1, random_state=42)]
    for model in models:
        for label, cv in (("Random", random_cv), ("GroupKFold", template_cv)):
            pred = np.maximum(0, cross_val_predict(model, x, y, cv=cv))
            mae = mean_absolute_error(y, pred)
            rmse = mean_squared_error(y, pred) ** 0.5
            print(f"{label} {type(model).__name__} MAE={mae:.3f} ms "
                  f"RMSE={rmse:.3f} ms R2={r2_score(y, pred):.3f}")
            results.setdefault(type(model).__name__, {})[label] = {
                "mae_ms": float(mae), "rmse_ms": float(rmse), "r2": float(r2_score(y, pred))}
            if cv is template_cv:
                scores.append((mae, rmse, model))
    best = min(scores, key=lambda item: item[:2])[2]
    MODEL.parent.mkdir(exist_ok=True)
    best.fit(x, y)
    importance = permutation_importance(best, x, y, scoring="neg_mean_absolute_error",
                                        n_repeats=5, random_state=42, n_jobs=1)
    weights = importance.importances_mean
    metadata = {
        "version": "2.0", "rows": len(rows), "folds": folds,
        "best_model": type(best).__name__, "selection": "GroupKFold MAE, then RMSE",
        "scores": results,
        "feature_importance": [{"feature": names[i], "mae_increase_ms": float(weights[i])}
                               for i in np.argsort(-weights)[:5]],
    }
    counters = {"rows_removed_by_filter", "shared_hit_blocks", "shared_read_blocks", "temp_read_blocks"}
    static = [k for k in names if k not in counters]
    planner_x = x[:, [names.index(k) for k in static]]
    planner_pred = np.maximum(0, cross_val_predict(clone(best), planner_x, y, cv=template_cv))
    metadata["planner_model"] = {
        "model": type(best).__name__,
        "features": static,
        "GroupKFold": {
            "mae_ms": float(mean_absolute_error(y, planner_pred)),
            "r2": float(r2_score(y, planner_pred)),
        },
    }
    best.planner_model_ = (static, clone(best).fit(planner_x, y))
    best.metadata_ = metadata
    tmp = MODEL.with_suffix(".joblib.tmp")
    joblib.dump((names, best), tmp, compress=3)
    tmp.replace(MODEL)
    MODEL.with_suffix(".metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(type(best).__name__, MODEL)


if __name__ == "__main__":
    train()
