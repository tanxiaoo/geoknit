# geoknit: component
# name: Expression
# category: Maths
# group: Functions
# icon: lucide:variable
# description: Calculate a number from a formula over the inputs, e.g. a * 2 + b.
# tags: [formula, calculate, equation, math, evaluate]
# ports: {inputs: editable, types: [Number, Boolean]}
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Number
# requires: [numpy]

# --- settings ---
expression = "a * 2 + b"  # uses the input names; functions: sqrt, log, min, max, round, ...

# --- code ---
# The names the expression can use are the inputs, which you can add and
# rename in Settings › Inputs; they all arrive in the dict INPUTS.
import math
import numbers

import numpy as np

from geoknit.helpers import safe_eval

shown = ", ".join(f"{k} = {v}" for k, v in INPUTS.items())
try:
    result = safe_eval(expression, INPUTS)
except ZeroDivisionError:
    raise ValueError(f'division by zero in "{expression}" ({shown})') from None
except OverflowError:
    raise ValueError(f'"{expression}" is too large to compute ({shown})') from None
except ValueError as exc:
    if "domain" in str(exc) or "positive" in str(exc):  # math.log(0), math.sqrt(-1)
        raise ValueError(
            f'"{expression}" is not defined for {shown} (log of 0 or less, sqrt of a negative?)'
        ) from None
    raise
if isinstance(result, np.ndarray) and result.ndim == 0:  # where() on numbers
    result = result.item()
if isinstance(result, bool) or type(result).__name__ in ("bool_", "bool"):
    raise ValueError(
        f'"{expression}" gives True/False, not a number: use Greater Than / Equal for comparisons'
    )
if not isinstance(result, numbers.Real):
    raise ValueError(f'"{expression}" gives {type(result).__name__}, not a number')
try:
    finite = math.isfinite(result)
except OverflowError:  # a whole number beyond the range of floats
    raise ValueError(f'the result is too large: "{expression}" ({shown})') from None
if not finite:
    raise ValueError(f'"{expression}" is not a finite number ({shown})')
