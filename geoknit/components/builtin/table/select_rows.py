# geoknit: component
# name: Select Rows
# category: Table
# group: Rows
# icon: gis:search-attribtues
# description: Keep the rows where an expression is true, e.g. cls == 3 and IMD > 50.
# inputs:
#   data: {type: [Table, Vector]}
#   where: Text
# outputs:
#   selected: {like: data}
# tags: [select, filter, attribute, query, where, select by attribute]
# requires: [numpy, pandas]

# --- settings ---
invert = False  # True keeps the rows where the expression is false

# --- code ---
# Columns are used by name; a name with spaces goes in backticks
# (`land cover` == 2). Missing values never match a comparison.
import numpy as np
import pandas as pd

from geoknit.helpers import table_eval

result = table_eval(where, data)
if isinstance(result, bool | np.bool_):
    mask = np.full(len(data), bool(result))
elif isinstance(result, pd.Series) and pd.api.types.is_bool_dtype(result.dtype):
    mask = result.fillna(False).to_numpy(dtype=bool)
else:
    raise ValueError(
        f'"{where}" must be true or false for each row, e.g. IMD > 50 (use == to compare)'
    )
if invert:
    mask = ~mask
selected = data[mask].reset_index(drop=True)
selected.attrs = dict(data.attrs)
print(f"kept {len(selected)} of {len(data)} rows")
