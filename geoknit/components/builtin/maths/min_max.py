# geoknit: component
# name: Min / Max
# category: Maths
# group: Functions
# icon: tabler:math-max-min
# description: The smallest and the largest of a list of numbers.
# tags: [minimum, maximum, range, smallest, largest, extremes]
# inputs:
#   values: {type: Number, access: list}
# outputs:
#   min: Number
#   max: Number

# --- code ---
import builtins
import math

if not values:
    raise ValueError("the list is empty: there is no smallest or largest number")
if any(math.isnan(v) for v in values):
    raise ValueError("the list has NaN (not a number) in it: cannot tell the smallest or largest")
# builtins.min / builtins.max: the outputs are called min and max too
min = builtins.min(values)
max = builtins.max(values)
