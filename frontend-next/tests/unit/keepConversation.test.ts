import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ConversationDetail } from "@/lib/types";

const keepConversation = vi.fn(async (_id: string) => ({}));
vi.mock("@/lib/api", () => ({ api: { keepConversation } }));

const { isPrivateConversation, keepPrivateSession } = await import("@/hooks/usePrivateSession");
const { keys } = await import("@/lib/queryKeys");

describe("Keep this conversation", () => {
  it("makes the private session saved, so leaving the page no longer deletes it", async () => {
    const qc = new QueryClient();
    qc.setQueryData(keys.detail("c1"), { id: "c1", privacy_mode: "ephemeral" } as unknown as ConversationDetail);
    expect(isPrivateConversation(qc, "c1")).toBe(true);

    await keepPrivateSession(qc, "c1");

    expect(keepConversation).toHaveBeenCalledWith("c1");
    expect(isPrivateConversation(qc, "c1")).toBe(false);
    expect(qc.getQueryData<ConversationDetail>(keys.detail("c1"))?.privacy_mode).toBe("saved");
  });

  it("leaves it private if the server could not keep it", async () => {
    const qc = new QueryClient();
    qc.setQueryData(keys.detail("c2"), { id: "c2", privacy_mode: "ephemeral" } as unknown as ConversationDetail);
    keepConversation.mockRejectedValueOnce(new Error("offline"));
    await expect(keepPrivateSession(qc, "c2")).rejects.toThrow();
    expect(isPrivateConversation(qc, "c2")).toBe(true);
  });
});
