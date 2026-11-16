import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
const logout = vi.fn(async () => {
  calls.push("logout");
});
const deletePushSubscription = vi.fn(async (endpoint: string) => {
  calls.push(`delete:${endpoint}`);
});
const unsubscribeFromPush = vi.fn(async (): Promise<string | null> => {
  calls.push("unsubscribe");
  return "https://push.example/abc";
});

vi.mock("@/lib/api", () => ({ api: { logout, deletePushSubscription } }));
vi.mock("@/lib/push", () => ({ unsubscribeFromPush }));

const { clearPersonalStorage, signOutOfDevice, SWITCH_ACCOUNT_PATH } = await import("@/lib/signOut");
const { notificationsWanted, setNotificationsWanted } = await import("@/lib/reminders");

function fillStorage() {
  sessionStorage.setItem("draft:c1", "half a message");
  sessionStorage.setItem("pendingLoginFlow", "{}");
  localStorage.setItem("activeGame:c1", "g1");
  localStorage.setItem("lastConversationId", "c1");
  localStorage.setItem("mood-greeting-shown", "2026-11-15");
  localStorage.setItem("pb.welcomeAnswered", "1");
  localStorage.setItem("pb.accountHintShown", "1");
  localStorage.setItem("pb.welcomeCounted", "1");
}

beforeEach(() => {
  calls.length = 0;
  vi.clearAllMocks();
  sessionStorage.clear();
  localStorage.clear();
});

describe("clearPersonalStorage", () => {
  it("removes the person's keys and keeps the device's", () => {
    fillStorage();
    clearPersonalStorage([sessionStorage, localStorage]);
    expect(sessionStorage.getItem("draft:c1")).toBeNull();
    expect(localStorage.getItem("activeGame:c1")).toBeNull();
    expect(localStorage.getItem("lastConversationId")).toBeNull();
    expect(localStorage.getItem("mood-greeting-shown")).toBeNull();
    expect(localStorage.getItem("pb.welcomeAnswered")).toBeNull();
    // Device-wide, not the person's.
    expect(sessionStorage.getItem("pendingLoginFlow")).toBe("{}");
    expect(localStorage.getItem("pb.accountHintShown")).toBe("1");
    expect(localStorage.getItem("pb.welcomeCounted")).toBe("1");
  });

  it("skips missing or blocked storage", () => {
    const blocked = {
      get length(): number {
        throw new Error("blocked");
      },
      key: () => null,
      removeItem: () => {},
    };
    expect(() => clearPersonalStorage([null, blocked])).not.toThrow();
  });
});

describe("signOutOfDevice", () => {
  it("forgets this device's push subscription before ending the session, then clears storage", async () => {
    fillStorage();
    setNotificationsWanted(true);
    await signOutOfDevice();
    expect(calls).toEqual(["unsubscribe", "delete:https://push.example/abc", "logout"]);
    expect(notificationsWanted()).toBe(false);
    expect(sessionStorage.getItem("draft:c1")).toBeNull();
    expect(localStorage.getItem("pb.welcomeAnswered")).toBeNull();
  });

  it("still signs out when this device has no push subscription or removing it fails", async () => {
    unsubscribeFromPush.mockResolvedValueOnce(null);
    await signOutOfDevice();
    expect(deletePushSubscription).not.toHaveBeenCalled();
    expect(logout).toHaveBeenCalledOnce();

    unsubscribeFromPush.mockRejectedValueOnce(new Error("no service worker"));
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    await signOutOfDevice();
    expect(logout).toHaveBeenCalledTimes(2);
    warn.mockRestore();
  });

  it("keeps the browser's data when the server could not sign out", async () => {
    fillStorage();
    logout.mockRejectedValueOnce(new Error("offline"));
    await expect(signOutOfDevice()).rejects.toThrow("offline");
    expect(sessionStorage.getItem("draft:c1")).toBe("half a message");
    expect(localStorage.getItem("lastConversationId")).toBe("c1");
  });
});

describe("SWITCH_ACCOUNT_PATH", () => {
  it("opens the Welcome screen with the switch flag", () => {
    expect(SWITCH_ACCOUNT_PATH).toBe("/setup?switch=1");
  });
});
