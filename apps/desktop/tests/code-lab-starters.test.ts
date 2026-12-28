import { describe, expect, it } from "vitest";
import { freeCodeStarter } from "@/utils/codeStarters";

describe("free code starters", () => {
  it.each([
    ["python", "print(\"Hello, world!\")"],
    ["c", "#include <stdio.h>"],
    ["cpp", "#include <iostream>"],
  ])("provides a runnable %s starter", (language, marker) => {
    const source = freeCodeStarter(language);
    expect(source).toContain(marker);
    expect(source).toContain("Hello, world!");
  });

  it("falls back to Python for an unknown language", () => {
    expect(freeCodeStarter("unknown")).toContain("print(\"Hello, world!\")");
  });
});
