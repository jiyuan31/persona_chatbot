import { describe, expect, it } from "vitest";
import { claimAccountHint } from "@/lib/accountHint";

function memoryStorage() {
  const values = new Map<string, string>();
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
  };
}

describe("claimAccountHint", () => {
  it("is offered once per browser", () => {
    const storage = memoryStorage();
    expect(claimAccountHint(storage)).toBe(true);
    expect(claimAccountHint(storage)).toBe(false);
  });

  it("is never offered without storage, rather than after every save", () => {
    expect(claimAccountHint(null)).toBe(false);
    const blocked = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {},
    };
    expect(claimAccountHint(blocked)).toBe(false);
  });
});
