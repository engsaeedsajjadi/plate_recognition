import { describe, expect, it } from "vitest";

import { dictionaries } from "@/lib/i18n";

function keys(value: unknown, prefix = ""): string[] {
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => keys(v, `${prefix}${k}.`));
  }
  return [prefix];
}

describe("i18n dictionaries", () => {
  it("Persian and English define exactly the same keys", () => {
    expect(keys(dictionaries.en).sort()).toEqual(keys(dictionaries.fa).sort());
  });

  it("has no empty strings", () => {
    for (const dict of Object.values(dictionaries)) {
      const empty = keys(dict).filter((path) => {
        const value = path.split(".").filter(Boolean).reduce<unknown>((o, k) => (o as Record<string, unknown>)[k], dict);
        return typeof value === "string" && value.trim() === "";
      });
      expect(empty).toEqual([]);
    }
  });
});
