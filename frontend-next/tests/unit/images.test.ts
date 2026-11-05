import { describe, expect, it } from "vitest";
import { MAXIMUM_IMAGES, fitWithin, pickImages } from "@/lib/images";

const file = (name: string, type: string) => new File(["x"], name, { type });

describe("fitWithin", () => {
  it("shrinks the longest side to the limit and keeps the shape", () => {
    expect(fitWithin(4000, 3000, 2000)).toEqual({ width: 2000, height: 1500 });
    expect(fitWithin(1170, 2532, 2000)).toEqual({ width: 924, height: 2000 });
  });

  it("never enlarges a small picture", () => {
    expect(fitWithin(800, 600, 2000)).toEqual({ width: 800, height: 600 });
  });
});

describe("pickImages", () => {
  it("keeps only pictures", () => {
    const { added, skipped } = pickImages([file("a.png", "image/png"), file("notes.txt", "text/plain")], 0);
    expect(added.map((f) => f.name)).toEqual(["a.png"]);
    expect(skipped).toBe(0);
  });

  it("stops at the limit and counts what did not fit", () => {
    const four = ["1", "2", "3", "4"].map((n) => file(`${n}.jpg`, "image/jpeg"));
    expect(pickImages(four, 0)).toMatchObject({ skipped: 4 - MAXIMUM_IMAGES });
    const { added, skipped } = pickImages(four, MAXIMUM_IMAGES - 1);
    expect(added.map((f) => f.name)).toEqual(["1.jpg"]);
    expect(skipped).toBe(3);
    expect(pickImages(four, MAXIMUM_IMAGES).added).toEqual([]);
  });
});
