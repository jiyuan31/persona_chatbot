"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "@/lib/api";
import { currentPushSubscription, pushSupported, registerServiceWorker } from "@/lib/push";
import { keys } from "@/lib/queryKeys";
import { notificationsWanted } from "@/lib/reminders";

/**
 * Registers public/sw.js, and keeps this device's push subscription saved on
 * the server while "Notifications on this device" is on (so it follows a
 * guest who signs in, or a server that dropped it). When the service worker
 * gets a pushed reminder, the card checks at once instead of in a minute.
 */
export function useReminderPush(enabled: boolean) {
  const qc = useQueryClient();
  useEffect(() => {
    if (!enabled || !pushSupported()) return;
    let cancelled = false;
    registerServiceWorker().then(async () => {
      if (cancelled || !notificationsWanted() || Notification.permission !== "granted") return;
      const subscription = await currentPushSubscription();
      if (subscription) {
        await api
          .savePushSubscription(subscription)
          .catch((err) => console.warn("Saving the push subscription failed.", err));
      }
    });
    const onMessage = (event: MessageEvent) => {
      if (event.data?.type === "reminder-due") qc.invalidateQueries({ queryKey: keys.dueReminders });
    };
    navigator.serviceWorker.addEventListener("message", onMessage);
    return () => {
      cancelled = true;
      navigator.serviceWorker.removeEventListener("message", onMessage);
    };
  }, [enabled, qc]);
}
