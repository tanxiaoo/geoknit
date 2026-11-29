# geoknit: component
# name: Delete Columns
# category: Table
# group: Columns
# icon: tabler:column-remove
# description: Remove some columns, e.g. tmp, notes; a vector keeps its geometry.
# inputs:
#   data: {type: [Table, Vector]}
#   columns: Text
# outputs:
#   remaining: {like: data}
# tags: [drop columns, remove fields, delete fields, drop fields]
# requires: [pandas]

# --- code ---
geom_name = getattr(data, "_geometry_column_name", None)
names = []
for raw in columns.split(","):
    name = raw.strip()
    if not name or name in names:
        continue
    if name == geom_name:
        raise ValueError(f'"{name}" is the geometry column; a vector always keeps it')
    if name not in data.columns:
        available = ", ".join(str(c) for c in data.columns if c != geom_name)
        raise ValueError(f'no column "{name}" (columns: {available or "none"})')
    names.append(name)
if not names:
    raise ValueError("name at least one column to delete, e.g. tmp, notes")
remaining = data.drop(columns=names)
remaining.attrs = dict(data.attrs)
print(f"deleted {len(names)} of {len(data.columns)} columns")
