import { describe, expect, it } from "vitest";
import { withArticle } from "@/components/StickerAlbums";

describe("withArticle", () => {
  it("reads naturally mid-sentence: 'You earned a new winter sticker: …'", () => {
    expect(withArticle("Potato with an autumn leaf")).toBe("a potato with an autumn leaf");
    expect(withArticle("Umbrella with a spring flower")).toBe("an umbrella with a spring flower");
    expect(withArticle("Cat in a scarf")).toBe("a cat in a scarf");
  });

  it("keeps the capital of a proper name", () => {
    expect(withArticle("Christmas cake")).toBe("a Christmas cake");
  });
});
