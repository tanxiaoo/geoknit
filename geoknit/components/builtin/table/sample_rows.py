# geoknit: component
# name: Sample Rows
# category: Table
# group: Rows
# icon: lucide:dice-5
# description: Keep n rows picked at random (or a fraction), the same ones for the same seed.
# inputs:
#   data: {type: [Table, Vector]}
#   n: Number
#   seed: Number
# outputs:
#   sampled: {like: data}
# tags: [random, subset, sample, pick, thin, random selection]
# requires: [numpy]

# --- settings ---
n = 100
seed = 42
fraction = None  # e.g. 0.1 keeps 10 % of the rows (rounded) instead of n

# --- code ---
# Rows are picked without repeats and keep their order in data.
import math

import numpy as np

total = len(data)
if fraction is not None:
    if not 0 < fraction <= 1:
        raise ValueError(f"fraction must be more than 0 and at most 1, not {fraction}")
    count = int(round(fraction * total))
else:
    if not math.isfinite(n) or n != int(n) or n < 0:
        raise ValueError(f"n must be a whole number, 0 or more, not {n}")
    count = int(n)
    if count > total:
        raise ValueError(f"cannot pick {count} rows from {total}: lower n, or use fraction instead")
if not math.isfinite(seed) or seed != int(seed):
    raise ValueError(f"seed must be a whole number, not {seed}")
rng = np.random.default_rng(int(seed))
picked = np.sort(rng.choice(total, size=count, replace=False))
sampled = data.iloc[picked].reset_index(drop=True)
sampled.attrs = dict(data.attrs)
print(f"sampled {len(sampled)} of {total} rows")
