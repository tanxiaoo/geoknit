# geoknit: component
# name: Join
# category: Table
# group: Combine
# icon: lucide:merge
# description: Add the columns of another table by matching a key, e.g. id or left_id=right_id.
# inputs:
#   data: {type: [Table, Vector]}
#   other: Table
#   "on": Text  # quoted: YAML reads a bare on as true
# outputs:
#   joined: {like: data}
# tags: [join attributes, table join, merge, lookup, attribute join]
# requires: [pandas]

# --- settings ---
how = "left"  # options: left | inner

# --- code ---
# left keeps every row of data (unmatched ones get missing values); inner
# keeps only the matched rows. A column of other whose name data already has
# gets the suffix _other.
if how not in ("left", "inner"):
    raise ValueError(f'how must be left or inner, not "{how}"')
left_key, sep, right_key = on.partition("=")
left_key = left_key.strip()
right_key = right_key.strip() if sep else left_key
if not left_key or not right_key:
    raise ValueError('on must be a column name, e.g. "id", or "left_id=right_id"')
for frame, key, label in ((data, left_key, "data"), (other, right_key, "other")):
    if key not in frame.columns:
        available = ", ".join(str(c) for c in frame.columns)
        raise ValueError(f'{label} has no column "{key}" (columns: {available or "none"})')
if other[right_key].duplicated().any():
    print(f'other repeats some values of "{right_key}": those rows of data are repeated')
flag = "__geoknit_join__"
joined = data.merge(
    other,
    how=how,
    left_on=left_key,
    right_on=right_key,
    suffixes=("", "_other"),
    indicator=flag,
)
matched = int((joined[flag] == "both").sum())
joined = joined.drop(columns=flag).reset_index(drop=True)
joined.attrs = dict(data.attrs)
print(f"{matched} of {len(joined)} rows matched")
