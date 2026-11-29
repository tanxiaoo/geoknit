# geoknit: component
# name: Feature Importance
# category: Model
# group: Inspect
# icon: lucide:chart-column
# description: Rank the features of a model by importance (built-in, or permutation on a table).
# inputs:
#   model: Model
#   table: Table
# outputs:
#   importance: Table
# tags: [variable importance, permutation, explain, features]
# requires: [numpy, pandas, scikit-learn]

# --- settings ---
table = None  # features and target; needed when the model has no built-in importances
method = "auto"  # options: auto | builtin | permutation
n_repeats = 10  # range: 1..1000
seed = 42

# --- code ---
# auto: the estimator's own importances when it has them (Random Forest),
# otherwise permutation importance on `table`: how much the score (R² or
# accuracy) drops when one feature's values are shuffled. Rows are sorted
# from most to least important.
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance

estimator = model.estimator
final = estimator.steps[-1][1] if hasattr(estimator, "steps") else estimator
builtin = getattr(final, "feature_importances_", None)
if method == "builtin" and builtin is None:
    raise ValueError(f"{type(final).__name__} has no built-in importances; use permutation")
if builtin is not None and method != "permutation":
    importance = pd.DataFrame(
        {"feature": model.feature_names, "importance": np.asarray(builtin, dtype="float64")}
    )
    used = f"built-in importances of {type(final).__name__}"
else:
    if table is None:
        raise ValueError(
            f"{type(final).__name__} has no built-in importances: wire a table with the "
            f"features and {model.target} for permutation importance"
        )
    needed = [*model.feature_names, model.target]
    missing = [c for c in needed if c not in table.columns]
    if missing:
        raise ValueError(f"the table has no column {', '.join(missing)}")
    data = table[needed].dropna()
    if len(data) == 0:
        raise ValueError("no complete rows in the table")
    result = permutation_importance(
        estimator,
        data[model.feature_names].to_numpy(),
        data[model.target].to_numpy(),
        n_repeats=int(n_repeats),
        random_state=int(seed),
    )
    importance = pd.DataFrame(
        {
            "feature": model.feature_names,
            "importance": result.importances_mean,
            "std": result.importances_std,
        }
    )
    used = f"permutation importance on {len(data)} rows, {int(n_repeats)} repeats"
importance = importance.sort_values("importance", ascending=False, kind="stable")
importance = importance.reset_index(drop=True)
top = importance.iloc[0]
print(f"{used}; most important: {top['feature']} ({top['importance']:.3g})")
