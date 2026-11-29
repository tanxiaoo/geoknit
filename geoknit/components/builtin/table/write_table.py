# geoknit: component
# name: Write Table
# category: Table
# group: Files
# icon: tabler:table-export
# description: Save a table; the extension picks the format (.csv .tsv .parquet).
# inputs:
#   table: {type: [Table, Vector]}
#   path: {type: Text, file: write}
# outputs:
#   file: Text
# tags: [csv, tsv, parquet, save, export, spreadsheet]
# requires: [pandas, geopandas, pyarrow]

# --- code ---
# A Vector written to CSV/TSV keeps its attributes and adds its geometry as
# WKT text in a column named geometry; to .parquet it is written as GeoParquet.
from pathlib import Path

import geopandas as gpd
import pandas as pd

separators = {".csv": ",", ".tsv": "\t"}
target = Path(path)
suffix = target.suffix.lower()
if suffix != ".parquet" and suffix not in separators:
    raise ValueError(f'cannot tell the format from "{target.name}"; use .csv, .tsv or .parquet')
target.parent.mkdir(parents=True, exist_ok=True)
if suffix == ".parquet":
    table.to_parquet(target, index=False)
else:
    frame = table
    if isinstance(table, gpd.GeoDataFrame):
        frame = pd.DataFrame(table.drop(columns=table.geometry.name))
        if "geometry" in frame.columns:
            raise ValueError('an attribute is named "geometry": rename it to write WKT geometry')
        frame["geometry"] = table.geometry.to_wkt()
    frame.to_csv(target, sep=separators[suffix], index=False)
file = str(path)
print(f"wrote {len(table)} rows to {target.name}")
