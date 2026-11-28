# geoknit: component
# name: List Item
# category: Sets
# group: List
# icon: tabler:list-search
# description: Pick one element of a list by its position (0 is the first, -1 the last).
# tags: [index, pick, get, element, select]
# inputs:
#   items: {type: Any, access: list}
#   index: Number
# outputs:
#   item: {like: items}

# --- settings ---
index = 0
wrap = False  # True: an index past the end starts again from the beginning

# --- code ---
n = len(items)
if n == 0:
    raise ValueError("the list is empty: there is no item to pick")
if index != int(index):
    raise ValueError(f"index must be a whole number, not {index}")
i = int(index)
if wrap:
    i %= n
elif not -n <= i < n:
    raise ValueError(
        f"index {i} is out of range for a list of {n} "
        f"(0..{n - 1}, or -{n}..-1 from the end; or set wrap=True)"
    )
item = items[i]
