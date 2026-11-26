import { describe, expect, it } from "vitest";
import { effectParts, gameFolder } from "@/components/PlantPicture";

const BASE = "/media/games/my-garden/";

describe("effectParts", () => {
  it("brings in the tool for each kind of care", () => {
    expect(effectParts("water", undefined, BASE)[0]).toMatchObject({ className: "can", picture: `${BASE}actions/water.svg` });
    expect(effectParts("feed", undefined, BASE)[0]).toMatchObject({ className: "bag", picture: `${BASE}effects/food-bag.svg` });
    expect(effectParts("wipe", undefined, BASE)[0]).toMatchObject({ className: "glove", picture: `${BASE}effects/glove-cloth.svg` });
    expect(effectParts("loosen", undefined, BASE)[0]).toMatchObject({ className: "fork", picture: `${BASE}effects/glove-fork.svg` });
  });

  it("colours a bloom's petals as its flower", () => {
    const petals = effectParts("bloom", "#d63c3c", BASE).filter((p) => p.className === "petal");
    expect(petals).toHaveLength(12);
    expect(petals.every((p) => p.style?.["--c"] === "#d63c3c")).toBe(true);
  });

  it("starts the ladybird's heart where it is", () => {
    expect(effectParts("friend", "climb", BASE)[0].style).toMatchObject({ "--x": "47%", "--y": "52%" });
    expect(effectParts("friend", "walk", BASE)[0].style).toMatchObject({ "--x": "64%" });
  });

  it("plays nothing it does not know", () => {
    expect(effectParts("fireworks", undefined, BASE)).toEqual([]);
  });
});

describe("gameFolder", () => {
  it("finds the game's folder from the plant drawn on its own, in plain/", () => {
    expect(gameFolder("http://localhost:8000/media/games/my-garden/plain/flower-rose.svg")).toBe(
      "http://localhost:8000/media/games/my-garden/",
    );
    expect(gameFolder("/media/games/my-garden/stage-1.svg")).toBe("/media/games/my-garden/");
  });
});
