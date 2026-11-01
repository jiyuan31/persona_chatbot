"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { currentlySpeaking, isSpeechSupported, pickVoice, subscribeSpeech } from "@/lib/speech";

/** Which reply is being read aloud (null when none), shared by every bubble. */
export function useSpeakingId(): string | null {
  return useSyncExternalStore(subscribeSpeech, currentlySpeaking, () => null);
}

/**
 * Whether this browser can read replies aloud, and whether it has a voice
 * for ``language``. Voices load after the page, so both start false.
 */
export function useSpeechSupport(language: string) {
  const [support, setSupport] = useState({ supported: false, hasVoice: false });
  useEffect(() => {
    if (!isSpeechSupported()) return;
    const synth = window.speechSynthesis;
    const update = () => setSupport({ supported: true, hasVoice: pickVoice(synth.getVoices(), language) !== null });
    update();
    synth.addEventListener("voiceschanged", update);
    return () => synth.removeEventListener("voiceschanged", update);
  }, [language]);
  return support;
}
