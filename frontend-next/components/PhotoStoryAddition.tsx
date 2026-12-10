"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useId, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { keys } from "@/lib/queryKeys";
import { MenuIcon } from "./MenuIcons";

const STORY_LENGTH = 2000; // backend/photos/routes.py

type State =
  | { step: "idle" }
  | { step: "loading" }
  | { step: "ready"; photoId: string; title: string; text: string; error?: string }
  | { step: "saving"; photoId: string; title: string; text: string }
  | { step: "done"; title: string }
  | { step: "nothing" }
  | { step: "error"; message: string };

/**
 * "Add to the photo's story" in a conversation started with "Talk about this
 * photo", offered when the user stops using the photo (Stop using it): the
 * natural end of talking about it. Not after Pause here as well. A few
 * sentences in the user's own voice, from what they said
 * (backend/photos/story.py), shown in a box they can change; only what they
 * choose is added, as a new paragraph at the end of the story. Nothing is
 * added without "Add to story".
 *
 * `onFinished`: when stopping (ChatPanel), called once the user has added it
 * (true) or chosen Don't add (false), instead of showing the result here.
 */
export function PhotoStoryAddition({
  conversationId,
  label = "Add to the photo’s story",
  onFinished,
}: {
  conversationId: string;
  label?: string;
  onFinished?: (added: boolean) => void;
}) {
  const qc = useQueryClient();
  const box = useId();
  const [state, setState] = useState<State>({ step: "idle" });

  const draft = async () => {
    setState({ step: "loading" });
    try {
      const s = await api.photoStorySuggestion(conversationId);
      setState(s.addition ? { step: "ready", photoId: s.photo_id, title: s.title, text: s.addition } : { step: "nothing" });
    } catch (err) {
      setState({ step: "error", message: (err as ApiError).message || "The story could not be written. Please try again." });
    }
  };

  const add = async () => {
    if (state.step !== "ready") return;
    const text = state.text.trim();
    if (!text) {
      setState({ ...state, error: "Please write something to add, or choose Don’t add." });
      return;
    }
    const { photoId, title } = state;
    setState({ step: "saving", photoId, title, text });
    try {
      await api.addToPhotoStory(photoId, text);
      qc.invalidateQueries({ queryKey: keys.photos });
      if (onFinished) onFinished(true);
      else setState({ step: "done", title });
    } catch (err) {
      const e = err as ApiError;
      setState({
        step: "ready",
        photoId,
        title,
        text,
        error: (e.detail as { errors?: Record<string, string> } | undefined)?.errors?.text ?? "We could not add it. Please try again.",
      });
    }
  };

  if (state.step === "ready" || state.step === "saving") {
    const saving = state.step === "saving";
    return (
      <div className="photo-story-draft" role="group" aria-labelledby={`${box}-label`}>
        <label id={`${box}-label`} htmlFor={box} className="question">
          Add to the story of “{state.title}”
        </label>
        <p className="hint">From what you told me. Change anything you like.</p>
        <textarea
          id={box}
          className="text-input"
          rows={3}
          maxLength={STORY_LENGTH}
          value={state.text}
          disabled={saving}
          autoFocus
          onChange={(e) => state.step === "ready" && setState({ ...state, text: e.target.value, error: undefined })}
        />
        {state.step === "ready" && state.error && (
          <p className="field-error" role="alert">
            {state.error}
          </p>
        )}
        <div className="actions">
          <button type="button" className="btn btn-primary" disabled={saving} onClick={add}>
            {saving ? "Adding…" : "Add to story"}
          </button>
          <button
            type="button"
            className="btn"
            disabled={saving}
            onClick={() => (onFinished ? onFinished(false) : setState({ step: "idle" }))}
          >
            Don’t add
          </button>
        </div>
      </div>
    );
  }

  return (
    <>
      <button
        type="button"
        className="btn btn-primary btn-with-icon"
        disabled={state.step === "loading"}
        onClick={draft}
      >
        <MenuIcon name="photo" />
        {state.step === "loading" ? "Writing it down…" : label}
      </button>
      {state.step === "done" && (
        <p className="summary-notice" role="status">
          <MenuIcon name="check" />
          Added to the story of “{state.title}”. <Link href="/chat/photos">Open the Photo album</Link>
        </p>
      )}
      {state.step === "nothing" && (
        <p className="summary-notice" role="status">
          You haven’t told me anything new about the photo yet.
        </p>
      )}
      {state.step === "error" && (
        <p className="field-error summary-notice" role="alert">
          {state.message}
        </p>
      )}
    </>
  );
}
