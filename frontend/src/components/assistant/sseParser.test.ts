import { describe, expect, it } from "vitest";

import { createSseParser, type SseRawEvent } from "./sseParser";

function collect(chunks: string[]): SseRawEvent[] {
  const events: SseRawEvent[] = [];
  const parser = createSseParser((e) => events.push(e));
  for (const chunk of chunks) parser.push(chunk);
  parser.end();
  return events;
}

describe("createSseParser", () => {
  it("한 청크 안의 여러 이벤트를 순서대로 내보낸다", () => {
    const events = collect([
      'event: meta\ndata: {"conversation_id":"c1","cache_hit":false}\n\n' +
        'event: token\ndata: {"text":"안녕"}\n\n' +
        'event: done\ndata: {"tokens_in":1,"tokens_out":2}\n\n',
    ]);
    expect(events).toEqual([
      { event: "meta", data: '{"conversation_id":"c1","cache_hit":false}' },
      { event: "token", data: '{"text":"안녕"}' },
      { event: "done", data: '{"tokens_in":1,"tokens_out":2}' },
    ]);
  });

  it("청크 경계에서 잘린 줄·필드 이름·CRLF를 이어 붙인다", () => {
    const events = collect([
      "eve",
      "nt: tok",
      "en\r",
      '\ndata: {"te',
      'xt":"a"}\r',
      "\n\r",
      "\n",
      'event: token\rdata: {"text":"b"}\r\r',
    ]);
    expect(events).toEqual([
      { event: "token", data: '{"text":"a"}' },
      { event: "token", data: '{"text":"b"}' },
    ]);
  });

  it("한 글자씩 들어와도 같은 결과를 낸다", () => {
    const source = 'event: token\ndata: {"text":"x"}\n\nevent: done\ndata: {}\n\n';
    expect(collect(source.split(""))).toEqual([
      { event: "token", data: '{"text":"x"}' },
      { event: "done", data: "{}" },
    ]);
  });

  it("빈 줄만 있거나 data 없는 이벤트·주석은 버린다", () => {
    const events = collect([
      "\n\n\n",
      ": keep-alive\n\n",
      "event: meta\n\n",
      'event: token\ndata: {"text":"ok"}\n\n',
    ]);
    expect(events).toEqual([{ event: "token", data: '{"text":"ok"}' }]);
  });

  it("알 수 없는 이벤트 이름도 그대로 넘기고, 이름 없는 이벤트는 message다", () => {
    const events = collect(["event: ping\ndata: 1\n\n", "data: hello\nid: 7\nretry: 10\n\n"]);
    expect(events).toEqual([
      { event: "ping", data: "1" },
      { event: "message", data: "hello" },
    ]);
  });

  it("data 줄이 여러 개면 \\n으로 잇고, 콜론 뒤 공백 하나만 뗀다", () => {
    const events = collect(["data: a\ndata:  b\ndata:c\n\n"]);
    expect(events).toEqual([{ event: "message", data: "a\n b\nc" }]);
  });

  it("빈 줄로 끝나지 않은 마지막 이벤트는 end()에서 버린다", () => {
    const events = collect(['event: token\ndata: {"text":"half"}']);
    expect(events).toEqual([]);
  });
});
