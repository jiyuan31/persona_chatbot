// Chinese characters (the same ranges lib/speech.ts counts).
const HAN_RUN = /([㐀-鿿豈-﫿]+)/;

/**
 * A label such as "Chinese (中文)" in pieces, the Chinese characters apart, so
 * the page can mark them as Chinese: a screen reader set to English otherwise
 * skips them or reads them out character by character in the wrong language.
 */
export function chineseRuns(text: string): { text: string; chinese: boolean }[] {
  // split() with a capture group keeps the matches, at the odd positions.
  return text
    .split(HAN_RUN)
    .map((part, i) => ({ text: part, chinese: i % 2 === 1 }))
    .filter((p) => p.text !== "");
}
