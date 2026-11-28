# geoknit: component
# name: Add Row
# category: Table
# group: Rows
# icon: tabler:row-insert-bottom
# description: Append one row, given as name=value; name=value, to a table or vector layer.
# inputs:
#   data: {type: [Table, Vector]}
#   values: Text
#   geometry: Vector
# outputs:
#   added: {like: data}
# tags: [append, insert, new row, record, feature]
# requires: [pandas, geopandas]

# --- settings ---
geometry = None  # a Vector: its first feature is the new row's geometry (needed for a Vector)

# --- code ---
# Each value is converted to the type of its column: a whole number for an
# integer column, a number for a float column, true/false for a boolean one.
# Columns not named get a missing value; an empty value is missing too.
import geopandas as gpd
import pandas as pd

from geoknit.helpers import parse_mapping

is_vector = isinstance(data, gpd.GeoDataFrame)
geom_name = data.geometry.name if is_vector else None
given = parse_mapping(values, separator=";")
for name in given:
    if name == geom_name:
        raise ValueError(f'"{name}" is the geometry: wire a Vector into geometry instead')
    if name not in data.columns:
        columns = ", ".join(str(c) for c in data.columns if c != geom_name)
        raise ValueError(f'no column "{name}" (columns: {columns or "none"})')


def convert(column: str, text: str) -> object:
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    elif text == "":
        return None
    dtype = data[column].dtype
    try:
        if pd.api.types.is_bool_dtype(dtype):
            words = {"true": True, "1": True, "false": False, "0": False}
            return words[text.lower()]
        if pd.api.types.is_integer_dtype(dtype):
            return int(text)
        if pd.api.types.is_float_dtype(dtype):
            return float(text)
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return pd.Timestamp(text)
    except (KeyError, ValueError):
        kind = "true/false" if pd.api.types.is_bool_dtype(dtype) else str(dtype)
        raise ValueError(f'"{column}": "{text}" does not fit the column ({kind})') from None
    return text


row = {}
for column in data.columns:
    if column == geom_name:
        continue
    value = convert(column, given[column]) if column in given else None
    dtype = data[column].dtype
    if value is None:
        numeric = pd.api.types.is_numeric_dtype(dtype) and not pd.api.types.is_bool_dtype(dtype)
        row[column] = pd.Series(
            [float("nan")] if numeric else [None], dtype=None if numeric else object
        )
    else:
        try:
            row[column] = pd.Series([value], dtype=dtype)
        except (TypeError, ValueError):
            row[column] = pd.Series([value])

if is_vector:
    if geometry is None:
        raise ValueError("a Vector needs a geometry: wire a Vector (e.g. a Point) into geometry")
    if len(geometry) == 0:
        raise ValueError("the geometry input has no features")
    source = geometry
    if data.crs is not None and source.crs is not None and source.crs != data.crs:
        print(f"geometry reprojected from {source.crs.to_string()} to {data.crs.to_string()}")
        source = source.to_crs(data.crs)
    if len(source) > 1:
        print(f"geometry has {len(source)} features: using the first")
    new = gpd.GeoDataFrame(
        {**row, geom_name: gpd.GeoSeries([source.geometry.iloc[0]])},
        geometry=geom_name,
        crs=data.crs,
    )
elif geometry is not None:
    raise ValueError("geometry is only for a Vector; this is a Table")
else:
    new = pd.DataFrame(row)
new = new[list(data.columns)]
added = pd.concat([data, new], ignore_index=True) if len(data) else new
if is_vector and not isinstance(added, gpd.GeoDataFrame):
    added = gpd.GeoDataFrame(added, geometry=geom_name, crs=data.crs)
added.attrs = dict(data.attrs)
print(f"{len(added)} rows")
