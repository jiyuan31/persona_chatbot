import { afterEach, describe, expect, it } from "vitest";
import { applicationServerKey, notificationRefusedMessage, pushSupported } from "@/lib/push";

const CHROME =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36";
const EDGE = `${CHROME} Edg/142.0.0.0`;
const FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0";
const MAC_SAFARI =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Safari/605.1.15";
const IPHONE =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Mobile/15E148 Safari/604.1";

describe("notificationRefusedMessage", () => {
  it("says where to unblock the site when the browser has blocked it", () => {
    for (const ua of [CHROME, EDGE, FIREFOX]) {
      const text = notificationRefusedMessage("denied", ua);
      expect(text).toMatch(/^Notifications are blocked for PersonaBot/);
      expect(text).toContain("icon just left of the web address");
      expect(text).toContain("set Notifications to Allow");
    }
  });
  it("gives Safari's own settings path", () => {
    expect(notificationRefusedMessage("denied", MAC_SAFARI)).toContain("Safari menu, choose Settings, then Websites");
  });
  it("sends an iPhone to the device's Settings", () => {
    const text = notificationRefusedMessage("denied", IPHONE);
    expect(text).toContain("device's Settings, tap Notifications");
    expect(text).not.toContain("web address");
  });
  it("points to the address-bar bell when the request was closed or kept quiet", () => {
    const text = notificationRefusedMessage("default", CHROME);
    expect(text).toMatch(/^Your browser did not turn notifications on/);
    expect(text).toContain("small bell");
    expect(text).not.toContain("blocked");
  });
  it("leaves out the bell where the browser has none", () => {
    expect(notificationRefusedMessage("default", MAC_SAFARI)).not.toContain("bell");
  });
  it("always says reminders still show in the app", () => {
    for (const permission of ["denied", "default"] as const) {
      for (const ua of [CHROME, MAC_SAFARI, IPHONE]) {
        expect(notificationRefusedMessage(permission, ua)).toMatch(/Reminders still show here in the app\.$/);
      }
    }
  });
});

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
