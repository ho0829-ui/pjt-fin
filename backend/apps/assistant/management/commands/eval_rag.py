from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.assistant import evals, proxy, rag
from apps.assistant.chat import normalize_question
from apps.assistant.models import RagChunk
from apps.common.exceptions import ApiError
from apps.labs.models import Experiment, ExperimentStatus

SEARCH_LIMIT = 5  # chat.prepare_ta_chat이 쓰는 값과 같다.


class Command(BaseCommand):
    help = "조교 RAG 검색을 평가 세트로 잰다. DB에 쓰지 않는다 (06-ai.md §5)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="질문별 상위 5개까지 JSON으로 출력한다.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        del args
        questions = evals.load_questions()
        self._check_published(questions)

        embeddings, embed_model, skip_reason = self._embed(questions)
        modes = ["keyword"] if skip_reason else ["hybrid", "keyword"]
        results = {
            mode: [
                self._run(
                    question,
                    mode=mode,
                    embedding=embeddings[index] if mode == "hybrid" else None,
                    embed_model=embed_model if mode == "hybrid" else None,
                )
                for index, question in enumerate(questions)
            ]
            for mode in modes
        }
        summaries = {mode: self._summaries(rows) for mode, rows in results.items()}

        if options["as_json"]:
            payload = {
                "embed_model": embed_model,
                "hybrid_skipped": skip_reason,
                "summary": {
                    mode: {name: asdict(summary) for name, summary in groups.items()}
                    for mode, groups in summaries.items()
                },
                "results": results,
            }
            self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
            return

        if skip_reason:
            self.stdout.write(f"hybrid는 재지 않았어요: {skip_reason}")
        for mode in modes:
            self._print_mode(mode, results[mode], summaries[mode])

    def _check_published(self, questions: list[evals.EvalQuestion]) -> None:
        needed = {q.experiment for q in questions}
        needed |= {slug for q in questions for slug, _ in q.answers}
        published = set(
            Experiment.objects.filter(
                slug__in=needed, status=ExperimentStatus.PUBLISHED
            ).values_list("slug", flat=True)
        )
        if missing := sorted(needed - published):
            raise CommandError(
                f"공개 상태가 아닌 실험이 있어요: {', '.join(missing)}. "
                "sync_content와 embed_content를 먼저 실행하세요."
            )
        chunked = set(
            RagChunk.objects.filter(experiment__slug__in=needed).values_list(
                "experiment__slug", flat=True
            )
        )
        if unchunked := sorted(needed - chunked):
            raise CommandError(
                f"청크가 없는 실험이 있어요: {', '.join(unchunked)}. "
                "embed_content를 먼저 실행하세요."
            )

    def _embed(
        self, questions: list[evals.EvalQuestion]
    ) -> tuple[list[list[float]], str | None, str | None]:
        """질문 벡터를 한 번에 만든다. hybrid를 잴 수 없으면 그 이유를 돌려준다."""
        if settings.LLM_MODE != "live":
            return [], None, "LLM_MODE가 live가 아니에요. 가짜 벡터로는 점수를 내지 않아요."
        texts = [normalize_question(q.question) for q in questions]
        try:
            response = proxy.embed(texts, purpose="query")
        except ApiError as exc:
            raise CommandError(f"질문을 임베딩하지 못했어요: {exc.message}") from None
        model = str(response.get("model") or "")
        if model == "mock":
            return [], None, "ai-proxy가 mock이에요. 가짜 벡터로는 점수를 내지 않아요."
        vectors = response.get("vectors")
        if not model or not isinstance(vectors, list) or len(vectors) != len(texts):
            raise CommandError("임베딩 응답의 형식이 잘못됐어요.")
        # 다른 모델로 만든 청크는 벡터 검색에서 빠지므로, 남아 있으면 점수가 뜻을 잃는다.
        stale = (
            RagChunk.objects.filter(experiment__status=ExperimentStatus.PUBLISHED)
            .exclude(embed_model=model)
            .count()
        )
        if stale:
            return [], None, f"다른 모델로 만든 청크가 {stale}개 있어요. embed_content가 필요해요."
        return vectors, model, None

    def _run(
        self,
        question: evals.EvalQuestion,
        *,
        mode: str,
        embedding: list[float] | None,
        embed_model: str | None,
    ) -> dict[str, Any]:
        found = rag.search(
            normalize_question(question.question),
            experiment_slug=question.experiment,
            include_concepts=False,
            limit=SEARCH_LIMIT,
            query_embedding=embedding,
            embed_model=embed_model,
            allow_embed=False,
        )
        if found.mode != mode:
            raise CommandError(f"{question.id}: {mode}로 재려 했지만 {found.mode}로 검색됐어요.")
        ranked = [(hit.experiment_slug or "", hit.heading) for hit in found.hits]
        scored = question.kind != evals.KIND_UNCOVERED
        score = evals.score_question(ranked, question.answers) if scored else None
        return {
            "id": question.id,
            "kind": question.kind,
            "experiment": question.experiment,
            "question": question.question,
            "answers": [list(section) for section in question.answers],
            "rank": score.rank if score else None,
            "experiment_share": score.experiment_share if score else None,
            "top": [
                {"experiment": hit.experiment_slug, "heading": hit.heading, "score": hit.score}
                for hit in found.hits
            ],
        }

    def _summaries(self, rows: list[dict[str, Any]]) -> dict[str, evals.Summary]:
        kinds = [kind for kind in evals.KINDS if kind != evals.KIND_UNCOVERED]
        groups = {"all": kinds, **{kind: [kind] for kind in kinds}}
        return {
            name: evals.summarize(
                [
                    evals.QuestionScore(row["rank"], row["experiment_share"])
                    for row in rows
                    if row["kind"] in members
                ]
            )
            for name, members in groups.items()
        }

    def _print_mode(
        self, mode: str, rows: list[dict[str, Any]], summaries: dict[str, evals.Summary]
    ) -> None:
        self.stdout.write(f"\n[{mode}]")
        for name, s in summaries.items():
            self.stdout.write(
                f"  {name:<7} n={s.count:<3} Hit@1={s.hit_at_1:.2f}  Hit@5={s.hit_at_5:.2f}  "
                f"MRR={s.mrr:.2f}  정답 실험 비율={s.experiment_share:.2f}"
            )
        for row in rows:
            uncovered = row["kind"] == evals.KIND_UNCOVERED
            if row["rank"] is not None:
                continue
            label = "자료에 없는 질문(점수 제외)" if uncovered else "놓침"
            self.stdout.write(f"  {label}: {row['id']} ({row['experiment']}) {row['question']}")
            for slug, heading in row["answers"]:
                self.stdout.write(f"    정답: {slug} | {heading}")
            for rank, hit in enumerate(row["top"], start=1):
                self.stdout.write(f"    {rank}. {hit['experiment']} | {hit['heading']}")
