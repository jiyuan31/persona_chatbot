import { describe, expect, it } from "vitest";
import { MIN_SPEECH_MS, rms, SPEECH_LEVEL, speechTracker } from "@/lib/voiceLevel";

const steady = (level: number, n = 2048) => new Float32Array(n).fill(level);

describe("rms", () => {
  it("is 0 for silence and the level itself for a steady signal", () => {
    expect(rms(steady(0))).toBe(0);
    expect(rms(steady(0.1))).toBeCloseTo(0.1);
    expect(rms(new Float32Array())).toBe(0);
  });
});

describe("speechTracker", () => {
  it("counts room noise as no speech, however long the recording", () => {
    const t = speechTracker();
    for (let i = 0; i < 200; i += 1) t.add(SPEECH_LEVEL / 5); // ten seconds of hiss
    expect(t.heardSpeech()).toBe(false);
  });

  it("counts a short word at speaking level as speech", () => {
    const t = speechTracker();
    for (let i = 0; i < 40; i += 1) t.add(0.002); // quiet before
    for (let ms = 0; ms < MIN_SPEECH_MS; ms += 50) t.add(0.08); // "yes"
    expect(t.heardSpeech()).toBe(true);
  });

  it("does not count a single click or bump as speech", () => {
    const t = speechTracker();
    t.add(0.3); // one 50 ms knock on the table
    expect(t.heardSpeech()).toBe(false);
  });
});
