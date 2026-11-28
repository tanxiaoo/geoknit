# geoknit: component
# name: Sort Rows
# category: Table
# group: Rows
# icon: lucide:arrow-up-narrow-wide
# description: Sort rows by one or more columns, e.g. IMD, -area (a minus sorts descending).
# inputs:
#   data: {type: [Table, Vector]}
#   by: Text
# outputs:
#   sorted: {like: data}
# tags: [order, order by, rank]
# requires: [pandas]

# --- code ---
# Equal values keep their order (a stable sort); missing values go last.
geom_name = getattr(data, "_geometry_column_name", None)
columns, ascending = [], []
for raw in by.split(","):
    item = raw.strip()
    if not item:
        continue
    descending = item.startswith("-") and item not in data.columns
    column = item[1:].strip() if descending else item
    if column == geom_name:
        raise ValueError(f'cannot sort by the geometry column "{column}"')
    if column not in data.columns:
        available = ", ".join(str(c) for c in data.columns if c != geom_name)
        raise ValueError(f'no column "{column}" (columns: {available or "none"})')
    columns.append(column)
    ascending.append(not descending)
if not columns:
    raise ValueError("name at least one column to sort by, e.g. IMD, -area")
sorted = data.sort_values(columns, ascending=ascending, kind="stable", na_position="last")
sorted = sorted.reset_index(drop=True)
sorted.attrs = dict(data.attrs)
order = ", ".join(f"{c} {'↑' if a else '↓'}" for c, a in zip(columns, ascending, strict=True))
print(f"sorted {len(sorted)} rows by {order}")
