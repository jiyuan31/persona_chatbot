import { describe, expect, it } from "vitest";
import { packetColours } from "@/components/games/Garden";

describe("packetColours", () => {
  it("gives each seed its flower's shade", () => {
    expect(packetColours("seed:poppy")).toEqual(["#ee8a7e", "#d9574b"]);
    expect(packetColours("seed:surprise")).toEqual(["#a37ad1", "#7a4fa6"]);
    const kinds = ["sunflower", "poppy", "daisy", "rose", "bluebell", "marigold", "surprise"];
    expect(new Set(kinds.map((k) => packetColours(`seed:${k}`)[0])).size).toBe(kinds.length);
  });

  it("falls back to plain paper for a seed it does not know", () => {
    expect(packetColours("seed:cactus")).toEqual(["#e8dcc0", "#cdb98f"]);
  });
});
