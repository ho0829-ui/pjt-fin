<script setup lang="ts">
export type DemoBoardKind = "data" | "prompt" | "agent" | "team";

/**
 * 화면만으로는 보이지 않는 이야기를 그 화면 위에 펼친다.
 * 숫자와 예시는 모두 이 서비스에서 실제로 나온 값이다(2026-12-23).
 */
defineProps<{ kind: DemoBoardKind }>();

const DATA_STEPS = [
  {
    name: "수집",
    big: "24편 + 579개",
    unit: "실험 자료 + 위키백과 개념",
    lines: ["조교는 실험 자료로 답하고", "개념은 도서관 검색과 추천에"],
  },
  {
    name: "전처리",
    big: "거르고 다듬기",
    unit: "",
    lines: ["위키백과의 인물·회사 문서 빼기", "깨진 괄호와 빈칸 정리", "제목마다 자르기"],
  },
  {
    name: "저장·관리",
    big: "694조각",
    unit: "뜻을 담은 숫자로 저장",
    lines: ["PostgreSQL + pgvector", "내용이 바뀐 조각만 다시 계산"],
  },
  {
    name: "검색",
    big: "5조각",
    unit: "질문마다 골라서 전달",
    lines: ["뜻으로 찾기 + 글자로 찾기", "실험 자료에서만, 지금 실험 먼저"],
  },
] as const;
const FOUND = ["자주 하는 오해", "결과 해석", "실험 방법", "관찰 포인트"] as const;

const PROMPT_PARTS = [
  { name: "규칙", text: "1단계에서는 되묻는 질문 1~2개만. 이유와 정답은 말하지 않기" },
  { name: "자료", text: "방금 찾은 실험 자료 5조각" },
  { name: "화면", text: "RR 평균 대기 4.0 · SJF 9.75" },
  { name: "질문", text: "“왜 RR의 평균 대기 시간이 더 짧게 나왔어요?”" },
] as const;
const PROMPT_FIXES = [
  { before: "힌트만 달랬는데 정답을 말함", after: "단계마다 할 말을 따로 정함" },
  { before: "평균을 직접 계산하다 틀림", after: "계산은 코드가, AI는 그 값으로 설명" },
  { before: "수식이 알 수 없는 기호로 보임", after: "읽을 수 있는 글로만 쓰게 함" },
] as const;

const AGENT_STEPS = [
  { name: "오답 읽기", text: "어떤 문제를 어떻게 틀렸나" },
  { name: "실험 설정 만들기", text: "코드가 검사하고, 틀리면 다시" },
  { name: "과제 보내기", text: "단말기에 도착" },
] as const;

const TEAM_STEPS = [
  { name: "작업 지시서", text: "할 일을 나눠 적기" },
  { name: "구현", text: "각자 브랜치에서" },
  { name: "리뷰", text: "서로의 PR을 실행해 보기" },
  { name: "자동 테스트", text: "통과해야 합칠 수 있음" },
  { name: "병합", text: "PR 140개 이상" },
] as const;
</script>

<template>
  <section class="board" :data-testid="`demo-board-${kind}`">
    <div v-if="kind === 'data'" class="board__inner">
      <h2>AI가 쓸 자료는 이렇게 준비했어요</h2>
      <ol class="flow">
        <li v-for="(step, i) in DATA_STEPS" :key="step.name" class="card" :style="{ '--i': i }">
          <span class="card__name">{{ step.name }}</span>
          <strong class="card__big">{{ step.big }}</strong>
          <span v-if="step.unit" class="card__unit">{{ step.unit }}</span>
          <ul>
            <li v-for="line in step.lines" :key="line">{{ line }}</li>
          </ul>
        </li>
      </ol>
      <div class="strip" :style="{ '--i': 5 }">
        <span class="strip__label">방금 질문에서 찾은 자료</span>
        <span v-for="name in FOUND" :key="name" class="chip">{{ name }}</span>
        <span class="strip__more">등 5개</span>
      </div>
      <p class="foot" :style="{ '--i': 6 }">
        평가 질문 51개 중 <b>96%</b>에서, 찾은 5조각 안에 정답 자료가 있었어요
      </p>
    </div>

    <div v-else-if="kind === 'prompt'" class="board__inner">
      <h2>조교는 이런 글을 받아요</h2>
      <div class="split">
        <ol class="letter">
          <li v-for="(part, i) in PROMPT_PARTS" :key="part.name" :style="{ '--i': i }">
            <span class="letter__name">{{ part.name }}</span>
            <span>{{ part.text }}</span>
          </li>
        </ol>
        <div class="fixes">
          <h3 :style="{ '--i': 5 }">써 보면서 고쳤어요</h3>
          <ul>
            <li v-for="(fix, i) in PROMPT_FIXES" :key="fix.before" :style="{ '--i': 6 + i }">
              <span class="fixes__before">{{ fix.before }}</span>
              <span class="fixes__after">{{ fix.after }}</span>
            </li>
          </ul>
        </div>
      </div>
    </div>

    <div v-else-if="kind === 'agent'" class="board__inner">
      <h2>지도교수는 과제를 이렇게 만들어요</h2>
      <div class="route" :style="{ '--i': 0 }">
        <span class="route__when">자주 나오는 오해</span>
        <p><b>정해 둔 규칙</b>으로 바로 만들기<small>방금 받은 과제</small></p>
      </div>
      <div class="route route--ai" :style="{ '--i': 1 }">
        <span class="route__when">처음 보는 오답</span>
        <p><b>AI Agent</b>가 도구를 골라 쓰며 만들기<small>도구 6개 · 최대 5번</small></p>
      </div>
      <ol class="flow flow--agent">
        <li
          v-for="(step, i) in AGENT_STEPS"
          :key="step.name"
          class="card"
          :style="{ '--i': 2 + i }"
        >
          <strong class="card__title">{{ step.name }}</strong>
          <span class="card__unit">{{ step.text }}</span>
        </li>
      </ol>
      <div class="strip" :style="{ '--i': 6 }">
        <span class="strip__label">실제 기록 · 스택 문제 · 약 6초</span>
        <span class="strip__quote">
          AI가 찾은 오해: “스택에서 한 번 꺼낸 뒤에는 나중에 넣은 항목보다 먼저 들어온 항목이 먼저
          나온다.”
        </span>
      </div>
    </div>

    <div v-else class="board__inner">
      <h2>둘이서 이렇게 만들었어요</h2>
      <ol class="flow flow--team">
        <li v-for="(step, i) in TEAM_STEPS" :key="step.name" class="card" :style="{ '--i': i }">
          <strong class="card__title">{{ step.name }}</strong>
          <span class="card__unit">{{ step.text }}</span>
        </li>
      </ol>
      <div class="talk">
        <span class="talk__label" :style="{ '--i': 5 }">PR #64 연구원 프로필</span>
        <p :style="{ '--i': 6 }"><b>재호</b>팔로우 응답이 다른 프로필에 덮어써져요</p>
        <p class="talk__mine" :style="{ '--i': 7 }"><b>기영</b>고치고, 테스트 2개를 추가했어요</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.board {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  padding: 2em 3em 3.5em;
  color: var(--color-ink-strong);
  font-size: clamp(0.8125rem, min(1.42vw, 2.5vh), 1.875rem);
  word-break: keep-all;
  background-color: color-mix(in srgb, var(--color-base) 88%, transparent);
  backdrop-filter: blur(18px);
}

.board__inner {
  display: grid;
  gap: 1.75em;
  width: min(100%, 78em);
}

.board :is(ol, ul, p, h2, h3) {
  padding: 0;
  margin: 0;
  list-style: none;
}

h2 {
  font-size: 2.6em;
  font-weight: 800;
  letter-spacing: -0.02em;
}

/* 말하는 순서대로 하나씩 나타난다. */
[style*="--i"] {
  animation: board-in 480ms cubic-bezier(0.2, 0.9, 0.3, 1.1) calc(350ms + var(--i) * 420ms) both;
}

@keyframes board-in {
  from {
    opacity: 0;
    transform: translateY(1.25em);
  }
}

.flow {
  display: grid;
  grid-auto-columns: 1fr;
  grid-auto-flow: column;
  gap: 2.5em;
}

.card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 0.35em;
  padding: 1.5em;
  background-color: var(--color-card);
  border-radius: 1.5em;
  box-shadow: var(--card-shadow);
}

.card:not(:last-child)::after {
  position: absolute;
  top: 50%;
  right: -1.55em;
  width: 0.6em;
  height: 0.6em;
  content: "";
  border: solid var(--logo-orange);
  border-width: 0.25em 0.25em 0 0;
  transform: translateY(-50%) rotate(45deg);
}

.card__name,
.route__when,
.letter__name {
  align-self: flex-start;
  padding: 0.25em 0.9em;
  font-weight: 800;
  background-color: color-mix(in srgb, var(--logo-orange) 24%, transparent);
  border-radius: 999px;
}

.card__big {
  margin-top: 0.4em;
  font-size: 1.9em;
  font-weight: 800;
  line-height: 1.2;
  white-space: nowrap;
}

.card__title {
  font-size: 1.45em;
  font-weight: 800;
}

.card__unit {
  font-size: 1.1em;
  font-weight: 700;
}

.card ul {
  display: grid;
  gap: 0.3em;
  margin-top: 0.8em;
}

.strip {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6em;
  align-items: center;
  font-size: 1.15em;
}

.strip__label {
  margin-right: 0.4em;
  font-weight: 800;
}

.chip,
.strip__quote {
  padding: 0.4em 1em;
  font-weight: 700;
  background-color: var(--color-card);
  border-radius: 1.4em;
  box-shadow: var(--card-shadow);
}

.foot {
  font-size: 1.15em;
}

.foot b {
  font-size: 1.4em;
}

.split {
  display: grid;
  grid-template-columns: 1.1fr 1fr;
  gap: 3em;
  align-items: start;
}

.letter {
  overflow: hidden;
  background-color: var(--color-card);
  border-radius: 1.5em;
  box-shadow: var(--card-shadow);
}

.letter li {
  display: grid;
  grid-template-columns: 5em 1fr;
  gap: 1em;
  align-items: center;
  min-height: 5.2em;
  padding: 1em 1.5em;
  font-size: 1.15em;
  font-weight: 600;
}

.letter li + li {
  border-top: 1px solid color-mix(in srgb, var(--color-ink-strong) 12%, transparent);
}

.letter__name {
  align-self: center;
  text-align: center;
}

.fixes {
  display: grid;
  gap: 1.1em;
}

.fixes h3 {
  font-size: 1.6em;
  font-weight: 800;
}

.fixes ul {
  display: grid;
  gap: 1.1em;
}

.fixes li {
  display: grid;
  gap: 0.2em;
  padding-left: 1.2em;
  border-left: 0.3em solid var(--logo-orange);
}

.fixes__before {
  font-size: 1.05em;
  opacity: 0.72;
}

.fixes__after {
  font-size: 1.35em;
  font-weight: 800;
}

.route {
  display: flex;
  gap: 1.2em;
  align-items: center;
  font-size: 1.25em;
}

.route + .route {
  margin-top: -0.6em;
}

.route__when {
  align-self: center;
  min-width: 10em;
  text-align: center;
}

.route b {
  font-weight: 800;
}

.route small {
  margin-left: 1em;
  font-size: 0.85em;
  opacity: 0.72;
}

.talk {
  display: grid;
  gap: 0.8em;
  justify-items: start;
  font-size: 1.3em;
}

.talk__label {
  font-size: 0.9em;
  font-weight: 800;
}

.talk p {
  padding: 0.8em 1.3em;
  font-weight: 600;
  background-color: var(--color-card);
  border-radius: 0.3em 1.4em 1.4em;
  box-shadow: var(--card-shadow);
}

.talk p b {
  margin-right: 0.8em;
}

.talk .talk__mine {
  justify-self: end;
  background-color: color-mix(in srgb, var(--logo-orange) 24%, var(--color-card));
  border-radius: 1.4em 0.3em 1.4em 1.4em;
}
</style>
