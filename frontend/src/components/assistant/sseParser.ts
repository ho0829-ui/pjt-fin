/**
 * 아주 작은 `text/event-stream` 파서 (WHATWG SSE 형식의 필요한 부분만).
 *
 * - `event:` / `data:` 필드만 해석한다(`id:`·`retry:`는 무시, `:`로 시작하는 줄은 주석).
 * - 빈 줄을 만나면 모인 이벤트 1건을 내보낸다. `data:` 줄이 여러 개면 `\n`으로 잇는다.
 * - 줄 끝은 `\n`, `\r\n`, `\r` 모두 허용한다. 줄이나 `\r\n`이 청크 경계에서 잘려도 된다.
 * - `event:`가 없으면 이름은 `message`다. `data:`가 하나도 없는 이벤트는 버린다.
 */
export interface SseRawEvent {
  event: string;
  data: string;
}

export interface SseParser {
  /** 디코딩된 문자열 청크를 넣는다. 완성된 이벤트마다 콜백이 불린다. */
  push(chunk: string): void;
  /** 스트림 끝. 남은 마지막 줄을 처리한다(빈 줄로 끝나지 않은 이벤트는 SSE 규칙대로 버린다). */
  end(): void;
}

export function createSseParser(onEvent: (event: SseRawEvent) => void): SseParser {
  let buffer = "";
  let eventName = "";
  let dataLines: string[] = [];
  let hasData = false;

  function dispatch(): void {
    if (hasData) {
      onEvent({ event: eventName || "message", data: dataLines.join("\n") });
    }
    eventName = "";
    dataLines = [];
    hasData = false;
  }

  function processLine(line: string): void {
    if (line === "") {
      dispatch();
      return;
    }
    if (line.startsWith(":")) return;

    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);

    if (field === "event") {
      eventName = value;
    } else if (field === "data") {
      dataLines.push(value);
      hasData = true;
    }
  }

  function drain(final: boolean): void {
    for (;;) {
      const lf = buffer.indexOf("\n");
      const cr = buffer.indexOf("\r");
      let idx: number;
      if (lf === -1 && cr === -1) break;
      if (lf === -1) idx = cr;
      else if (cr === -1) idx = lf;
      else idx = Math.min(lf, cr);

      let skip = 1;
      if (buffer[idx] === "\r") {
        if (idx === buffer.length - 1 && !final) {
          // `\r` 다음 청크에 `\n`이 올 수 있으니 기다린다.
          break;
        }
        if (buffer[idx + 1] === "\n") skip = 2;
      }

      const line = buffer.slice(0, idx);
      buffer = buffer.slice(idx + skip);
      processLine(line);
    }
  }

  return {
    push(chunk: string) {
      if (!chunk) return;
      buffer += chunk;
      drain(false);
    },
    end() {
      drain(true);
      if (buffer !== "") {
        processLine(buffer);
        buffer = "";
      }
      // 빈 줄로 끝나지 않은 마지막 이벤트는 버린다.
      eventName = "";
      dataLines = [];
      hasData = false;
    },
  };
}
