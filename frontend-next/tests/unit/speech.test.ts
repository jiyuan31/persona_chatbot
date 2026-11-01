import { afterEach, describe, expect, it, vi } from "vitest";
import {
  currentlySpeaking,
  pickVoice,
  plainText,
  profileVoiceLanguage,
  speak,
  speechChunks,
  speechRate,
  stopSpeaking,
  textLanguage,
} from "@/lib/speech";

const voice = (lang: string, over: Partial<SpeechSynthesisVoice> = {}) =>
  ({ lang, name: lang, localService: false, default: false, voiceURI: lang, ...over }) as SpeechSynthesisVoice;

describe("plainText", () => {
  it("drops markdown so it is not read out", () => {
    expect(plainText("Call **emergency services at 911**.")).toBe("Call emergency services at 911.");
    expect(plainText("See [the CDC page](https://cdc.gov) and *rest*.")).toBe("See the CDC page and rest.");
    expect(plainText("## Tips\n- Walk daily\n- Drink water\n1. Sleep")).toBe("Tips\nWalk daily\nDrink water\nSleep");
    expect(plainText("Use `this` > quoted")).toBe("Use this > quoted");
  });

  it("keeps ordinary punctuation and numbers", () => {
    expect(plainText("It's 7-8 hours, 2 * 3 = 6.")).toBe("It's 7-8 hours, 2 * 3 = 6.");
    expect(plainText("snake_case_name stays")).toBe("snake_case_name stays");
  });
});

describe("speechChunks", () => {
  it("splits long replies by paragraph and sentence", () => {
    const long = "One sentence here. ".repeat(20).trim();
    const chunks = speechChunks(`Short first.\n\n${long}`, 100);
    expect(chunks[0]).toBe("Short first.");
    expect(chunks.slice(1).every((c) => c.length <= 100)).toBe(true);
    expect(chunks.join(" ").replace(/\s+/g, " ")).toBe(`Short first. ${long}`);
  });

  it("splits Chinese sentences", () => {
    expect(speechChunks("您好。今天怎么样？", 4)).toEqual(["您好。", "今天怎么样？"]);
  });
});

describe("textLanguage", () => {
  it("follows the language the reply is written in", () => {
    expect(textLanguage("您好，今天怎么样？", "en-US")).toBe("zh-CN");
    expect(textLanguage("Hello, how are you?", "zh-CN")).toBe("en-US");
    expect(textLanguage("请拨打 911。", "en-US")).toBe("zh-CN");
    expect(textLanguage("911", "zh-CN")).toBe("zh-CN");
  });

  it("maps the profile language", () => {
    expect(profileVoiceLanguage("mandarin")).toBe("zh-CN");
    expect(profileVoiceLanguage("english")).toBe("en-US");
    expect(profileVoiceLanguage(undefined)).toBe("en-US");
  });
});

describe("speechRate", () => {
  it("maps the setting and defaults to slow", () => {
    expect(speechRate("very_slow")).toBe(0.7);
    expect(speechRate("normal")).toBe(1);
    expect(speechRate(undefined)).toBe(0.85);
  });
});

describe("pickVoice", () => {
  it("prefers the exact language, then the same base language, on the device", () => {
    const voices = [voice("en-GB"), voice("en-US"), voice("en-US", { name: "local", localService: true }), voice("zh-TW")];
    expect(pickVoice(voices, "en-US")?.name).toBe("local");
    expect(pickVoice(voices, "zh-CN")?.lang).toBe("zh-TW");
    expect(pickVoice([voice("en-US")], "zh-CN")).toBeNull();
  });
});

describe("speak", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("reads plain text in pieces and tracks which reply is spoken", () => {
    const spoken: { text: string; rate: number; onend?: () => void }[] = [];
    vi.stubGlobal("SpeechSynthesisUtterance", function (this: { text: string }, text: string) {
      this.text = text;
    });
    vi.stubGlobal("speechSynthesis", {
      cancel: vi.fn(),
      getVoices: () => [voice("en-US")],
      speak: (u: { text: string; rate: number; onend?: () => void }) => spoken.push(u),
    });
    vi.stubGlobal("window", globalThis);

    expect(speak("reply-1", "Call **911**. Stay calm.", { rate: 0.7 })).toBe(true);
    expect(spoken.map((u) => u.text)).toEqual(["Call 911. Stay calm."]);
    expect(spoken[0].rate).toBe(0.7);
    expect(currentlySpeaking()).toBe("reply-1");

    spoken.at(-1)?.onend?.();
    expect(currentlySpeaking()).toBeNull();

    speak("reply-2", "Again.");
    stopSpeaking();
    expect(currentlySpeaking()).toBeNull();
  });
});
