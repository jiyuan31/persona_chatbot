import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const signOutOfDevice = vi.fn(async () => {});
vi.mock("@/lib/signOut", () => ({ signOutOfDevice, SWITCH_ACCOUNT_PATH: "/setup?switch=1" }));

const { AccountCorner } = await import("@/components/AccountCorner");
const { keys } = await import("@/lib/queryKeys");

function show(user: Record<string, unknown>, loginEnabled = true, passwordEnabled = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
  qc.setQueryData(keys.me, { user });
  qc.setQueryData(keys.authConfig, {
    account_login_enabled: loginEnabled,
    account_login_provider: "Google",
    password_login_enabled: passwordEnabled,
  });
  return render(createElement(QueryClientProvider, { client: qc }, createElement(AccountCorner)));
}

describe("account corner", () => {
  const assign = vi.fn();
  beforeEach(() => {
    signOutOfDevice.mockClear();
    assign.mockClear();
    Object.defineProperty(window, "location", { value: { ...window.location, assign }, writable: true });
  });
  afterEach(cleanup);

  it("offers a guest Sign in", () => {
    show({ id: "g", account_type: "guest", display_name: null });
    expect(screen.getByText("Guest")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe("/chat/account");
  });

  it("offers a guest Sign in with only a username and password (no Google, as on Render)", () => {
    show({ id: "g", account_type: "guest", display_name: null }, false, true);
    expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe("/chat/account");
  });

  it("shows nothing to a guest when there is nowhere to sign in", () => {
    const { container } = show({ id: "g", account_type: "guest", display_name: null }, false);
    expect(container.textContent).toBe("");
  });

  it("asks before signing out, and Cancel signs no one out", async () => {
    show({ id: "a", account_type: "account", display_name: "Ruth" });
    expect(screen.getByText("Ruth")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(screen.getByText("Sign out of this device? Nothing is deleted.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(signOutOfDevice).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/chat"));
    expect(signOutOfDevice).toHaveBeenCalledTimes(1);
  });

  it("switches to the account picker, or the Welcome screen for a password account", async () => {
    show({ id: "a", account_type: "account", display_name: "Ruth" });
    fireEvent.click(screen.getByRole("button", { name: "Switch" }));
    fireEvent.click(screen.getByRole("button", { name: "Switch" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/setup?switch=1"));
    cleanup();

    show({ id: "b", account_type: "account", display_name: null, username: "mary" });
    expect(screen.getByText("mary")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Switch" }));
    fireEvent.click(screen.getByRole("button", { name: "Switch" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/setup"));
  });
});
