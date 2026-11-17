/**
 * Was anything said? Measured while recording, so silence is never sent for
 * transcription: given a silent recording, the speech model made up a
 * sentence 11 times in 12 ("My parents came to America in the sixties.",
 * "Do you have a pet?"), and that would have been sent as the user's message.
 */

/** Loudness (RMS of samples in -1..1) that counts as someone speaking. Room
 *  noise through a phone or laptop microphone stays well under it. */
export const SPEECH_LEVEL = 0.015;
/** How long the sound must be at that level, in total, to count as speech. */
export const MIN_SPEECH_MS = 250;
const SAMPLE_EVERY_MS = 50;

export function rms(samples: Float32Array): number {
  let sum = 0;
  for (const s of samples) sum += s * s;
  return samples.length ? Math.sqrt(sum / samples.length) : 0;
}

/** Adds up the time spent at speaking level, one sample at a time. */
export function speechTracker() {
  let voicedMs = 0;
  return {
    add(level: number, ms = SAMPLE_EVERY_MS) {
      if (level >= SPEECH_LEVEL) voicedMs += ms;
    },
    heardSpeech: () => voicedMs >= MIN_SPEECH_MS,
  };
}

export type LevelMeter = {
  /** null: the level could not be measured, so nothing is known. */
  heardSpeech: () => boolean | null;
  close: () => void;
};

/**
 * Listens to the microphone stream alongside the recorder. Fails open: when
 * the browser cannot measure the level (no Web Audio, or audio blocked),
 * heardSpeech() is null and the recording is transcribed as before.
 */
export function startLevelMeter(stream: MediaStream): LevelMeter {
  const unknown: LevelMeter = { heardSpeech: () => null, close: () => {} };
  const Context =
    typeof window !== "undefined"
      ? (window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext)
      : undefined;
  if (!Context) return unknown;
  let context: AudioContext;
  try {
    context = new Context();
  } catch {
    return unknown;
  }
  // Safari may start it suspended; a meter that never ran says nothing.
  void context.resume().catch(() => {});
  const analyser = context.createAnalyser();
  analyser.fftSize = 2048;
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  const tracker = speechTracker();
  let measured = false;
  const timer = setInterval(() => {
    if (context.state !== "running") return;
    analyser.getFloatTimeDomainData(samples);
    measured = true;
    tracker.add(rms(samples));
  }, SAMPLE_EVERY_MS);
  return {
    heardSpeech: () => (measured ? tracker.heardSpeech() : null),
    close: () => {
      clearInterval(timer);
      void context.close().catch(() => {});
    },
  };
}
