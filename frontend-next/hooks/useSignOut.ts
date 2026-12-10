"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { signOutOfDevice, SWITCH_ACCOUNT_PATH } from "@/lib/signOut";

/**
 * Sign out of this device, or switch account (sign out, then choose another),
 * for the Account page and the account corner of the menu. A fresh guest
 * session starts on the next page, which (setup not done yet) is the Welcome
 * screen: sign in, or start as a guest. Switching goes on from there to the
 * provider's account picker (app/setup); a password account switches on the
 * Welcome screen itself.
 */
export function useSignOut({ withPassword }: { withPassword: boolean }) {
  const qc = useQueryClient();
  const [leaving, setLeaving] = useState<"out" | "switch" | null>(null);
  const [failed, setFailed] = useState(false);

  const signOut = async (action: "out" | "switch") => {
    setFailed(false);
    setLeaving(action);
    try {
      await signOutOfDevice();
    } catch {
      setLeaving(null);
      setFailed(true);
      return;
    }
    qc.clear();
    const switchTo = withPassword ? "/setup" : SWITCH_ACCOUNT_PATH;
    window.location.assign(action === "switch" ? switchTo : "/chat");
  };

  return { leaving, failed, signOut };
}
