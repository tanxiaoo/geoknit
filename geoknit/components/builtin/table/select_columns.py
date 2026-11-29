# geoknit: component
# name: Select Columns
# category: Table
# group: Columns
# icon: lucide:columns-3
# description: Keep some columns, in the order given, e.g. IMD, cls; a vector keeps its geometry.
# inputs:
#   data: {type: [Table, Vector]}
#   columns: Text
# outputs:
#   selected: {like: data}
# tags: [fields, keep columns, subset, attributes]
# requires: [pandas]

# --- code ---
geom_name = getattr(data, "_geometry_column_name", None)
names = []
for raw in columns.split(","):
    name = raw.strip()
    if not name or name in names:
        continue
    if name not in data.columns:
        available = ", ".join(str(c) for c in data.columns if c != geom_name)
        raise ValueError(f'no column "{name}" (columns: {available or "none"})')
    names.append(name)
if not [n for n in names if n != geom_name]:
    raise ValueError("name at least one column to keep, e.g. IMD, cls")
if geom_name is not None and geom_name not in names:
    names.append(geom_name)  # a Vector always keeps its geometry
selected = data[names]
selected.attrs = dict(data.attrs)
print(f"{len([n for n in names if n != geom_name])} of {len(data.columns)} columns kept")
