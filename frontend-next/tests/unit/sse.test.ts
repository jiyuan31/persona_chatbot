import { describe, expect, it } from "vitest";
import { createEventParser, readEvents, type ServerEvent } from "@/lib/sse";

describe("createEventParser", () => {
  it("parses events split across chunks at any point", () => {
    const events: ServerEvent[] = [];
    const push = createEventParser((e) => events.push(e));
    const stream =
      'event: delta\ndata: {"text": "Keep a regular bedtime."}\n\n' +
      'event: delta\ndata: {"text": " Dim the lights."}\n\n' +
      'event: done\ndata: {"message": "Keep a regular bedtime. Dim the lights."}\n\n';
    for (const char of stream) push(char);

    expect(events).toEqual([
      { event: "delta", data: { text: "Keep a regular bedtime." } },
      { event: "delta", data: { text: " Dim the lights." } },
      { event: "done", data: { message: "Keep a regular bedtime. Dim the lights." } },
    ]);
  });

  it("waits for the blank line that ends an event", () => {
    const events: ServerEvent[] = [];
    const push = createEventParser((e) => events.push(e));
    push('event: delta\ndata: {"text": "Hi"}\n');
    expect(events).toEqual([]);
    push("\n");
    expect(events).toHaveLength(1);
  });

  it("accepts CRLF line endings", () => {
    const events: ServerEvent[] = [];
    createEventParser((e) => events.push(e))('event: error\r\ndata: {"status": 500}\r\n\r\n');
    expect(events).toEqual([{ event: "error", data: { status: 500 } }]);
  });
});

describe("readEvents", () => {
  it("decodes a byte stream, including characters split between chunks", async () => {
    const bytes = new TextEncoder().encode('event: delta\ndata: {"text": "Café 😊"}\n\n');
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
        controller.close();
      },
    });
    const events: ServerEvent[] = [];
    await readEvents(body, (e) => events.push(e));
    expect(events).toEqual([{ event: "delta", data: { text: "Café 😊" } }]);
  });
});
