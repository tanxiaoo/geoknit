# geoknit: component
# name: Group & Summarize
# category: Table
# group: Combine
# icon: lucide:group
# description: One row per group of the by columns, with summaries such as IMD=mean, n=count.
# inputs:
#   data: {type: [Table, Vector]}
#   by: Text
#   summary: Text
# outputs:
#   table: Table
# tags: [group by, aggregate, summarize, summarise, statistics, pivot, dissolve attributes]
# requires: [pandas]

# --- settings ---
by = ""  # group columns, e.g. "cls" or "cls, zone"; empty summarizes the whole table in one row
summary = "n=count"

# --- code ---
# summary items, separated by commas:
#   IMD=mean          the mean of column IMD, in a column called IMD
#   IMD_max=max(IMD)  the largest IMD, in a column called IMD_max
#   n=count           the number of rows in each group (also n=count())
#   n_ok=count(IMD)   the number of rows where IMD is not missing
# Functions: count sum mean median min max std (std is the sample standard
# deviation). Missing values are skipped; a missing group value is a group.
import re

import pandas as pd

from geoknit.helpers import parse_mapping

FUNCTIONS = ("count", "sum", "mean", "median", "min", "max", "std")
NUMERIC = ("sum", "mean", "median", "std")
geom_name = getattr(data, "_geometry_column_name", None)
available = ", ".join(str(c) for c in data.columns if c != geom_name) or "none"


def column_of(name: str, item: str) -> str:
    if name == geom_name:
        raise ValueError(f'"{item}": the geometry column cannot be summarized')
    if name not in data.columns:
        raise ValueError(f'"{item}": no column "{name}" (columns: {available})')
    return name


keys = []
for raw in by.split(","):
    name = raw.strip()
    if name and name not in keys:
        if name == geom_name:
            raise ValueError(f'cannot group by the geometry column "{name}"')
        if name not in data.columns:
            raise ValueError(f'no column "{name}" to group by (columns: {available})')
        keys.append(name)

items = []
for out, spec in parse_mapping(summary).items():
    item = f"{out}={spec}"
    match = re.fullmatch(r"(\w+)\s*(?:\(\s*(.*?)\s*\))?", spec)
    func = match.group(1) if match else spec
    if func not in FUNCTIONS:
        raise ValueError(f'"{item}": "{func}" is not a summary (use {", ".join(FUNCTIONS)})')
    column = match.group(2) or None  # count() is count: the number of rows
    if column is None and func != "count":
        column = out  # IMD=mean: the column IMD
    if column is not None:
        column = column_of(column, item)
        if func in NUMERIC and not pd.api.types.is_numeric_dtype(data[column]):
            raise ValueError(f'"{item}": column "{column}" is not numeric, so it has no {func}')
    if out in keys:
        raise ValueError(f'"{item}": "{out}" is a group column; name the summary differently')
    items.append((out, func, column))
if not items:
    raise ValueError('give at least one summary, e.g. "IMD=mean, n=count"')

frame = pd.DataFrame(data.drop(columns=geom_name) if geom_name else data)
if keys:
    groups = frame.groupby(keys, sort=True, dropna=False)
    columns = {}
    for out, func, column in items:
        columns[out] = groups.size() if column is None else groups[column].agg(func)
    table = pd.DataFrame(columns).reset_index()
else:
    row = {}
    for out, func, column in items:
        row[out] = len(frame) if column is None else frame[column].agg(func)
    table = pd.DataFrame([row])
print(f"{len(table)} groups from {len(frame)} rows")
