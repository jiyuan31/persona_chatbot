"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { type LevelMeter, startLevelMeter } from "@/lib/voiceLevel";

/** Same cap as the backend (MAX_AUDIO_BYTES) and Chainlit. */
export const MAX_AUDIO_BYTES = 10 * 1024 * 1024;
export const MAX_RECORDING_SECONDS = 120;
/**
 * Shorter recordings are dropped, not transcribed: the Stop button appears
 * where the microphone button was, so a double-click starts and stops at
 * once, and a speech model given near-silence may invent words ("Thank
 * you.") that would then be sent. Saying even "yes" takes longer.
 */
export const MIN_RECORDING_MS = 1000;

// Opus/WebM in Chrome, Edge and Firefox; MP4/AAC in Safari. The backend accepts both.
const PREFERRED_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];

export type RecorderError =
  | "unsupported"
  | "denied"
  | "no-microphone"
  | "too-large"
  | "too-short"
  | "no-speech"
  | "empty"
  | "failed";

export function isVoiceSupported() {
  return (
    typeof window !== "undefined" &&
    typeof MediaRecorder !== "undefined" &&
    Boolean(navigator.mediaDevices?.getUserMedia)
  );
}

/**
 * Push-to-talk recorder. Recording starts only on start() (a button press)
 * and the microphone is released as soon as it stops.
 */
export function useVoiceRecorder({ onAudio }: { onAudio: (audio: Blob) => void }) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<RecorderError | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const discard = useRef(false);
  const startedAt = useRef(0);
  const meter = useRef<LevelMeter | null>(null);
  const onAudioRef = useRef(onAudio);
  onAudioRef.current = onAudio;

  const release = useCallback(() => {
    meter.current?.close();
    meter.current = null;
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
    recorder.current = null;
    setRecording(false);
  }, []);

  const stop = useCallback(() => {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }, []);

  const cancel = useCallback(() => {
    discard.current = true;
    stop();
  }, [stop]);

  const start = useCallback(async () => {
    setError(null);
    if (!isVoiceSupported()) return setError("unsupported");
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      const name = (err as DOMException)?.name;
      return setError(
        name === "NotAllowedError" || name === "SecurityError"
          ? "denied"
          : name === "NotFoundError" || name === "OverconstrainedError"
            ? "no-microphone"
            : "failed",
      );
    }
    const mimeType = PREFERRED_TYPES.find((t) => MediaRecorder.isTypeSupported(t));
    const rec = new MediaRecorder(stream.current, mimeType ? { mimeType } : undefined);
    const chunks: Blob[] = [];
    let size = 0;
    discard.current = false;
    rec.ondataavailable = (e) => {
      if (!e.data.size) return;
      size += e.data.size;
      if (size > MAX_AUDIO_BYTES) {
        setError("too-large");
        discard.current = true;
        rec.stop();
        return;
      }
      chunks.push(e.data);
    };
    rec.onstop = () => {
      const heard = meter.current?.heardSpeech() ?? null;
      release();
      if (discard.current) return;
      if (Date.now() - startedAt.current < MIN_RECORDING_MS) return setError("too-short");
      // Nothing at speaking level: transcription would invent a sentence.
      if (heard === false) return setError("no-speech");
      const audio = new Blob(chunks, { type: rec.mimeType || mimeType || "audio/webm" });
      if (!audio.size) return setError("empty");
      onAudioRef.current(audio);
    };
    rec.onerror = () => {
      discard.current = true;
      setError("failed");
      release();
    };
    recorder.current = rec;
    meter.current = startLevelMeter(stream.current);
    rec.start(250);
    startedAt.current = Date.now();
    setSeconds(0);
    setRecording(true);
  }, [release]);

  // Elapsed time, with an automatic stop at the limit.
  useEffect(() => {
    if (!recording) return;
    const begun = Date.now();
    const t = setInterval(() => {
      const s = Math.floor((Date.now() - begun) / 1000);
      setSeconds(s);
      if (s >= MAX_RECORDING_SECONDS) stop();
    }, 250);
    return () => clearInterval(t);
  }, [recording, stop]);

  // Never leave the microphone on when the composer goes away.
  useEffect(
    () => () => {
      discard.current = true;
      if (recorder.current?.state === "recording") recorder.current.stop();
      meter.current?.close();
      stream.current?.getTracks().forEach((t) => t.stop());
    },
    [],
  );

  return { recording, seconds, error, start, stop, cancel, clearError: () => setError(null) };
}
