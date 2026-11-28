# geoknit: component
# name: Split Text
# category: Sets
# group: Text
# icon: lucide:square-split-horizontal
# description: Cut a text into a list of parts at each separator, e.g. "a, b, c" → a, b, c.
# tags: [split, tokenize, explode, separate, string, csv]
# inputs:
#   text: Text
# outputs:
#   parts: {type: Text, access: list}

# --- settings ---
separator = ","  # an empty separator splits at any run of spaces, tabs or line breaks
strip = True  # True removes the spaces around each part

# --- code ---
# Empty parts are kept ("a,,b" gives three parts), so positions stay stable;
# an empty text gives an empty list.
if text == "":
    parts = []
elif separator == "":
    parts = text.split()
else:
    parts = text.split(separator)
if strip:
    parts = [p.strip() for p in parts]
print(f"{len(parts)} parts")
