"use client";

import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AppLoading } from "@/components/AppLoading";
import { AppNav } from "@/components/AppNav";
import { DueReminders } from "@/components/DueReminders";
import { ScrollButtons } from "@/components/ScrollButtons";
import { useApplyAccessibility } from "@/hooks/useAccessibility";
import { useEndPrivateSessionOnLeave } from "@/hooks/usePrivateSession";
import { useReminderPush } from "@/hooks/useReminderPush";
import { api } from "@/lib/api";
import { isChatSectionPath } from "@/lib/appNav";
import { keys } from "@/lib/queryKeys";

/** Startup gate + shell: the main menu (AppNav) beside every page, always on screen. */
export default function ChatLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [refreshed, setRefreshed] = useState(false);
  const main = useRef<HTMLElement>(null);

  const gate = useQuery({
    queryKey: keys.onboarding,
    queryFn: async () => {
      const session = await api.session();
      if (session.replaced) setRefreshed(true);
      return api.onboarding();
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });

  useApplyAccessibility(gate.isSuccess);
  useEndPrivateSessionOnLeave();
  useReminderPush(gate.isSuccess);

  useEffect(() => {
    if (gate.data && !gate.data.completed) router.replace("/setup");
  }, [gate.data, router]);

  if (gate.isPending) return <AppLoading />;
  if (gate.isError) {
    return (
      <main className="page" id="main">
        <p className="notice error" role="alert">
          We could not start your session. Please check your connection and try again.
        </p>
        <button className="btn btn-primary" onClick={() => gate.refetch()}>
          Try again
        </button>
      </main>
    );
  }
  if (!gate.data.completed) return null;

  return (
    <div className="shell">
      <AppNav />
      {/* Chat is one framed panel of its own (app/chat/(talk)/layout.tsx); the
          other sections are cards on the same ground, in the same column
          (styles/layout.css, .panel-section). */}
      <main
        id="main"
        className={isChatSectionPath(pathname) ? "panel panel-chat" : "panel panel-section"}
        tabIndex={-1}
        ref={main}
      >
        {refreshed && (
          <p className="notice" role="status">
            Your session expired and has been refreshed.
          </p>
        )}
        {/* On every page, so a reminder shows wherever the user is. One
            instance, so it is announced once. */}
        <DueReminders />
        {children}
        <ScrollButtons container={main} />
      </main>
    </div>
  );
}
