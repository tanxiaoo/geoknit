# geoknit: component
# name: Rename Columns
# category: Table
# group: Columns
# icon: lucide:replace
# description: Give columns new names, e.g. old=new, IMD_mean=IMD.
# inputs:
#   data: {type: [Table, Vector]}
#   mapping: Text
# outputs:
#   renamed: {like: data}
# tags: [rename fields, alias, column names, header]
# requires: [pandas]

# --- code ---
# Columns not named keep their names. The geometry column cannot be renamed,
# and two columns cannot end up with the same name.
from geoknit.helpers import parse_mapping

geom_name = getattr(data, "_geometry_column_name", None)
names = parse_mapping(mapping)
if not names:
    raise ValueError('give at least one rename, e.g. "old=new"')
available = ", ".join(str(c) for c in data.columns if c != geom_name) or "none"
for old, new in names.items():
    if old == geom_name:
        raise ValueError(f'"{old}" is the geometry column; it cannot be renamed')
    if old not in data.columns:
        raise ValueError(f'no column "{old}" (columns: {available})')
    if not new:
        raise ValueError(f'"{old}=" needs a new name after the =')
after = [names.get(str(c), c) for c in data.columns]
clashes = sorted({str(c) for c in after if after.count(c) > 1})
if clashes:
    raise ValueError(f'two columns would be called "{clashes[0]}": choose another name')
renamed = data.rename(columns=names)
renamed.attrs = dict(data.attrs)
print(f"renamed {len(names)} columns")
