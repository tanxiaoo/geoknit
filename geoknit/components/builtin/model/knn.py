# geoknit: component
# name: k-NN
# category: Model
# group: Train
# icon: tabler:chart-dots
# description: Train a k-nearest-neighbours model (regression or classification) on a table.
# inputs:
#   table: Table
#   target: Text
#   k: Number
# outputs:
#   model: Model
# tags: [knn, nearest neighbours, nearest neighbors, instance based]
# requires: [scikit-learn]

# --- settings ---
k = 5  # range: 1..1000
task = "regression"  # options: regression | classification
weights = "uniform"  # options: uniform | distance
standardize = True  # options: True | False
features = "auto"  # "auto" (the band columns), or column names such as A00,A01

# --- code ---
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from geoknit.core.types import ModelBundle
from geoknit.helpers.model import choose_features, training_data

feature_names = choose_features(table, target, features)
X, y = training_data(table, target, feature_names)
n_neighbors = int(k)
if n_neighbors < 1:
    raise ValueError("k must be at least 1")
if n_neighbors > len(y):
    raise ValueError(f"k = {n_neighbors} but the table has only {len(y)} complete rows")
Neighbours = KNeighborsRegressor if task == "regression" else KNeighborsClassifier
params = {"n_neighbors": n_neighbors, "weights": weights}
estimator = Neighbours(**params)
if standardize:
    estimator = make_pipeline(StandardScaler(), estimator)
estimator.fit(X, y)
model = ModelBundle(
    estimator=estimator,
    task=task,
    target=target,
    feature_names=feature_names,
    info={"n_samples": int(len(y)), "parameters": {**params, "standardize": standardize}},
)
print(f"trained on {len(y)} rows × {len(feature_names)} features, k = {n_neighbors}")
