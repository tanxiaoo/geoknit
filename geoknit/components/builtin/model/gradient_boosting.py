# geoknit: component
# name: Gradient Boosting
# category: Model
# group: Train
# icon: lucide:chart-no-axes-column
# description: Train gradient boosted trees (regression or classification) on a table.
# inputs:
#   table: Table
#   target: Text
#   n_iter: Number
#   learning_rate: Number
#   seed: Number
# outputs:
#   model: Model
# tags: [gbm, boosting, xgboost, lightgbm, boosted trees]
# requires: [scikit-learn]

# --- settings ---
n_iter = 100  # range: 1..10000
learning_rate = 0.1  # range: 0.001..1
seed = 42
task = "regression"  # options: regression | classification
max_depth = None  # None or 0 = no limit (the number of leaves is still limited)
features = "auto"  # "auto" (the band columns), or column names such as A00,A01

# --- code ---
# scikit-learn's HistGradientBoostingRegressor / Classifier. Early stopping is
# off, so n_iter iterations are always run and the same seed gives the same model.
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

from geoknit.core.types import ModelBundle
from geoknit.helpers.model import choose_features, training_data

feature_names = choose_features(table, target, features)
X, y = training_data(table, target, feature_names)
if float(learning_rate) <= 0:
    raise ValueError("learning_rate must be greater than 0")
if int(n_iter) < 1:
    raise ValueError("n_iter must be at least 1")
Boosting = HistGradientBoostingRegressor if task == "regression" else HistGradientBoostingClassifier
params = {
    "max_iter": int(n_iter),
    "learning_rate": float(learning_rate),
    "max_depth": int(max_depth) if max_depth else None,
    "early_stopping": False,
    "random_state": int(seed),
}
estimator = Boosting(**params).fit(X, y)
model = ModelBundle(
    estimator=estimator,
    task=task,
    target=target,
    feature_names=feature_names,
    info={"n_samples": int(len(y)), "parameters": params},
)
print(f"trained {estimator.n_iter_} iterations on {len(y)} rows × {len(feature_names)} features")
