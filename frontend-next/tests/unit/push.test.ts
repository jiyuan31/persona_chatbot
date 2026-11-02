import { afterEach, describe, expect, it } from "vitest";
import { applicationServerKey, pushSupported } from "@/lib/push";

describe("applicationServerKey", () => {
  it("decodes an unpadded base64url VAPID key", () => {
    // 0xfb 0xff 0xbf needs both "-" and "_" in base64url.
    expect(Array.from(applicationServerKey("-_-_"))).toEqual([0xfb, 0xff, 0xbf]);
    expect(Array.from(applicationServerKey("AQID"))).toEqual([1, 2, 3]);
    expect(Array.from(applicationServerKey("AQ"))).toEqual([1]);
  });
  it("gives the 65-byte uncompressed point a browser expects", () => {
    const key = "B" + "A".repeat(86);
    expect(applicationServerKey(key).length).toBe(65);
  });
});

describe("pushSupported", () => {
  const secure = Object.getOwnPropertyDescriptor(window, "isSecureContext");
  afterEach(() => {
    if (secure) Object.defineProperty(window, "isSecureContext", secure);
  });

  it("is false over plain http on a LAN address (not a secure context)", () => {
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    expect(pushSupported()).toBe(false);
  });
});
