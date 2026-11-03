import { describe, expect, it } from "vitest";
import { labelBoldHeadings } from "@/lib/replyText";
import { plainText } from "@/lib/speech";

describe("labelBoldHeadings", () => {
  it("adds a colon to a bold heading with its text on the next line", () => {
    expect(labelBoldHeadings("**Shorter walks**\nYou might reduce your walking time.")).toBe(
      "**Shorter walks:**\nYou might reduce your walking time.",
    );
    expect(labelBoldHeadings("Options.\n\n**Neck tilts**\nTilt gently.\n\n**Shoulder rolls**  \nRoll slowly.")).toBe(
      "Options.\n\n**Neck tilts:**\nTilt gently.\n\n**Shoulder rolls:**  \nRoll slowly.",
    );
    expect(labelBoldHeadings("__Take medication__\nEvery day at 14:00")).toBe("__Take medication:__\nEvery day at 14:00");
  });

  it("leaves a heading that already ends in punctuation", () => {
    expect(labelBoldHeadings("**Tips:**\nDrink water.")).toBe("**Tips:**\nDrink water.");
    expect(labelBoldHeadings("**Feeling tired?**\nRest a little.")).toBe("**Feeling tired?**\nRest a little.");
    expect(labelBoldHeadings("**小贴士：**\n多喝水。")).toBe("**小贴士：**\n多喝水。");
  });

  it("leaves a heading that is its own paragraph or comes before a list", () => {
    expect(labelBoldHeadings("**Tips**\n\nDrink water.")).toBe("**Tips**\n\nDrink water.");
    expect(labelBoldHeadings("**Tips**\n- Drink water\n- Rest")).toBe("**Tips**\n- Drink water\n- Rest");
    expect(labelBoldHeadings("**Tips**\n1. Drink water")).toBe("**Tips**\n1. Drink water");
    expect(labelBoldHeadings("**Tips**")).toBe("**Tips**");
  });

  it("leaves bold words inside a sentence", () => {
    expect(labelBoldHeadings("Call **911** now.\nThen wait.")).toBe("Call **911** now.\nThen wait.");
    expect(labelBoldHeadings("- **Walk**\n  slowly")).toBe("- **Walk**\n  slowly");
  });

  it("gives read-aloud text the same pause", () => {
    expect(plainText("**Softer surfaces**\nTry a grassy path.")).toBe("Softer surfaces:\nTry a grassy path.");
  });
});
