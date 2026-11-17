import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MIN_RECORDING_MS, useVoiceRecorder } from "@/hooks/useVoiceRecorder";

// What the level meter reports; null (the default) is "could not measure",
// as in jsdom, which has no Web Audio.
let heard: boolean | null = null;
vi.mock("@/lib/voiceLevel", () => ({
  startLevelMeter: () => ({ heardSpeech: () => heard, close: () => {} }),
}));

/** A stand-in MediaRecorder: stop() delivers some audio, then onstop. */
class FakeRecorder {
  static isTypeSupported = () => true;
  state: "inactive" | "recording" = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((e: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["sound"], { type: "audio/webm" }) });
    this.onstop?.();
  }
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  heard = null;
});

async function record(forMs: number) {
  const onAudio = vi.fn();
  const { result } = renderHook(() => useVoiceRecorder({ onAudio }));
  await act(async () => {
    await result.current.start();
  });
  expect(result.current.recording).toBe(true);
  act(() => {
    vi.advanceTimersByTime(forMs);
    result.current.stop();
  });
  return { onAudio, error: result.current.error, recording: result.current.recording };
}

describe("useVoiceRecorder", () => {
  it("drops a recording stopped almost at once (a double-click), without transcribing it", async () => {
    const { onAudio, error, recording } = await record(300);
    expect(onAudio).not.toHaveBeenCalled();
    expect(error).toBe("too-short");
    expect(recording).toBe(false); // the microphone is released
  });

  it("drops a silent recording instead of transcribing it", async () => {
    // Given silence, the speech model invented sentences ("Do you have a pet?").
    heard = false;
    const { onAudio, error } = await record(4000);
    expect(onAudio).not.toHaveBeenCalled();
    expect(error).toBe("no-speech");
  });

  it("transcribes when speech was heard", async () => {
    heard = true;
    const { onAudio, error } = await record(4000);
    expect(onAudio).toHaveBeenCalledOnce();
    expect(error).toBeNull();
  });

  it("transcribes a recording of at least the minimum length", async () => {
    const { onAudio, error } = await record(MIN_RECORDING_MS + 200);
    expect(onAudio).toHaveBeenCalledOnce();
    expect(error).toBeNull();
  });
});
