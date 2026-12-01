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
  voicePresentation,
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

  // Windows Chrome: Zira is the default and the only voice on the device first.
  const windows = [
    voice("en-US", { name: "Microsoft Zira - English (United States)", localService: true, default: true }),
    voice("en-US", { name: "Microsoft David - English (United States)", localService: true }),
    voice("en-US", { name: "Google US English" }),
    voice("en-GB", { name: "Google UK English Male" }),
    voice("zh-CN", { name: "Microsoft Huihui - Chinese (Simplified, PRC)", localService: true }),
    voice("zh-CN", { name: "Microsoft Kangkang - Chinese (Simplified, PRC)", localService: true }),
  ];

  it("picks a voice that sounds like the assistant's picture", () => {
    expect(pickVoice(windows, "en-US", "male")?.name).toMatch(/David/);
    expect(pickVoice(windows, "en-US", "female")?.name).toMatch(/Zira/);
    expect(pickVoice(windows, "zh-CN", "male")?.name).toMatch(/Kangkang/);
    // No picture: as before, the device's default.
    expect(pickVoice(windows, "en-US")?.name).toMatch(/Zira/);
  });

  it("takes a matching voice from the same language elsewhere before a mismatched one", () => {
    const noDavid = windows.filter((v) => !v.name.includes("David"));
    expect(pickVoice(noDavid, "en-US", "male")?.name).toBe("Google UK English Male");
  });

  it("falls back to the usual voice when none is known to match", () => {
    const android = [voice("en-US", { name: "English United States", localService: true, default: true })];
    expect(pickVoice(android, "en-US", "male")?.name).toBe("English United States");
  });
});

describe("voicePresentation", () => {
  it("reads how a voice sounds from its name", () => {
    expect(voicePresentation(voice("en-GB", { name: "Google UK English Female" }))).toBe("female");
    expect(voicePresentation(voice("en-GB", { name: "Google UK English Male" }))).toBe("male");
    expect(voicePresentation(voice("en-US", { name: "Microsoft Aria Online (Natural) - English (United States)" }))).toBe(
      "female",
    );
    expect(voicePresentation(voice("en-US", { name: "Microsoft Guy Online (Natural) - English (United States)" }))).toBe(
      "male",
    );
    expect(voicePresentation(voice("en-US", { name: "Samantha" }))).toBe("female");
    expect(voicePresentation(voice("en-GB", { name: "Daniel" }))).toBe("male");
    expect(voicePresentation(voice("zh-CN", { name: "Li-mu" }))).toBe("male");
    expect(voicePresentation(voice("en-US", { name: "Google US English" }))).toBe("female");
  });

  it("does not guess from a word inside another", () => {
    // "Canada" holds "ana"; "English" holds no name.
    expect(voicePresentation(voice("en-CA", { name: "English (Canada)" }))).toBeNull();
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

  it("speaks in a voice that matches the picture", () => {
    const spoken: { voice?: SpeechSynthesisVoice }[] = [];
    vi.stubGlobal("SpeechSynthesisUtterance", function () {});
    vi.stubGlobal("speechSynthesis", {
      cancel: vi.fn(),
      getVoices: () => [
        voice("en-US", { name: "Microsoft Zira", default: true }),
        voice("en-US", { name: "Microsoft David" }),
      ],
      speak: (u: { voice?: SpeechSynthesisVoice }) => spoken.push(u),
    });
    vi.stubGlobal("window", globalThis);

    speak("reply-3", "Hello.", { presentation: "male" });
    expect(spoken[0].voice?.name).toBe("Microsoft David");
    stopSpeaking();
  });
});
