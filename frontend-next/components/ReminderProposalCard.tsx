"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import { describeSchedule } from "@/lib/reminders";
import type { ConversationDetail, ReminderProposal } from "@/lib/types";
import { AccountHint } from "./AccountHint";
import { ReminderForm } from "./ReminderForm";
import { MenuIcon } from "./MenuIcons";

/**
 * "Set this reminder?" under a reply that offered one. Nothing is saved
 * until the user presses Set reminder; "Not now" dismisses it for good.
 */
export function ReminderProposalCard({
  messageId,
  proposal,
  conversationId,
}: {
  messageId: string;
  proposal: ReminderProposal;
  conversationId?: string;
}) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Set here, not just shown again from the saved conversation.
  const [setNow, setSetNow] = useState(false);

  const [editing, setEditing] = useState(false);

  const setState = (state: ReminderProposal["state"], changes: Partial<ReminderProposal> = {}) => {
    if (!conversationId) return;
    qc.setQueryData<ConversationDetail>(keys.detail(conversationId), (d) =>
      d && {
        ...d,
        messages: d.messages.map((m) =>
          m.id === messageId && m.metadata.reminder_proposal
            ? {
                ...m,
                metadata: { ...m.metadata, reminder_proposal: { ...m.metadata.reminder_proposal, ...changes, state } },
              }
            : m,
        ),
      },
    );
  };

  const decide = async (confirm: boolean) => {
    setBusy(true);
    setError(null);
    try {
      if (confirm) {
        await api.createReminder(
          {
            kind: proposal.kind,
            title: proposal.title,
            repeat: proposal.repeat,
            days_of_week: proposal.days_of_week,
            time_of_day: proposal.time_of_day,
            start_date: proposal.start_date,
            timezone: proposal.timezone,
          },
          messageId,
        );
        qc.invalidateQueries({ queryKey: keys.reminders });
        setSetNow(true);
      } else {
        await api.dismissReminderProposal(messageId);
      }
      setState(confirm ? "accepted" : "dismissed");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.code === "REMINDER_PROPOSAL_ANSWERED") {
        // Answered in another tab: show what the server has.
        if (conversationId) qc.invalidateQueries({ queryKey: keys.detail(conversationId) });
      } else {
        setError(e instanceof ApiError && e.message ? e.message : "I couldn’t save that. Please try again.");
      }
      setBusy(false);
    }
  };

  if (proposal.state === "accepted") {
    return (
      <>
        <p className="reminder-proposal-done" role="status">
          Reminder set: {proposal.title}. You can change it in <Link href="/chat/reminders">Reminders</Link>.
        </p>
        <AccountHint when={setNow} />
      </>
    );
  }
  if (proposal.state !== "pending") return null;

  return (
    <section className="reminder-proposal" aria-label="Set this reminder?">
      <p className="chat-card-lead">
        <MenuIcon name="reminders" />
        <span>Set this reminder?</span>
      </p>
      <p className="memory-value">{proposal.title}</p>
      <p>{describeSchedule(proposal)}</p>
      <div className="actions">
        <button className="btn btn-primary" disabled={busy} onClick={() => decide(true)}>
          Set reminder
        </button>
        {/* The time, date or title may have been read wrong ("2:30" as
            2:30 PM): fix it here rather than set it wrong or start over. */}
        <button className="btn" disabled={busy} onClick={() => setEditing(true)}>
          Edit
        </button>
        <button className="btn" disabled={busy} onClick={() => decide(false)}>
          Not now
        </button>
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {editing && (
        <ReminderForm
          reminder={null}
          draft={{
            kind: proposal.kind,
            title: proposal.title,
            repeat: proposal.repeat,
            days_of_week: proposal.days_of_week,
            time_of_day: proposal.time_of_day,
            start_date: proposal.start_date,
            timezone: proposal.timezone,
          }}
          proposalMessageId={messageId}
          onClose={() => setEditing(false)}
          onSaved={(_title, _isNew, saved) => {
            setEditing(false);
            qc.invalidateQueries({ queryKey: keys.reminders });
            setSetNow(true);
            // The card now shows what was set, not what was first offered.
            setState("accepted", { title: saved.title });
          }}
        />
      )}
    </section>
  );
}
