"use client";

import { useEffect, useRef, useState } from "react";
import { type RecorderError, useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { api, ApiError } from "@/lib/api";
import { stopSpeaking } from "@/lib/speech";
import { MenuIcon } from "./MenuIcons";
import type { SpeechTranscript } from "@/lib/types";

const RECORDER_MESSAGES: Record<RecorderError, string> = {
  unsupported: "Voice messages are not supported in this browser. You can type instead.",
  denied: "Microphone access is blocked. Allow the microphone in your browser settings, or type instead.",
  "no-microphone": "No microphone was found. You can type instead.",
  "too-large": "That recording was too large. Please record a shorter message or type instead.",
  "too-short": "That was too short to hear anything. Press the microphone, speak, then press Stop.",
  "no-speech":
    "I didn’t hear anything. Please try again, speaking close to the microphone, or type instead. Nothing was sent.",
  empty: "I couldn’t hear a message. Please try again or type instead.",
  failed: "The recording stopped unexpectedly. Please try again or type instead.",
};

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

type Props = {
  language: string;
  /** A reply is in flight: recording is fine, sending is not. */
  disabled: boolean;
  onSend: (text: string) => void;
  /** "Change the words": put the transcript in the text box. */
  onEdit: (text: string) => void;
};

/**
 * Push-to-talk voice messages, as in the Chainlit app: record → transcript is
 * always shown → confirm when the backend says so (the user's setting, or
 * medication and emergency words) → sent like a typed message.
 * Returns the mic button (for the composer row) and a status panel (above it).
 */
export function useVoiceInput({ language, disabled, onSend, onEdit }: Props) {
  const [transcribing, setTranscribing] = useState(false);
  const [review, setReview] = useState<SpeechTranscript | null>(null);
  const [sentText, setSentText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const transcribe = async (audio: Blob) => {
    setTranscribing(true);
    try {
      const t = await api.transcribe(audio, language);
      // Silence or noise: never send an empty message.
      if (!t.text.trim()) {
        setError(
          "I couldn’t hear any words. Please try again, speaking a little closer to the microphone, or type instead.",
        );
        return;
      }
      if (t.requires_confirmation || disabled) setReview(t);
      else {
        setSentText(t.text);
        onSend(t.text);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message || "The recording could not be transcribed. Please try again or type instead."
          : "The recording could not be sent. Text chat is still available.",
      );
    } finally {
      setTranscribing(false);
    }
  };

  const recorder = useVoiceRecorder({ onAudio: transcribe });

  // The sent message appears in the chat; the transcript note can go.
  useEffect(() => {
    if (!sentText) return;
    const t = setTimeout(() => setSentText(null), 10_000);
    return () => clearTimeout(t);
  }, [sentText]);

  const startRecording = () => {
    setError(null);
    setReview(null);
    setSentText(null);
    recorder.clearError();
    stopSpeaking(); // the microphone must not record a reply being read aloud
    recorder.start();
  };

  const shownError = error ?? (recorder.error ? RECORDER_MESSAGES[recorder.error] : null);
  const micButton = useRef<HTMLButtonElement>(null);

  /** ✕ on a warning or the "Transcript:" note. Warnings never fade on their
   *  own: some need the user to act ("Microphone access is blocked"), and a
   *  message that vanishes may go before it is read (WCAG 2.2.1). The focus
   *  goes back to the microphone, the panel's own control, not to the page. */
  const dismiss = () => {
    setError(null);
    setSentText(null);
    recorder.clearError();
    micButton.current?.focus();
  };
  const closeButton = (
    <button type="button" className="btn voice-close" aria-label="Close this message" onClick={dismiss}>
      <MenuIcon name="close" />
    </button>
  );

  const mic = recorder.recording ? (
    <>
      <button type="button" className="btn btn-with-icon btn-danger mic-button recording" onClick={recorder.stop}>
        <MenuIcon name="stop" />
        Stop <span className="sr-only">recording</span>
        <span className="mic-clock">{clock(recorder.seconds)}</span>
      </button>
      <button type="button" className="btn" onClick={recorder.cancel}>
        Cancel
      </button>
    </>
  ) : (
    <button
      ref={micButton}
      type="button"
      className="btn btn-with-icon mic-button"
      onClick={startRecording}
      disabled={transcribing}
      aria-label="Record a voice message"
      title="Record a voice message"
    >
      <MenuIcon name="voice" />
    </button>
  );

  let panel: React.ReactNode = null;
  if (recorder.recording) {
    panel = (
      <p className="voice-panel" role="status">
        Recording… Speak now, then press Stop when you’re finished.
      </p>
    );
  } else if (transcribing) {
    panel = (
      <p className="voice-panel" role="status">
        Turning your recording into text…
      </p>
    );
  } else if (review) {
    const done = () => setReview(null);
    panel = (
      <section className="voice-panel" aria-label="Check your voice message">
        <p>
          <strong>Transcript:</strong> {review.text}
        </p>
        <p>Is this transcript correct?</p>
        <div className="actions">
          <button
            type="button"
            className="btn btn-primary"
            disabled={disabled}
            autoFocus
            onClick={() => {
              done();
              setSentText(review.text);
              onSend(review.text);
            }}
          >
            Yes, send this
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => {
              done();
              onEdit(review.text);
            }}
          >
            Change the words
          </button>
          <button type="button" className="btn" onClick={startRecording}>
            Record again
          </button>
          <button type="button" className="btn" onClick={done}>
            Cancel
          </button>
        </div>
      </section>
    );
  } else if (shownError) {
    panel = (
      <div className="voice-panel voice-notice error">
        <p role="alert">{shownError}</p>
        {closeButton}
      </div>
    );
  } else if (sentText) {
    panel = (
      <div className="voice-panel voice-notice">
        <p role="status">
          <strong>Transcript:</strong> {sentText}
        </p>
        {closeButton}
      </div>
    );
  }

  /** The user moved on (typed or sent a message): an old voice error or
   *  "Transcript: ..." note no longer applies. A transcript waiting for
   *  "Is this correct?" stays until it is answered. */
  const clearNotice = () => {
    setError(null);
    setSentText(null);
    recorder.clearError();
  };

  return { mic, panel, recording: recorder.recording, clearNotice };
}
