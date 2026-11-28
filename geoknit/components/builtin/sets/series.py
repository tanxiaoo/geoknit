# geoknit: component
# name: Series
# category: Sets
# group: List
# icon: lucide:list-ordered
# description: A list of evenly spaced numbers (start, start + step, …), count of them.
# tags: [range, sequence, numbers, arithmetic]
# inputs:
#   start: Number
#   step: Number
#   count: Number
# outputs:
#   values: {type: Number, access: list}

# --- settings ---
start = 0
step = 1
count = 10  # range: 0..100000

# --- code ---
import math

if not math.isfinite(count) or count != int(count) or count < 0:
    raise ValueError(f"count must be a whole number, 0 or more, not {count}")
if count > 100_000:
    raise ValueError(f"count can be at most 100000, not {int(count)}")
if not (math.isfinite(start) and math.isfinite(step)):
    raise ValueError(f"start and step must be finite numbers (start = {start}, step = {step})")
values = [start + i * step for i in range(int(count))]
