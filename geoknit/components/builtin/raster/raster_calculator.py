# geoknit: component
# name: Raster Calculator
# category: Raster
# group: Calculate
# icon: lucide:calculator
# description: Calculate a raster from a formula over bands and numbers, e.g. NDVI or a threshold.
# tags: [band math, ndvi, map algebra, expression, formula, index]
# ports: {inputs: editable, types: [Raster, Number]}
# inputs:
#   a: Raster
# outputs:
#   result: Raster
# requires: [numpy, rioxarray, xarray]

# --- settings ---
expression = "a"  # a = band 1 of a 1-band raster; a[2], a[-1] (the last) or a["B8"] picks a band
dtype = "float32"  # options: float32 | float64 | int16 | int32 | uint8 | uint16
nodata = -9999  # given to pixels that are nodata in any band used (and to NaN results)

# --- code ---
# The names the expression can use are the inputs, which you can add and
# rename in Settings › Inputs (Raster or Number); they all arrive in the dict
# INPUTS. Everything stays lazy: the result is computed window by window when
# it is written or shown.
import ast
import numbers

import numpy as np
import xarray as xr

from geoknit.helpers import (
    EXPR_MAX_LENGTH,
    band_indices,
    check_same_grid,
    nodata_value,
    raster_band_names,
    safe_eval,
)

rasters = {k: v for k, v in INPUTS.items() if isinstance(v, xr.DataArray)}
for k, v in INPUTS.items():
    if k not in rasters and (not isinstance(v, numbers.Real) or isinstance(v, bool)):
        raise ValueError(f'input "{k}" must be a Raster or a Number, not {type(v).__name__}')
if not rasters:
    raise ValueError("add a Raster input: the result needs at least one raster")
check_same_grid(
    {f'input "{k}"': v for k, v in rasters.items()},
    hint="put the rasters on one grid with Align Raster first",
)
ref = next(iter(rasters.values()))
out_dtype = np.dtype(dtype)
if np.issubdtype(out_dtype, np.integer):
    if nodata is None:
        raise ValueError(f"{dtype} has no NaN: set a nodata value")
    info = np.iinfo(out_dtype)
    if not (info.min <= nodata <= info.max) or nodata != int(nodata):
        raise ValueError(f"nodata {nodata} does not fit {dtype} ({info.min} to {info.max})")

used: dict[tuple[str, int], xr.DataArray] = {}
"""(input, 0-based band) → the band as a 2-D array, for every band the expression uses."""


def band(name: str, index: int) -> xr.DataArray:
    if (name, index) not in used:
        r = rasters[name]
        b = r.isel(band=index) if "band" in r.dims else r
        b = b.drop_vars("band", errors="ignore").assign_coords(x=ref["x"], y=ref["y"])
        used[(name, index)] = b
    return used[(name, index)]


# Rewrite raster subscripts (a[2], a["B8"]) into names of single bands, so the
# expression sees each band as a 2-D array and safe_eval does the rest.
source = expression.strip()
names: dict[str, object] = {k: v for k, v in INPUTS.items() if k not in rasters}
names.update(rasters)
placeholders: dict[str, str] = {}
try:
    tree = ast.parse(source, mode="eval") if len(source) <= EXPR_MAX_LENGTH else None
except (SyntaxError, RecursionError, MemoryError):
    tree = None  # safe_eval reports it
if tree is not None:
    raw = source.encode("utf-8")
    starts = [0]
    for line in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def offset(line: int, col: int) -> int:
        return starts[line - 1] + col

    spans: list[tuple[int, int, str]] = []
    in_subscript: set[int] = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)):
            continue
        name = node.value.id
        key = node.slice
        negative = (
            isinstance(key, ast.UnaryOp)
            and isinstance(key.op, ast.USub)
            and isinstance(key.operand, ast.Constant)
        )
        if negative:
            key = key.operand
        if name not in rasters or not isinstance(key, ast.Constant):
            continue
        if isinstance(key.value, bool) or not isinstance(key.value, int | str):
            continue
        if negative and not isinstance(key.value, int):
            continue
        in_subscript.add(id(node.value))
        count = len(raster_band_names(rasters[name]))
        if negative and not 1 <= key.value <= count:
            raise ValueError(
                f'input "{name}": {name}[-{key.value}] needs at least {key.value} bands '
                f"(it has {count})"
            )
        try:
            if negative:
                index = count - key.value  # a[-1] is the last band
            else:
                index = band_indices(rasters[name], [key.value])[0]
        except ValueError as exc:
            raise ValueError(f'input "{name}": {exc}') from None
        start = offset(node.lineno, node.col_offset)
        end = offset(node.end_lineno, node.end_col_offset)
        label = f"_{name}_band{index + 1}_"
        while label.encode() in raw:
            label = "_" + label
        placeholders[label] = raw[start:end].decode("utf-8")
        names[label] = band(name, index)
        spans.append((start, end, label))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in rasters and id(node) not in in_subscript:
            r = rasters[node.id]
            bands = raster_band_names(r)
            if len(bands) > 1:
                raise ValueError(
                    f'input "{node.id}" has {len(bands)} bands ({", ".join(bands)}): '
                    f'pick one with {node.id}[1] or {node.id}["{bands[0]}"]'
                )
            names[node.id] = band(node.id, 0)
    for start, end, label in sorted(spans, reverse=True):
        raw = raw[:start] + label.encode() + raw[end:]
    source = raw.decode("utf-8")


def restore(message: str) -> str:
    for label, text in placeholders.items():
        message = message.replace(label, text)
    return message


try:
    value = safe_eval(source, names)
except ZeroDivisionError:
    raise ValueError(f'division by zero in "{expression}"') from None
except (TypeError, ValueError) as exc:
    raise ValueError(restore(str(exc))) from None
if not isinstance(value, xr.DataArray):
    raise ValueError(f'"{expression}" gives one value, not a raster: use a raster input in it')
if set(value.dims) != {"y", "x"}:
    raise ValueError(f'"{expression}" does not give one band (dimensions {", ".join(value.dims)})')

# A pixel that is nodata in any band used, or that comes out NaN, gets `nodata`.
bad = None
for (name, _), b in used.items():
    invalid = np.isnan(b) if np.issubdtype(b.dtype, np.floating) else xr.zeros_like(b, bool)
    nd = nodata_value(rasters[name])
    if nd is not None and not (isinstance(nd, float) and np.isnan(nd)):
        invalid = invalid | (b == nd)
    bad = invalid if bad is None else bad | invalid
if np.issubdtype(value.dtype, np.floating):
    bad = bad | ~np.isfinite(value)
value = value.astype("float64") if value.dtype == bool else value
fill = np.nan if nodata is None else nodata
value = value.where(~bad, fill).astype(out_dtype)

result = value.expand_dims(band=[1]).transpose("band", "y", "x")
result = result.rio.write_crs(ref.rio.crs)
if nodata is not None:
    result = result.rio.write_nodata(nodata)
result.attrs["long_name"] = ("result",)
shown = [f'{n}["{raster_band_names(rasters[n])[i]}"]' for n, i in used]
print(f"{dtype}, nodata {nodata}; bands used: " + ", ".join(shown))
