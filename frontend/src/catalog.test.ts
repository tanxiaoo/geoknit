// Ribbon search (change 04, section 10): name, tab, group, description, reference and tags.

import { describe, expect, test } from "vitest";
import type { ComponentEntry } from "./apiTypes";
import { matches } from "./catalog";

const selectRows: ComponentEntry = {
  ref: "builtin/table/select_rows",
  version: "0.1.0",
  origin: "builtin",
  name: "Select Rows",
  category: "Table",
  group: "Rows",
  icon: null,
  description: "Keep the rows where an expression is true.",
  inputs: [],
  outputs: [],
  requires: [],
  tags: ["filter", "Attribute", "query"],
  settings: [],
  editable_ports: null,
};

describe("matches", () => {
  test("matches the name, tab, group, description and reference", () => {
    for (const q of ["select", "TABLE", "rows", "expression is", "table/select_"]) {
      expect(matches(selectRows, q)).toBe(true);
    }
  });

  test("matches tags, ignoring case and spaces around the query", () => {
    expect(matches(selectRows, "filter")).toBe(true);
    expect(matches(selectRows, " attribute ")).toBe(true);
    expect(matches(selectRows, "quer")).toBe(true);
    expect(matches(selectRows, "buffer")).toBe(false);
    expect(matches({ ...selectRows, tags: [] }, "filter")).toBe(false);
  });

  test("an empty query matches everything", () => {
    expect(matches(selectRows, "  ")).toBe(true);
  });
});
