"""End of a golden bell event: final scores, ranks and eliminations in one transaction.

04-api.md §4 `kind=end` step 3 + D45 N1:
- ``final_score = (z + 10^7 - 1) // 10^7``, ``total_latency_ms = final_score * 10^7 - z``
  from ``gb:{id}:board`` (a participant missing from board = 0), competition ranks
  (1, 2, 2, 4) over every DB participant (spectators included, 0 points),
  ``eliminated_at_seq`` from ``gb:{id}:eliminated`` (spectators / survivors: null).
- the same transaction sets ``gb_events.status = 'ended'`` and
  ``finalized_at = COALESCE(finalized_at, now())``. The event row is locked (FOR UPDATE) so
  two workers never interleave; once ``finalized_at`` is set the participants are not
  recomputed (a retry writes the same values, and the Redis keys may already be expiring).
"""

import logging
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common import golden_bell as gb
from campus_common.models import GbEvent, GbParticipant, GbQuestion

logger = logging.getLogger("app.golden_bell.finalize")

_UPDATE_PARTICIPANTS = text(
    """
    UPDATE gb_participants AS p
       SET final_score = t.score,
           total_latency_ms = t.total,
           final_rank = t.rank,
           eliminated_at_seq = t.elim,
           updated_at = now()
      FROM unnest(
             CAST(:ids AS bigint[]), CAST(:scores AS integer[]), CAST(:totals AS bigint[]),
             CAST(:ranks AS integer[]), CAST(:elims AS integer[])
           ) AS t(id, score, total, rank, elim)
     WHERE p.id = t.id AND p.event_id = :event_id
    """
)

_MARK_FINALIZED = text(
    """
    UPDATE gb_events
       SET status = 'ended', finalized_at = COALESCE(finalized_at, now()), updated_at = now()
     WHERE id = :event_id
    """
)


@dataclass(frozen=True)
class FinalizeResult:
    found: bool  # the gb_events row exists
    recomputed: bool  # participants were written now (False: already finalized before)
    participants: int
    question_count: int


def _seq_or_none(raw: str | None) -> int | None:
    if raw is None or not raw.isascii() or not raw.isdigit() or len(raw) > 9:
        return None
    return int(raw)


async def finalize_event(session: AsyncSession, redis: Redis, event_id: int) -> FinalizeResult:
    """Run the final transaction (commits). Safe to call again (idempotent)."""
    k = gb.GbKeys(event_id)
    event = (
        await session.execute(select(GbEvent).where(GbEvent.id == event_id).with_for_update())
    ).scalar_one_or_none()
    if event is None:
        await session.rollback()
        return FinalizeResult(found=False, recomputed=False, participants=0, question_count=0)
    question_count = int(
        await session.scalar(
            select(func.count()).select_from(GbQuestion).where(GbQuestion.event_id == event_id)
        )
        or 0
    )
    pids = list(
        (
            await session.scalars(
                select(GbParticipant.id)
                .where(GbParticipant.event_id == event_id)
                .order_by(GbParticipant.id)
            )
        ).all()
    )
    recomputed = event.finalized_at is None
    if recomputed and pids:
        board = {
            member: score for member, score in await redis.zrange(k.board, 0, -1, withscores=True)
        }
        eliminated = await redis.hgetall(k.eliminated)
        if not board:
            logger.warning("gb event=%s finalize: board is empty or missing", event_id)
        z_of = {pid: board.get(str(pid)) for pid in pids}
        ranks = gb.competition_ranks(z_of.items())
        decoded = [gb.decode_board_score(z_of[pid]) for pid in pids]
        await session.execute(
            _UPDATE_PARTICIPANTS,
            {
                "event_id": event_id,
                "ids": pids,
                "scores": [score for score, _total in decoded],
                "totals": [total for _score, total in decoded],
                "ranks": [ranks[pid] for pid in pids],
                "elims": [_seq_or_none(eliminated.get(str(pid))) for pid in pids],
            },
        )
    await session.execute(_MARK_FINALIZED, {"event_id": event_id})
    await session.commit()
    return FinalizeResult(
        found=True, recomputed=recomputed, participants=len(pids), question_count=question_count
    )
