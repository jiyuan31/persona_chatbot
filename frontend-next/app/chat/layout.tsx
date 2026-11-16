"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AppLoading } from "@/components/AppLoading";
import { ConversationSidebar } from "@/components/ConversationSidebar";
import { DueReminders } from "@/components/DueReminders";
import { ScrollButtons } from "@/components/ScrollButtons";
import { useApplyAccessibility } from "@/hooks/useAccessibility";
import { useEndPrivateSessionOnLeave } from "@/hooks/usePrivateSession";
import { useReminderPush } from "@/hooks/useReminderPush";
import { api } from "@/lib/api";
import { keys } from "@/lib/queryKeys";

/**
 * A conversation started on /chat/new stays on that page while the address
 * shows /chat/<id> (ChatPanel), so the route has no conversationId param.
 */
function startedHere(pathname: string): string | undefined {
  const id = /^\/chat\/([0-9a-f-]{36})$/i.exec(pathname)?.[1];
  return id ? decodeURIComponent(id) : undefined;
}

/** Startup gate + two-column shell. The sidebar stays mounted across routes. */
export default function ChatLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const params = useParams<{ conversationId?: string }>();
  const pathname = usePathname();
  const [refreshed, setRefreshed] = useState(false);
  const main = useRef<HTMLElement>(null);
  // Phones show the list or the page, not both (layout.css). On the list,
  // the reminder card is drawn at the top of the list instead of in the
  // hidden page.
  const [listSlot, setListSlot] = useState<HTMLDivElement | null>(null);
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const query = window.matchMedia("(max-width: 768px)");
    const update = () => setNarrow(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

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

  // On mobile, show the list when nothing is selected and the chat otherwise.
  const hasSelection = pathname !== "/chat";

  return (
    <div className="shell" data-has-selection={hasSelection ? "true" : "false"}>
      <ConversationSidebar
        selectedId={params.conversationId ?? startedHere(pathname)}
        reminderSlot={setListSlot}
      />
      <main id="main" className="panel" tabIndex={-1} ref={main}>
        {refreshed && (
          <p className="notice" role="status">
            Your session expired and has been refreshed.
          </p>
        )}
        {/* On every page, so a reminder shows wherever the user is. One
            instance, so it is announced once even when it moves. */}
        <DueReminders showIn={narrow && !hasSelection ? listSlot : null} />
        {children}
        <ScrollButtons container={main} />
      </main>
    </div>
  );
}
