"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { BackLink } from "@/components/BackLink";
import { MenuIcon } from "@/components/MenuIcons";
import { api, ApiError } from "@/lib/api";
import { formatWhen } from "@/lib/dates";
import {
  APP_FEEDBACK_AREAS,
  APP_FEEDBACK_KINDS,
  appFeedbackAreaLabel,
  appFeedbackLabel,
  feedbackChoicesFrom,
  MAXIMUM_APP_FEEDBACK_LENGTH,
} from "@/lib/feedback";
import { MAXIMUM_IMAGES, pickImages, prepareImage } from "@/lib/images";
import { pageQueries } from "@/lib/pageQueries";
import { PageIntro } from "@/components/PageIntro";
import { keys } from "@/lib/queryKeys";
import type { AppFeedbackArea, AppFeedbackKind } from "@/lib/types";

/** A picture ready to send: redrawn by prepareImage, with a preview URL. */
type Picture = { key: number; blob: Blob; url: string };

const MESSAGE_HINTS: Record<AppFeedbackKind, string> = {
  problem: "What were you doing, and what happened? Please leave out private details, such as health information.",
  suggestion: "What would you like, and how would it help you?",
};

/** Problems and suggestions about the app, for the people who build it (backend/feedback). */
export default function FeedbackPage() {
  const qc = useQueryClient();
  const sent = useQuery(pageQueries.appFeedback);
  const heading = useRef<HTMLHeadingElement>(null);
  const [kind, setKind] = useState<AppFeedbackKind>("problem");
  const [area, setArea] = useState<AppFeedbackArea | "">("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [thanks, setThanks] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [pictures, setPictures] = useState<Picture[]>([]);
  const [preparing, setPreparing] = useState(false);
  const [pictureNote, setPictureNote] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const nextKey = useRef(0);
  const addButton = useRef<HTMLButtonElement>(null);
  // For revoking the previews' URLs when the page closes.
  const shown = useRef<Picture[]>([]);
  shown.current = pictures;

  useEffect(() => heading.current?.focus(), []);
  // From "Report a problem" beside an error: that part of the app is chosen already.
  useEffect(() => {
    const chosen = feedbackChoicesFrom(window.location.search);
    if (chosen.kind) setKind(chosen.kind);
    if (chosen.area) setArea(chosen.area);
  }, []);
  useEffect(() => () => shown.current.forEach((p) => URL.revokeObjectURL(p.url)), []);

  const addPictures = async (files: Iterable<File>) => {
    const { added, skipped } = pickImages(files, pictures.length);
    setPictureNote(null);
    setThanks(null);
    if (added.length === 0 && skipped === 0) return;
    setPreparing(true);
    const ready: Picture[] = [];
    let unreadable = 0;
    for (const file of added) {
      try {
        const blob = await prepareImage(file);
        nextKey.current += 1;
        ready.push({ key: nextKey.current, blob, url: URL.createObjectURL(blob) });
      } catch {
        unreadable += 1;
      }
    }
    setPictures((list) => [...list, ...ready]);
    setPreparing(false);
    const notes = [];
    if (unreadable) notes.push("We couldn’t read one of the pictures. Please try a PNG or JPEG.");
    if (skipped) notes.push(`You can add up to ${MAXIMUM_IMAGES} pictures.`);
    if (notes.length) setPictureNote(notes.join(" "));
  };

  const removePicture = (key: number) => {
    setPictures((list) => {
      const gone = list.find((p) => p.key === key);
      if (gone) URL.revokeObjectURL(gone.url);
      return list.filter((p) => p.key !== key);
    });
    setPictureNote(null);
    // The Remove button is about to disappear; Add shows again after the render.
    requestAnimationFrame(() => addButton.current?.focus());
  };

  // A screenshot pasted into the message box is added as a picture.
  const pasted = (e: React.ClipboardEvent) => {
    const files = [...e.clipboardData.files].filter((f) => f.type.startsWith("image/"));
    if (files.length === 0) return;
    if (!e.clipboardData.getData("text")) e.preventDefault();
    void addPictures(files);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = message.trim();
    setThanks(null);
    if (!text) return setError("Please write a few words about it.");
    if (preparing) return;
    setSending(true);
    setError(null);
    try {
      await api.sendFeedback(
        { kind, area: area || null, message: text },
        pictures.map((p) => p.blob),
      );
      pictures.forEach((p) => URL.revokeObjectURL(p.url));
      setPictures([]);
      setPictureNote(null);
      setMessage("");
      setArea("");
      setThanks(
        kind === "problem"
          ? "Thank you. We got your message and will look into it."
          : "Thank you. We got your suggestion.",
      );
      qc.invalidateQueries({ queryKey: keys.appFeedback });
    } catch (err) {
      setError((err as ApiError).message || "We could not send this. Please try again.");
    } finally {
      setSending(false);
    }
  };

  const left = MAXIMUM_APP_FEEDBACK_LENGTH - message.length;

  return (
    <>
      <header className="panel-header">
        <BackLink toSettings />
        <h2 ref={heading} tabIndex={-1}>
          Send feedback
        </h2>
      </header>

      <div className="messages memories app-feedback">
        <PageIntro text="Tell us about a problem you ran into, or an idea to make PersonaBot better. Your message goes to the people who build the app." />
        {/* Like "If you need help now" on Support: a red edge and the warning sign. */}
        <div className="urgent-note" role="note">
          <span className="urgent-icon" aria-hidden="true">
            <MenuIcon name="alert" />
          </span>
          <p>These messages are not read right away. If you need help now, call 911 or your local emergency number.</p>
        </div>

        {/* The Memories box style: the form on white (its fields are white),
            what was sent in a blue list box. */}
        <section aria-labelledby="feedback-form-title" className="memory-group memory-group-form">
          <div className="memory-group-title feedback-box-head">
            <span className="memory-group-icon" aria-hidden="true">
              <MenuIcon name="feedback" />
            </span>
            <div>
              <h3 id="feedback-form-title">Your message</h3>
              <p className="memory-group-sub">A problem you ran into, or an idea.</p>
            </div>
          </div>
          <form className="add-memory feedback-form" onSubmit={submit}>
            <fieldset>
              <legend>What would you like to tell us?</legend>
              <div className="choice-list">
                {APP_FEEDBACK_KINDS.map((k) => (
                  <label key={k.code} className="choice">
                    <input
                      type="radio"
                      name="feedback-kind"
                      value={k.code}
                      checked={kind === k.code}
                      onChange={() => setKind(k.code)}
                    />
                    <span className="choice-label">{k.label}</span>
                    <span className="choice-description">{k.description}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <label htmlFor="feedback-area">Which part of the app? (optional)</label>
            <select
              id="feedback-area"
              className="text-input"
              value={area}
              onChange={(e) => setArea(e.target.value as AppFeedbackArea | "")}
            >
              <option value="">Not sure</option>
              {APP_FEEDBACK_AREAS.map((a) => (
                <option key={a.code} value={a.code}>
                  {a.label}
                </option>
              ))}
            </select>

            <label htmlFor="feedback-message">Tell us more</label>
            <p className="hint" id="feedback-message-hint">
              {MESSAGE_HINTS[kind]}
            </p>
            <textarea
              id="feedback-message"
              className="text-input"
              value={message}
              rows={6}
              maxLength={MAXIMUM_APP_FEEDBACK_LENGTH}
              aria-describedby="feedback-message-hint feedback-message-count"
              aria-invalid={error ? true : undefined}
              onChange={(e) => {
                setMessage(e.target.value);
                setThanks(null);
              }}
              onPaste={pasted}
            />
            {/* Only near the limit: a count from the start reads as a target. */}
            <p className="hint" id="feedback-message-count">
              {left <= 200 ? `${left} characters left.` : ""}
            </p>

            <fieldset className="feedback-pictures" aria-describedby="feedback-pictures-hint">
              <legend>Pictures or screenshots (optional)</legend>
              <p className="hint" id="feedback-pictures-hint">
                Up to {MAXIMUM_IMAGES}. You can also paste a screenshot into the message box. A screenshot may show your
                conversations, so only add what you’re happy for us to see.
              </p>
              {pictures.length > 0 && (
                <ul className="feedback-thumbs">
                  {pictures.map((p, n) => (
                    <li key={p.key}>
                      {/* eslint-disable-next-line @next/next/no-img-element -- a local preview (blob: URL) */}
                      <img src={p.url} alt={`Picture ${n + 1} to send`} />
                      <button type="button" className="btn" onClick={() => removePicture(p.key)}>
                        Remove<span className="sr-only"> picture {n + 1}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <input
                ref={fileInput}
                type="file"
                accept="image/*"
                multiple
                hidden
                onChange={(e) => {
                  void addPictures(e.target.files ?? []);
                  e.target.value = ""; // the same file can be chosen again after Remove
                }}
              />
              {pictures.length < MAXIMUM_IMAGES && (
                <button
                  ref={addButton}
                  type="button"
                  className="btn btn-with-icon"
                  disabled={preparing}
                  onClick={() => fileInput.current?.click()}
                >
                  <MenuIcon name="plus" />
                  {preparing ? "Adding…" : pictures.length ? "Add another picture" : "Add a picture"}
                </button>
              )}
              <p className="hint feedback-picture-status" role="status">
                {pictureNote ?? (pictures.length ? `${pictures.length} of ${MAXIMUM_IMAGES} pictures added.` : "")}
              </p>
            </fieldset>

            {error && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
            <div className="actions">
              <button type="submit" className="btn btn-primary" disabled={sending || preparing}>
                {sending ? "Sending…" : "Send feedback"}
              </button>
            </div>
            <p className="feedback-thanks" role="status">
              {thanks}
            </p>
          </form>
        </section>

        {sent.data && sent.data.length > 0 && (
          <section aria-labelledby="feedback-sent-title" className="memory-group memory-group-sent">
            <div className="memory-group-title feedback-box-head">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="sent" />
              </span>
              <div>
                <h3 id="feedback-sent-title">What you’ve sent</h3>
                <p className="memory-group-sub">Newest first.</p>
              </div>
            </div>
            <ul className="memory-list">
              {sent.data.map((item) => {
                const where = appFeedbackAreaLabel(item.area);
                return (
                  <li key={item.id} className="memory-row">
                    <p className="feedback-sent-head">
                      <strong>{appFeedbackLabel(item.kind)}</strong>
                      {where && ` · ${where}`}
                      <span className="feedback-sent-when"> · {formatWhen(item.created_at)}</span>
                    </p>
                    <p className="feedback-sent-message">{item.message}</p>
                    {item.images.length > 0 && (
                      <ul className="feedback-thumbs">
                        {item.images.map((image, n) => (
                          <li key={image.id}>
                            <a href={api.feedbackImageUrl(image.id)} target="_blank" rel="noreferrer">
                              {/* eslint-disable-next-line @next/next/no-img-element -- served by our own API */}
                              <img
                                src={api.feedbackImageUrl(image.id)}
                                alt={`Picture ${n + 1} you sent (opens full size)`}
                                loading="lazy"
                              />
                            </a>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}
