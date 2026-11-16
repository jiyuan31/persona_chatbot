"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { MenuIcon } from "@/components/MenuIcons";
import { Switch } from "@/components/Switch";
import { api, ApiError } from "@/lib/api";
import { isCaregiver } from "@/lib/caregiving";
import { splitMemoriesBySubject } from "@/lib/memories";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { MemoryCandidate, MemoryList, MemorySubject } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { ReportProblem } from "@/components/ReportProblem";

/** What a user can add by hand (mirrors ADDABLE_MEMORY_TYPES in the backend). */
const ADD_TYPES = [
  { value: "stable_preference", label: "Me and my preferences", careLabel: "Their preferences" },
  { value: "interest", label: "Something I enjoy", careLabel: "Something they enjoy" },
  { value: "routine", label: "A routine" },
  { value: "goal", label: "A goal", selfOnly: true },
  { value: "accessibility_need", label: "A need, like larger text", careLabel: "A need, like speaking slowly" },
  { value: "avoided_topic", label: "A topic to avoid" },
];

/** View, change and forget saved memories; turn memory and mood tracking on or off. */
export default function MemoriesPage() {
  const qc = useQueryClient();
  const memories = useQuery(pageQueries.memories);
  const profile = useQuery(pageQueries.profile);
  const caregiver = isCaregiver(profile.data?.values);
  const [notice, setNotice] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [switching, setSwitching] = useState(false);
  const [confirmingDeleteAll, setConfirmingDeleteAll] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);
  // Opened at the Mood tracking switch (#mood-tracking): once the switches are
  // on the page, bring that one into view and put the focus on it, instead
  // of the page heading.
  const loaded = Boolean(memories.data);
  // Marked by the page, not CSS :target, which in-app navigation does not set.
  const [markMood, setMarkMood] = useState(false);
  useEffect(() => {
    if (!loaded || window.location.hash !== "#mood-tracking") return;
    setMarkMood(true);
    const setting = document.getElementById("mood-tracking");
    setting?.scrollIntoView({ block: "center" });
    setting?.querySelector<HTMLElement>('[role="switch"]')?.focus();
  }, [loaded]);

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (confirmingDeleteAll && !dialog.current?.open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [confirmingDeleteAll]);

  const update = (fn: (d: MemoryList) => MemoryList) =>
    qc.setQueryData<MemoryList>(keys.memories, (d) => d && fn(d));

  const setEnabled = async (enabled: boolean) => {
    setSwitching(true);
    setNotice(null);
    try {
      const res = await api.setMemoryEnabled(enabled);
      update((d) => ({ ...d, memory_enabled: res.memory_enabled }));
      setAnnouncement(res.memory_enabled ? "Memory is turned on." : "Memory is turned off.");
    } catch {
      setNotice("We could not change the memory setting. Please try again.");
    } finally {
      setSwitching(false);
    }
  };

  const setMoodTracking = async (enabled: boolean) => {
    setSwitching(true);
    setNotice(null);
    try {
      const res = await api.setMoodTracking(enabled);
      update((d) => ({ ...d, mood_tracking_enabled: res.mood_tracking_enabled }));
      setAnnouncement(res.mood_tracking_enabled ? "Mood tracking is turned on." : "Mood tracking is turned off.");
    } catch {
      setNotice("We could not change the mood tracking setting. Please try again.");
    } finally {
      setSwitching(false);
    }
  };

  const saveEdit = async (m: MemoryCandidate, value: string) => {
    await api.updateMemory(m.id, value);
    update((d) => ({ ...d, memories: d.memories.map((x) => (x.id === m.id ? { ...x, value } : x)) }));
    setAnnouncement("Memory updated.");
  };

  const forget = async (m: MemoryCandidate) => {
    setNotice(null);
    try {
      await api.deleteMemory(m.id);
      update((d) => ({ ...d, memories: d.memories.filter((x) => x.id !== m.id) }));
      setAnnouncement(`Forgot: ${m.value}`);
    } catch {
      setNotice("We could not forget that memory. Please try again.");
    }
  };

  const add = async (memory: { value: string; memory_type: string; subject: MemorySubject }) => {
    const saved = await api.addMemory(memory);
    update((d) => ({ ...d, memories: [saved, ...d.memories] }));
    setAnnouncement(`I’ll remember: ${saved.value}`);
  };

  const deleteAll = async () => {
    setConfirmingDeleteAll(false);
    setNotice(null);
    try {
      await api.deleteAllMemories();
      update((d) => ({ ...d, memories: [] }));
      setAnnouncement("All saved memories were deleted.");
    } catch {
      setNotice("We could not delete your memories. Please try again.");
      qc.invalidateQueries({ queryKey: keys.memories });
    }
  };

  const data = memories.data;
  const groups = data ? splitMemoriesBySubject(data.memories) : null;
  const showCareSection = caregiver || (groups?.careRecipient.length ?? 0) > 0;
  const memoryList = (list: MemoryCandidate[]) => (
    <ul className="memory-list">
      {list.map((m) => (
        <MemoryRow key={m.id} memory={m} onSave={saveEdit} onForget={forget} />
      ))}
    </ul>
  );

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          Memories
        </h2>
      </header>

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="memories" />
        </p>
      )}

      <div className="messages memories">
        {memories.isPending && <LoadingLine className="empty">Loading your memories…</LoadingLine>}
        {memories.isError && (
          <div className="empty" role="alert">
            <p>We could not load your memories. <ReportProblem area="memories" /></p>
            <button className="btn btn-primary" onClick={() => memories.refetch()}>
              Try again
            </button>
          </div>
        )}

        {data && groups && (
          <>
            {/* Both switches control what is kept about the user across
                conversations, so they share one section. The same box as the
                two lists below, in grey: the settings for the page, not a list. */}
            <section className="memory-group memory-group-keep keep-settings" aria-labelledby="keep-settings-title">
              <div className="memory-group-title keep-settings-head">
                <span className="memory-group-icon" aria-hidden="true">
                  <MenuIcon name="settings" />
                </span>
                <div>
                  <h3 id="keep-settings-title">What I keep</h3>
                  <p className="memory-group-sub">Choose what I may remember.</p>
                </div>
              </div>
              <div className="keep-setting">
                <div className="keep-setting-head">
                  <h4 id="memory-setting-title">Memory</h4>
                  <Switch
                    checked={data.memory_enabled}
                    onChange={setEnabled}
                    labelledBy="memory-setting-title"
                    describedBy="memory-setting-text"
                    disabled={switching}
                  />
                </div>
                <p id="memory-setting-text">
                  {data.memory_enabled
                    ? "I ask before saving anything, unless you ask me to remember it."
                    : "I won’t use or save new memories. Saved ones stay below."}
                </p>
              </div>
              {/* Opened from a conversation's "Turn this off in Memories"
                  (PrivacyMode MOOD_SETTING_HREF): shown and focused, lightly marked. */}
              <div className={markMood ? "keep-setting is-target" : "keep-setting"} id="mood-tracking">
                <div className="keep-setting-head">
                  <h4 id="mood-setting-title">Mood tracking</h4>
                  <Switch
                    checked={data.mood_tracking_enabled}
                    onChange={setMoodTracking}
                    labelledBy="mood-setting-title"
                    describedBy="mood-setting-text"
                    disabled={switching}
                  />
                </div>
                <p id="mood-setting-text">
                  {data.mood_tracking_enabled
                    ? "I note how you seem to feel in saved conversations, and may gently check in if you’ve seemed low for a while. Private sessions are never tracked."
                    : "I won’t note how you feel. Earlier notes aren’t used."}
                </p>
                {/* Opened only when the user chooses to look (CareMirror, §7.3.2):
                    a quiet button, easy to find but not pressing anyone to look. */}
                <p className="keep-mood-link">
                  <Link className="btn btn-quiet btn-with-icon" href="/chat/mood">
                    <MenuIcon name="chart" />
                    See your mood over time
                    <MenuIcon name="forward" />
                  </Link>
                </p>
                <p className="keep-mood-hint">You can correct or forget anything noted.</p>
              </div>
            </section>

            {/* Two lists about two different people: each in its own box with
                its own colour and icon, so a memory is not added to the wrong one. */}
            <section aria-labelledby="memory-list-title" className="memory-group memory-group-self">
              <div className="section-head">
                <div className="memory-group-title">
                  <span className="memory-group-icon" aria-hidden="true">
                    <MenuIcon name="profile" />
                  </span>
                  <div>
                    <h3 id="memory-list-title">{showCareSection ? "About you" : "Things you asked me to remember"}</h3>
                    {showCareSection && <p className="memory-group-sub">Things you asked me to remember.</p>}
                  </div>
                </div>
                <AddMemory
                  subject="self"
                  label={showCareSection ? "Add a memory about you" : "Add a memory"}
                  onAdd={add}
                  disabled={!data.memory_enabled}
                />
              </div>
              {groups.self.length === 0 ? (
                <p>{showCareSection ? "I don’t have any saved memories about you." : "I don’t have any saved memories."}</p>
              ) : (
                memoryList(groups.self)
              )}
            </section>

            {/* Shown to caregivers even when empty, like the list above, so
                they know it exists; after caregiver mode ends, only while
                something is left in it to review or forget. */}
            {showCareSection && (
              <section aria-labelledby="care-memory-list-title" className="memory-group memory-group-care">
                <div className="section-head">
                  <div className="memory-group-title">
                    <span className="memory-group-icon" aria-hidden="true">
                      <MenuIcon name="care" />
                    </span>
                    <div>
                      <h3 id="care-memory-list-title">About the person you care for</h3>
                      <p className="memory-group-sub">Practical things you asked me to remember about them.</p>
                    </div>
                  </div>
                  {caregiver && (
                    <AddMemory
                      subject="care_recipient"
                      label="Add a memory about them"
                      onAdd={add}
                      disabled={!data.memory_enabled}
                    />
                  )}
                </div>
                {/* A reminder, not part of the list: shaded. */}
                <p className="memory-note">
                  They never agreed to be remembered, so please keep these brief and forget anything you no longer need.
                </p>
                {groups.careRecipient.length === 0 ? (
                  <p>I don’t have any saved memories about them.</p>
                ) : (
                  memoryList(groups.careRecipient)
                )}
              </section>
            )}

            {data.memories.length > 0 && (
              <div>
                <button className="btn btn-danger" onClick={() => setConfirmingDeleteAll(true)}>
                  Delete all memories
                </button>
              </div>
            )}
          </>
        )}
      </div>

      <dialog ref={dialog} aria-labelledby="delete-all-title" onClose={() => setConfirmingDeleteAll(false)}>
        <h2 id="delete-all-title">Delete all your saved memories?</h2>
        <p>This cannot be undone. Your conversations are not affected.</p>
        <div className="actions">
          <button className="btn" onClick={() => setConfirmingDeleteAll(false)} autoFocus>
            Keep them
          </button>
          <button className="btn btn-danger" onClick={deleteAll}>
            Yes, delete them
          </button>
        </div>
      </dialog>

      <LiveAnnouncer message={announcement} />
    </>
  );
}

/** "Add a memory" (with a drawn plus) and its form, for one section: about the user, or about the person they care for. */
function AddMemory({
  subject,
  label,
  onAdd,
  disabled = false,
}: {
  subject: MemorySubject;
  /** Says whose memory it adds ("Add a memory about them"), so the two buttons differ. */
  label: string;
  onAdd: (memory: { value: string; memory_type: string; subject: MemorySubject }) => Promise<void>;
  /** Memory is off: the button stays in place (nothing on the page moves); the Memory switch's text says why. */
  disabled?: boolean;
}) {
  const aboutThem = subject === "care_recipient";
  const id = (name: string) => `add-${subject}-${name}`; // one form per section
  const types = ADD_TYPES.filter((t) => !aboutThem || !t.selfOnly);
  const [value, setValue] = useState("");
  const [memoryType, setMemoryType] = useState(types[0].value);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);

  const open = () => {
    setError(null);
    dialog.current?.showModal();
    input.current?.focus();
  };
  const close = () => dialog.current?.close();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = value.trim();
    if (!text) {
      setError("Please write what you’d like me to remember.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onAdd({ value: text, memory_type: memoryType, subject });
      setValue("");
      close();
    } catch (err) {
      // The backend explains what can never be kept.
      setError((err as ApiError).message || "We could not save this memory. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <button
        className="btn btn-with-icon"
        onClick={open}
        disabled={disabled}
        aria-describedby={disabled ? "memory-setting-text" : undefined}
      >
        <MenuIcon name="plus" />
        {label}
      </button>
      <dialog ref={dialog} className="add-memory" aria-labelledby={id("title")}>
        <h2 id={id("title")}>{aboutThem ? "Add a memory about them" : "Add a memory"}</h2>
        <p>
          {aboutThem
            ? "Something practical about the person you care for, like a routine or what they enjoy. Health conditions, medicines and incidents such as falls are never kept."
            : "Tell me something to remember in future conversations. Health details, medicines and contact or ID numbers are never kept."}
        </p>
        <form onSubmit={submit}>
          <label htmlFor={id("type")}>Kind</label>
          <select
            id={id("type")}
            className="text-input"
            value={memoryType}
            onChange={(e) => setMemoryType(e.target.value)}
          >
            {types.map((t) => (
              <option key={t.value} value={t.value}>
                {aboutThem ? (t.careLabel ?? t.label) : t.label}
              </option>
            ))}
          </select>
          <label htmlFor={id("value")}>What to remember</label>
          <input
            ref={input}
            id={id("value")}
            className="text-input"
            value={value}
            maxLength={200}
            placeholder={aboutThem ? "e.g. Likes radio at bedtime" : "e.g. Prefers short answers"}
            aria-invalid={Boolean(error)}
            onChange={(e) => setValue(e.target.value)}
          />
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
          <div className="actions">
            <button type="button" className="btn" onClick={close}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              Remember this
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}

function MemoryRow({
  memory: m,
  onSave,
  onForget,
}: {
  memory: MemoryCandidate;
  onSave: (m: MemoryCandidate, value: string) => Promise<void>;
  onForget: (m: MemoryCandidate) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(m.value);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirmingForget, setConfirmingForget] = useState(false);

  if (editing) {
    const save = async (e: React.FormEvent) => {
      e.preventDefault();
      const value = draft.trim();
      if (!value) {
        setError("Please enter the detail to remember.");
        return;
      }
      setSaving(true);
      try {
        await onSave(m, value);
        setEditing(false);
      } catch (err) {
        // The backend refuses sensitive details with a readable message.
        setError((err as ApiError).message || "We could not change this memory. Please try again.");
      } finally {
        setSaving(false);
      }
    };
    return (
      <li className="memory-row">
        <form className="rename-form" onSubmit={save}>
          <label htmlFor={`memory-${m.id}`}>Change this memory</label>
          <input
            id={`memory-${m.id}`}
            value={draft}
            maxLength={500}
            autoFocus
            aria-invalid={Boolean(error)}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
          />
          {error && <span role="alert">{error}</span>}
          <div className="actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              Save
            </button>
            <button type="button" className="btn" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </form>
      </li>
    );
  }

  if (confirmingForget) {
    return (
      <li className="memory-row">
        <p className="memory-value">{m.value}</p>
        <p role="alert">Forget this memory?</p>
        <div className="actions">
          <button className="btn btn-danger" onClick={() => onForget(m)} autoFocus>
            Yes, forget this
          </button>
          <button className="btn" onClick={() => setConfirmingForget(false)}>
            Keep this memory
          </button>
        </div>
      </li>
    );
  }

  return (
    <li className="memory-row">
      <p className="memory-value">{m.value}</p>
      <div className="actions">
        <button
          className="btn"
          aria-label={`Change: ${m.value}`}
          onClick={() => {
            setDraft(m.value);
            setError(null);
            setEditing(true);
          }}
        >
          Change
        </button>
        <button className="btn" aria-label={`Forget: ${m.value}`} onClick={() => setConfirmingForget(true)}>
          Forget
        </button>
      </div>
    </li>
  );
}
