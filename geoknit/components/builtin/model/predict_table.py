# geoknit: component
# name: Predict Table
# category: Model
# group: Apply
# icon: lucide:table-properties
# description: Apply a model to the rows of a table; the result gets a prediction column.
# inputs:
#   model: Model
#   table: Table
# outputs:
#   predicted: Table
# tags: [predict, apply model, score, inference]
# requires: [numpy, pandas]

# --- code ---
# The table needs a column for each of the model's features. Rows with a
# missing feature value get an empty prediction.
import pandas as pd

missing = [f for f in model.feature_names if f not in table.columns]
if missing:
    raise ValueError(
        f"the table has no column {', '.join(missing)}, which the model needs "
        f"(it uses {', '.join(model.feature_names)})"
    )
X = table[model.feature_names]
complete = X.notna().all(axis=1).to_numpy()
predicted = table.copy()
values = [None] * len(table)
if complete.any():
    for i, v in zip(
        complete.nonzero()[0], model.estimator.predict(X[complete].to_numpy()), strict=True
    ):
        values[i] = v
column = pd.Series(values, index=table.index).infer_objects()
if model.task == "regression":
    column = column.astype("float64")
predicted["prediction"] = column
skipped = int((~complete).sum())
note = f"; {skipped} rows with missing values left empty" if skipped else ""
print(f"{model.task} of {model.target} for {int(complete.sum())} rows{note}")
