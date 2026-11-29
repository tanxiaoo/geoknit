# geoknit: component
# name: Remap
# category: Maths
# group: Functions
# icon: lucide:scaling
# description: Map a number from one range to another, e.g. 0.5 in 0..1 → 50 in 0..100.
# tags: [rescale, normalize, normalise, scale, interpolate, stretch, range]
# inputs:
#   x: Number
#   from_min: Number
#   from_max: Number
#   to_min: Number
#   to_max: Number
# outputs:
#   result: Number

# --- settings ---
x = 0
from_min = 0
from_max = 1
to_min = 0
to_max = 100
clamp = False  # True keeps the result inside to_min..to_max when x is outside from_min..from_max

# --- code ---
# Linear: from_min gives to_min and from_max gives to_max; either range may
# run downwards (from_max < from_min reverses the mapping).
import math

shown = f"x = {x}, from {from_min}..{from_max} to {to_min}..{to_max}"
for value in (x, from_min, from_max, to_min, to_max):
    try:
        finite = math.isfinite(value)
    except OverflowError:  # a whole number beyond the range of floats
        raise ValueError(f"an input is too large ({shown})") from None
    if not finite:
        raise ValueError(f"all inputs must be finite numbers ({shown})")
if from_min == from_max:
    raise ValueError(f"from_min and from_max are both {from_min}: the range has no width")
t = (x - from_min) / (from_max - from_min)
if clamp:
    t = min(1.0, max(0.0, t))
result = to_min + t * (to_max - to_min)
if not math.isfinite(result):
    raise ValueError(f"the result is not a finite number ({shown})")
