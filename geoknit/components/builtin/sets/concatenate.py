# geoknit: component
# name: Concatenate
# category: Sets
# group: Text
# icon: lucide:whole-word
# description: Join a list of texts into one, with a separator between them.
# tags: [join, join text, combine text, string, glue]
# inputs:
#   parts: {type: Text, access: list}
# outputs:
#   text: Text

# --- settings ---
separator = ""  # put between the parts, e.g. ", " or "_"

# --- code ---
text = str(separator).join(parts)
