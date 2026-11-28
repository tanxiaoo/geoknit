# geoknit: component
# name: Add Column
# category: Table
# group: Columns
# icon: tabler:column-insert-right
# description: Add a column computed from the others, e.g. density = pop / area.
# inputs:
#   data: {type: [Table, Vector]}
#   name: Text
#   expression: Text
# outputs:
#   added: {like: data}
# tags: [field calculator, calculate, compute, new field, attribute]
# requires: [pandas]

# --- settings ---
replace = False  # True overwrites a column that already has this name

# --- code ---
# The expression uses columns by name (backticks for names with spaces) and
# the functions of Maths › Expression, e.g. where(IMD > 50, 1, 0).
from geoknit.helpers import table_eval

column = name.strip()
geom_name = getattr(data, "_geometry_column_name", None)
if not column:
    raise ValueError("the new column needs a name")
if column == geom_name:
    raise ValueError(f'"{column}" is the geometry column; choose another name')
if column in data.columns and not replace:
    raise ValueError(f'a column "{column}" already exists: set replace=True to overwrite it')
value = table_eval(expression, data)
added = data.copy()
added[column] = value
added.attrs = dict(data.attrs)
print(f'{"replaced" if column in data.columns else "added"} column "{column}"')
