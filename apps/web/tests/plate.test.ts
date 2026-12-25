import { describe, expect, it } from "vitest";

import { plateSegments } from "@/lib/plate";

describe("plateSegments", () => {
  it("splits a civilian plate into its four fields", () => {
    expect(plateSegments("12ب34567")).toEqual(["12", "ب", "345", "67"]);
  });

  it("splits the display form with Persian digits", () => {
    expect(plateSegments("۱۲ ب ۳۴۵ - ۶۷")).toEqual(["۱۲", "ب", "۳۴۵", "۶۷"]);
    expect(plateSegments("۱۲۳ - ۴۵۶۷۸")).toEqual(["۱۲۳", "۴۵۶۷۸"]);
  });

  it("keeps other formats as digit and letter runs", () => {
    expect(plateSegments("12الف345")).toEqual(["12", "الف", "345"]);
    expect(plateSegments("")).toEqual([]);
  });
});
