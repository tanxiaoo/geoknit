# geoknit: component
# name: Delete Rows
# category: Table
# group: Rows
# icon: tabler:row-remove
# description: Remove rows by position, e.g. 0, 3, 5-9 (counted from 0; -1 is the last).
# inputs:
#   data: {type: [Table, Vector]}
#   rows: Text
# outputs:
#   remaining: {like: data}
# tags: [remove, drop, delete features, record]
# requires: [numpy, pandas]

# --- code ---
import numpy as np

from geoknit.helpers import parse_positions

positions = parse_positions(rows, len(data))
keep = np.ones(len(data), dtype=bool)
keep[positions] = False
remaining = data[keep].reset_index(drop=True)
remaining.attrs = dict(data.attrs)
print(f"deleted {len(positions)} of {len(data)} rows, {len(remaining)} remain")
