/**
 * Spoken replies with the browser's own voices (the Web Speech API): no
 * audio is made on the server and nothing more leaves the device.
 */

import { labelBoldHeadings } from "./replyText";

/** speech_rate setting -> SpeechSynthesisUtterance.rate (1 is the voice's normal speed). */
export const SPEECH_RATES: Record<string, number> = {
  very_slow: 0.7,
  slow: 0.85,
  normal: 1,
};

export function speechRate(setting: string | undefined): number {
  return SPEECH_RATES[setting ?? ""] ?? SPEECH_RATES.slow;
}

/**
 * Reply markdown as words to say: "Call **911**." must not be read as
 * "asterisk asterisk". Also used for the screen-reader announcement.
 */
export function plainText(markdown: string): string {
  return (
    // "Shorter walks: You might…", with a pause, not "Shorter walks You might…".
    labelBoldHeadings(markdown)
      // Images keep their description; links keep their text.
      .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/`([^`]*)`/g, "$1")
      // Headings, quotes and list markers at the start of a line.
      .replace(/^\s{0,3}#{1,6}\s+/gm, "")
      .replace(/^\s*>\s?/gm, "")
      .replace(/^\s*(?:[-*+]|\d+[.)])\s+/gm, "")
      // Bold, italic and strikethrough, innermost last.
      .replace(/(\*\*|__)(.+?)\1/g, "$2")
      .replace(/(^|[^\w*])\*(?!\s)([^*\n]+?)\*(?!\w)/g, "$1$2")
      .replace(/(^|[^\w_])_(?!\s)([^_\n]+?)_(?!\w)/g, "$1$2")
      .replace(/~~(.+?)~~/g, "$1")
      .replace(/[ \t]+/g, " ")
      .replace(/\n{3,}/g, "\n\n")
      .trim()
  );
}

/**
 * Short pieces to speak one after another. Chrome stops a long utterance
 * after about 15 seconds, so a reply is split by paragraph and sentence.
 */
export function speechChunks(text: string, maxLength = 200): string[] {
  const chunks: string[] = [];
  for (const paragraph of text.split(/\n+/)) {
    const sentences = paragraph.match(/[^.!?。！？]+[.!?。！？]*\s*/g) ?? [];
    let current = "";
    for (const sentence of sentences) {
      if (current && (current + sentence).length > maxLength) {
        chunks.push(current.trim());
        current = "";
      }
      current += sentence;
    }
    if (current.trim()) chunks.push(current.trim());
  }
  return chunks;
}

const CJK = /[㐀-鿿豈-﫿]/g;
const LATIN = /[A-Za-z]/g;

/**
 * The language a reply is written in, for its voice: replies follow the
 * profile's language (or a switch the user asked for), not the voice-message
 * setting. ``fallback`` is used for text with no letters.
 */
export function textLanguage(text: string, fallback = "en-US"): string {
  const cjk = text.match(CJK)?.length ?? 0;
  const latin = text.match(LATIN)?.length ?? 0;
  if (!cjk && !latin) return fallback;
  return cjk >= latin ? "zh-CN" : "en-US";
}

/** Opens About you at its language question (from Your assistant). */
export const LANGUAGE_SETTING_HASH = "#language";

/** The profile's language ("english" / "mandarin") as a voice language. */
export function profileVoiceLanguage(profileLanguage: unknown): string {
  return profileLanguage === "mandarin" ? "zh-CN" : "en-US";
}

export type VoicePresentation = "female" | "male";

/**
 * Voices whose names say how they sound. The Web Speech API gives a voice's
 * name and language but not whether it sounds female or male, so the common
 * voices of Windows, Edge, Chrome, macOS and iOS are listed by name. A voice
 * not listed here (most Android voices) is treated as unknown.
 */
const VOICE_NAMES: Record<VoicePresentation, string[]> = {
  female: [
    // Windows and Edge ("Microsoft Zira", "Microsoft Aria Online (Natural)")
    "zira", "aria", "jenny", "michelle", "ana", "emma", "ava", "sonia", "libby", "hazel", "susan",
    "huihui", "yaoyao", "xiaoxiao", "xiaoyi", "xiaohan", "xiaomo", "xiaorui", "xiaoxuan",
    // macOS and iOS
    "samantha", "allison", "zoe", "karen", "moira", "tessa", "fiona", "victoria", "kate", "serena",
    "nicky", "tingting", "ting-ting", "yu-shu", "lili", "lilian", "meijia", "mei-jia", "sinji",
  ],
  male: [
    "david", "mark", "guy", "christopher", "eric", "roger", "steffan", "andrew", "brian", "ryan", "george",
    "kangkang", "yunxi", "yunyang", "yunjian", "yunxia", "yunfeng", "yunhao", "yunze",
    "alex", "daniel", "fred", "aaron", "tom", "rishi", "evan", "nathan", "oliver", "arthur", "li-mu", "limu",
  ],
};

/** Chrome's own voices with no name in them. */
const CHROME_VOICES: Record<string, VoicePresentation> = {
  "google us english": "female",
  "google 普通话（中国大陆）": "female",
};

/** How a voice sounds, from its name ("Google UK English Male", "Microsoft David"); null if unknown. */
export function voicePresentation(voice: SpeechSynthesisVoice): VoicePresentation | null {
  const name = voice.name.toLowerCase();
  if (CHROME_VOICES[name]) return CHROME_VOICES[name];
  // "female" before "male": the one contains the other.
  if (/\bfemale\b/.test(name)) return "female";
  if (/\bmale\b/.test(name)) return "male";
  const words = new Set(name.split(/[^a-z-]+/).filter(Boolean));
  if (VOICE_NAMES.female.some((n) => words.has(n))) return "female";
  if (VOICE_NAMES.male.some((n) => words.has(n))) return "male";
  return null;
}

/**
 * The best installed voice for a language such as "en-US" or "zh-CN", if any.
 * With ``presentation`` (the assistant's picture), a voice that sounds like
 * the picture comes first: one in the exact language, then one in the same
 * language elsewhere ("en-GB" for "en-US"), before any other voice.
 */
export function pickVoice(
  voices: SpeechSynthesisVoice[],
  language: string,
  presentation?: VoicePresentation | null,
): SpeechSynthesisVoice | null {
  const wanted = language.toLowerCase().replace("_", "-");
  const base = wanted.split("-")[0];
  const lang = (v: SpeechSynthesisVoice) => v.lang.toLowerCase().replace("_", "-");
  const ranked = (list: SpeechSynthesisVoice[]) =>
    // Voices on the device work offline; prefer them, then the browser's default.
    [...list].sort((a, b) => Number(b.localService) - Number(a.localService) || Number(b.default) - Number(a.default));
  const exact = voices.filter((v) => lang(v) === wanted);
  const sameBase = voices.filter((v) => lang(v).split("-")[0] === base);
  if (presentation) {
    const matching = (list: SpeechSynthesisVoice[]) => list.filter((v) => voicePresentation(v) === presentation);
    const found = ranked(matching(exact))[0] ?? ranked(matching(sameBase))[0];
    if (found) return found;
  }
  return ranked(exact)[0] ?? ranked(sameBase)[0] ?? null;
}

export function isSpeechSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
}

// --- one shared player: only one reply is spoken at a time ----------------------

let speakingId: string | null = null;
let playbacks = 0;
const listeners = new Set<() => void>();

function setSpeaking(id: string | null) {
  speakingId = id;
  listeners.forEach((listener) => listener());
}

export function subscribeSpeech(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function currentlySpeaking(): string | null {
  return speakingId;
}

/**
 * Speak ``markdown`` as message ``id``, replacing whatever is being spoken.
 * The voice matches the language the text is written in; ``language`` is
 * the fallback for text without letters. ``presentation`` is the assistant
 * picture's, so a male-presenting assistant does not speak in a female voice.
 */
export function speak(
  id: string,
  markdown: string,
  {
    rate = 1,
    language = "en-US",
    presentation = null,
  }: { rate?: number; language?: string; presentation?: VoicePresentation | null } = {},
): boolean {
  if (!isSpeechSupported()) return false;
  const synth = window.speechSynthesis;
  synth.cancel();
  const text = plainText(markdown);
  const chunks = speechChunks(text);
  if (!chunks.length) return false;
  language = textLanguage(text, language);
  const voice = pickVoice(synth.getVoices(), language, presentation);
  const playback = ++playbacks;
  chunks.forEach((chunk, index) => {
    const utterance = new SpeechSynthesisUtterance(chunk);
    utterance.rate = rate;
    utterance.lang = voice?.lang ?? language;
    if (voice) utterance.voice = voice;
    if (index === chunks.length - 1) {
      // cancel() also ends the previous playback, even of the same reply:
      // only the latest one may clear the state.
      const done = () => playback === playbacks && setSpeaking(null);
      utterance.onend = done;
      utterance.onerror = done;
    }
    synth.speak(utterance);
  });
  setSpeaking(id);
  return true;
}

export function stopSpeaking() {
  if (!isSpeechSupported()) return;
  playbacks++;
  window.speechSynthesis.cancel();
  setSpeaking(null);
}
