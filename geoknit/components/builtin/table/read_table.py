# geoknit: component
# name: Read Table
# category: Table
# group: Files
# icon: tabler:table-import
# description: Read a table from a CSV or TSV file (separator detected) or a Parquet file.
# inputs:
#   path: Text
# outputs:
#   table: Table
# tags: [csv, tsv, parquet, open, import, spreadsheet]
# requires: [pandas, pyarrow]

# --- code ---
# The separator of a CSV/TSV file is guessed from its first lines (comma,
# semicolon, tab or |). A GeoParquet file is read as a plain table, its
# geometry as WKB bytes: use Vector › Read Vector to get the geometry.
import csv
from pathlib import Path

import pandas as pd

source = Path(path)
suffix = source.suffix.lower()
if suffix not in (".csv", ".tsv", ".parquet"):
    raise ValueError(f'cannot read "{source.name}": use a .csv, .tsv or .parquet file')
if not source.is_file():
    raise ValueError(f'no file "{path}"')
if suffix == ".parquet":
    table = pd.read_parquet(source)
    print(f"{len(table)} rows × {len(table.columns)} columns")
else:
    with source.open(newline="", encoding="utf-8-sig") as f:
        sample = f.read(64 * 1024)
    if len(sample) == 64 * 1024 and "\n" in sample:
        sample = sample[: sample.rindex("\n")]  # whole lines only
    try:
        sep = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        sep = "\t" if suffix == ".tsv" else ","
    table = pd.read_csv(source, sep=sep, encoding="utf-8-sig")
    shown = {"\t": "tab", ",": "comma", ";": "semicolon", "|": "|"}[sep]
    print(f"{len(table)} rows × {len(table.columns)} columns (separator: {shown})")
