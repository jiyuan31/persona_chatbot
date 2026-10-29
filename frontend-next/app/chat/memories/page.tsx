"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { api, ApiError } from "@/lib/api";
import { isCaregiver } from "@/lib/caregiving";
import { splitMemoriesBySubject } from "@/lib/memories";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { MemoryCandidate, MemoryList, MemorySubject } from "@/lib/types";

/** What a user can add by hand (mirrors ADDABLE_MEMORY_TYPES in the backend). */
const ADD_TYPES = [
  { value: "stable_preference", label: "Something about me or how I like things" },
  { value: "interest", label: "Something I enjoy" },
  { value: "routine", label: "A routine" },
  { value: "goal", label: "A goal", selfOnly: true },
  { value: "accessibility_need", label: "Something that makes things easier (for example larger text)" },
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

  useEffect(() => {
    if (confirmingDeleteAll) dialog.current?.showModal();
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
        <Link className="btn back-link" href="/chat">
          ← Conversations
        </Link>
        <h2 ref={heading} tabIndex={-1}>
          Memories
        </h2>
      </header>

      {notice && (
        <p className="notice error" role="alert">
          {notice}
        </p>
      )}

      <div className="messages memories">
        {memories.isPending && <p className="empty">Loading your memories…</p>}
        {memories.isError && (
          <div className="empty" role="alert">
            <p>We could not load your memories.</p>
            <button className="btn btn-primary" onClick={() => memories.refetch()}>
              Try again
            </button>
          </div>
        )}

        {data && groups && (
          <>
            <section className="memory-setting" aria-labelledby="memory-setting-title">
              <h3 id="memory-setting-title">Memory is {data.memory_enabled ? "on" : "off"}</h3>
              <p>
                {data.memory_enabled
                  ? "I may offer to remember things you tell me, and I always ask first. If you ask me to remember something, I save it straight away and show you what I saved."
                  : "I will not use or create long-term memories. Your saved memories stay here for you to review or delete."}
              </p>
              <button
                className={data.memory_enabled ? "btn" : "btn btn-primary"}
                disabled={switching}
                onClick={() => setEnabled(!data.memory_enabled)}
              >
                {data.memory_enabled ? "Turn memory off" : "Turn memory on"}
              </button>
            </section>

            <section className="memory-setting" aria-labelledby="mood-setting-title">
              <h3 id="mood-setting-title">Track mood: {data.mood_tracking_enabled ? "on" : "off"}</h3>
              <p>
                {data.mood_tracking_enabled
                  ? "I note how you seem to be feeling in each saved conversation, including when you reflect on your day. If you’ve seemed low for a while, I may gently ask whether you’d like to talk about what might help. Private sessions are never tracked."
                  : "I will not note how you seem to be feeling. Moods noted before you turned this off are not used."}
              </p>
              <button
                className={data.mood_tracking_enabled ? "btn" : "btn btn-primary"}
                disabled={switching}
                onClick={() => setMoodTracking(!data.mood_tracking_enabled)}
              >
                {data.mood_tracking_enabled ? "Turn mood tracking off" : "Turn mood tracking on"}
              </button>
            </section>

            {data.memory_enabled && <AddMemory caregiver={caregiver} onAdd={add} />}

            <section aria-labelledby="memory-list-title">
              <h3 id="memory-list-title">Things you asked me to remember</h3>
              {groups.self.length === 0 ? (
                <p>
                  {groups.careRecipient.length === 0
                    ? "I don’t have any saved memories."
                    : "I don’t have any saved memories about you."}
                </p>
              ) : (
                memoryList(groups.self)
              )}
            </section>

            {groups.careRecipient.length > 0 && (
              <section aria-labelledby="care-memory-list-title">
                <h3 id="care-memory-list-title">About the person you care for</h3>
                <p>
                  Practical things you asked me to remember about them. They never agreed to be remembered, so please
                  keep these brief and forget anything you no longer need.
                </p>
                {memoryList(groups.careRecipient)}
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

function AddMemory({
  caregiver,
  onAdd,
}: {
  caregiver: boolean;
  onAdd: (memory: { value: string; memory_type: string; subject: MemorySubject }) => Promise<void>;
}) {
  const [value, setValue] = useState("");
  const [memoryType, setMemoryType] = useState(ADD_TYPES[0].value);
  const [subject, setSubject] = useState<MemorySubject>("self");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const types = ADD_TYPES.filter((t) => subject === "self" || !t.selfOnly);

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
    } catch (err) {
      // The backend explains what can never be kept.
      setError((err as ApiError).message || "We could not save this memory. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="memory-setting add-memory" aria-labelledby="add-memory-title">
      <h3 id="add-memory-title">Add a memory</h3>
      <p>Tell me something to remember in future conversations. Health details, medicines and contact or ID numbers are never kept.</p>
      <form onSubmit={submit}>
        {caregiver && (
          <>
            <label htmlFor="add-memory-subject">About</label>
            <select
              id="add-memory-subject"
              className="text-input"
              value={subject}
              onChange={(e) => {
                const next = e.target.value as MemorySubject;
                setSubject(next);
                if (next !== "self" && ADD_TYPES.find((t) => t.value === memoryType)?.selfOnly) {
                  setMemoryType(ADD_TYPES[0].value);
                }
              }}
            >
              <option value="self">Me</option>
              <option value="care_recipient">The person I care for</option>
            </select>
          </>
        )}
        <label htmlFor="add-memory-type">Kind</label>
        <select
          id="add-memory-type"
          className="text-input"
          value={memoryType}
          onChange={(e) => setMemoryType(e.target.value)}
        >
          {types.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </select>
        <label htmlFor="add-memory-value">What to remember</label>
        <input
          id="add-memory-value"
          className="text-input"
          value={value}
          maxLength={200}
          placeholder={subject === "self" ? "For example: Prefers short answers" : "For example: Likes the radio on at bedtime"}
          aria-invalid={Boolean(error)}
          onChange={(e) => setValue(e.target.value)}
        />
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn btn-primary" disabled={saving}>
          Remember this
        </button>
      </form>
    </section>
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
