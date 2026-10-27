import { describe, expect, it } from "vitest";
import { placeMismatchMessage } from "@/components/PlaceConfirm";
import { ApiError } from "@/lib/api";

describe("placeMismatchMessage", () => {
  it("returns the backend's message for a country and city that disagree", () => {
    const err = new ApiError(409, "PLACE_MISMATCH", "You chose United States, but “Kuala Lumpur” sounds like it is in Malaysia.");
    expect(placeMismatchMessage(err)).toContain("Kuala Lumpur");
  });

  it("ignores every other error", () => {
    expect(placeMismatchMessage(new ApiError(409, "OTHER", "x"))).toBeNull();
    expect(placeMismatchMessage(new ApiError(422, "INVALID_PROFILE", "x"))).toBeNull();
    expect(placeMismatchMessage(new Error("network"))).toBeNull();
  });
});
