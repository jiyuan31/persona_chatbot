import { describe, expect, it } from "vitest";
import { backendPath } from "@/lib/server/proxyPath";

// Segments as Next.js passes them: each one already decoded.
const path = (url: string) => url.split("/");

describe("backendPath", () => {
  it("forwards allow-listed paths unchanged", () => {
    expect(backendPath(path("games"))).toBe("games");
    expect(backendPath(path("games/collection"))).toBe("games/collection");
    expect(backendPath(path("users/me/feedback"))).toBe("users/me/feedback");
    expect(backendPath(["conversations", "3f2b6c1e-8a4d-4f7e-9c21-5d0e7a9b1c42", "messages"])).toBe(
      "conversations/3f2b6c1e-8a4d-4f7e-9c21-5d0e7a9b1c42/messages",
    );
  });

  it("refuses paths that are not on the list", () => {
    expect(backendPath(path("health/database"))).toBeNull();
    expect(backendPath(path("auth/guest"))).toBeNull();
  });

  it("refuses a path that would resolve outside the list", () => {
    // /api/games/..%2fhealth/database: reached the backend's /health/database.
    expect(backendPath(["games", "../health", "database"])).toBeNull();
    expect(backendPath(["games", "..", "health", "database"])).toBeNull();
    expect(backendPath(["games", ".", "collection"])).toBeNull();
    expect(backendPath(["games", "..\\auth", "guest"])).toBeNull();
    // Double encoding: "%2e%2e" left after decoding, which fetch reads as "..".
    expect(backendPath(["games", "%2e%2e", "health", "database"])).toBeNull();
    expect(backendPath(["games", "", "collection"])).toBeNull();
  });
});
