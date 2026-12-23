/** 발표 화면이 실제 화면을 움직이는 손. 사람이 누르는 것과 똑같이 버튼을 누르고 글자를 친다. */

export class DemoAborted extends Error {}

export interface DemoStage {
  signal: AbortSignal;
  sleep(ms: number): Promise<void>;
  /** 보이는 요소가 나타날 때까지 기다린다. */
  waitFor(testId: string, timeoutMs?: number): Promise<HTMLElement>;
  /** 조건이 맞을 때까지 기다린다. 다음 장면으로 넘기면 거기서 그친다. */
  until(met: () => boolean): Promise<void>;
  /** 누를 곳에 물결을 보여 준 뒤 누른다. */
  click(target: string | HTMLElement): Promise<void>;
  type(testId: string, text: string): Promise<void>;
}

const POLL_MS = 80;

export function find(testId: string): HTMLElement | null {
  const all = document.querySelectorAll<HTMLElement>(`[data-testid="${testId}"]`);
  return [...all].find((el) => el.getClientRects().length > 0) ?? null;
}

export function createStage(
  signal: AbortSignal,
  onPress: (x: number, y: number) => void,
): DemoStage {
  function check(): void {
    if (signal.aborted) throw new DemoAborted();
  }

  function sleep(ms: number): Promise<void> {
    check();
    return new Promise((resolve, reject) => {
      const abort = () => {
        clearTimeout(timer);
        reject(new DemoAborted());
      };
      const timer = setTimeout(() => {
        signal.removeEventListener("abort", abort);
        resolve();
      }, ms);
      signal.addEventListener("abort", abort, { once: true });
    });
  }

  async function waitFor(testId: string, timeoutMs = 15_000): Promise<HTMLElement> {
    const deadline = performance.now() + timeoutMs;
    for (;;) {
      check();
      const el = find(testId);
      if (el) return el;
      if (performance.now() > deadline) throw new Error(`${testId}이(가) 나타나지 않았습니다.`);
      await sleep(POLL_MS);
    }
  }

  async function until(met: () => boolean): Promise<void> {
    while (!met()) await sleep(40);
  }

  async function click(target: string | HTMLElement): Promise<void> {
    const el = typeof target === "string" ? await waitFor(target) : target;
    const view = el.getBoundingClientRect();
    if (view.top < 0 || view.bottom > window.innerHeight) {
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      await sleep(500);
    }
    const box = el.getBoundingClientRect();
    onPress(box.left + box.width / 2, box.top + box.height / 2);
    await sleep(320);
    el.click();
  }

  async function type(testId: string, text: string): Promise<void> {
    const input = (await waitFor(testId)) as HTMLTextAreaElement;
    for (let end = 1; end <= text.length; end += 1) {
      input.value = text.slice(0, end);
      input.dispatchEvent(new Event("input", { bubbles: true }));
      await sleep(45);
    }
  }

  return { signal, sleep, waitFor, until, click, type };
}
