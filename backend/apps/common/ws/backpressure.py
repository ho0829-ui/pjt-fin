"""Slow-consumer backpressure detector and Twisted IPushProducer adapter (D42, D60)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from twisted.internet.interfaces import IPushProducer
from zope.interface import implementer

from apps.common.ws.codes import CLOSE_SLOW_CONSUMER, SLOW_CONSUMER

logger = logging.getLogger(__name__)

SLOW_CONSUMER_WINDOW_SEC = 5.0
SLOW_CONSUMER_ABORT_GRACE_SEC = 0.5


class SlowConsumerDetector:
    """Pure state machine: sustained send-buffer congestion >= threshold_sec triggers close.

    - ``on_paused()`` is idempotent while already paused (does not reset the timer).
    - ``on_resumed()`` clears the paused timestamp so transient spikes never accumulate.
    """

    def __init__(
        self,
        *,
        threshold_sec: float = SLOW_CONSUMER_WINDOW_SEC,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.threshold_sec = float(threshold_sec)
        self._clock = clock
        self._paused_since: float | None = None

    @property
    def is_paused(self) -> bool:
        return self._paused_since is not None

    def on_paused(self) -> bool:
        """Record transition into paused state; returns True iff this call started the timer."""
        if self._paused_since is not None:
            return False
        self._paused_since = self._clock()
        return True

    def on_resumed(self) -> bool:
        """Record buffer drained below threshold; returns True iff it was previously paused."""
        if self._paused_since is None:
            return False
        self._paused_since = None
        return True

    def elapsed_sec(self) -> float:
        if self._paused_since is None:
            return 0.0
        return max(0.0, self._clock() - self._paused_since)

    def is_exceeded(self) -> bool:
        return self._paused_since is not None and self.elapsed_sec() >= self.threshold_sec


@implementer(IPushProducer)
class SlowConsumerProducer:
    """Twisted streaming IPushProducer monitoring transport write-buffer backpressure.

    Registered via public ``protocol.registerProducer(producer, streaming=True)`` after setting
    public ``transport.bufferSize = RT_SEND_BUFFER_LIMIT_BYTES``. Twisted calls:
      - ``pauseProducing()`` whenever buffered unsent bytes exceed ``bufferSize``
      - ``resumeProducing()`` when the transport finishes draining its buffer
      - ``stopProducing()`` when the transport disconnects
    """

    def __init__(
        self,
        protocol: Any,
        *,
        call_later: Callable[[float, Callable[[], Any]], Any],
        threshold_sec: float = SLOW_CONSUMER_WINDOW_SEC,
        abort_grace_sec: float = SLOW_CONSUMER_ABORT_GRACE_SEC,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._protocol = protocol
        self._call_later = call_later
        self._abort_grace_sec = float(abort_grace_sec)
        self.detector = SlowConsumerDetector(threshold_sec=threshold_sec, clock=clock)
        self._timer: Any = None
        self._abort_timer: Any = None
        self._stopped: bool = False
        self.triggered: bool = False

    def pauseProducing(self) -> None:
        if self._stopped or self.triggered:
            return
        if self.detector.on_paused():
            self._timer = self._call_later(self.detector.threshold_sec, self._on_timeout)

    def resumeProducing(self) -> None:
        if self._stopped or self.triggered:
            return
        if self.detector.on_resumed():
            self._cancel_timer()

    def stopProducing(self) -> None:
        self._stopped = True
        self.detector.on_resumed()
        self._cancel_timer()
        self._cancel_abort_timer()

    def _cancel_timer(self) -> None:
        if self._timer is not None and getattr(self._timer, "active", lambda: False)():
            self._timer.cancel()
        self._timer = None

    def _cancel_abort_timer(self) -> None:
        if self._abort_timer is not None and getattr(self._abort_timer, "active", lambda: False)():
            self._abort_timer.cancel()
        self._abort_timer = None

    def _on_timeout(self) -> None:
        self._timer = None
        if self._stopped or not self.detector.is_paused:
            return
        self.triggered = True
        logger.warning(
            "slow consumer detected (paused >= %.1fs); closing with %d",
            self.detector.threshold_sec,
            CLOSE_SLOW_CONSUMER,
        )
        try:
            self._protocol.serverClose(code=CLOSE_SLOW_CONSUMER, reason=SLOW_CONSUMER.reason)
        except Exception as exc:
            logger.debug("slow consumer close frame skipped (%s)", type(exc).__name__)
        if self._abort_grace_sec <= 0:
            self._abort_connection()
        else:
            self._abort_timer = self._call_later(self._abort_grace_sec, self._abort_connection)

    def _abort_connection(self) -> None:
        self._abort_timer = None
        if self._stopped:
            return
        self._stopped = True
        try:
            self._protocol.dropConnection(abort=True)
        except Exception as exc:
            logger.debug("slow consumer dropConnection failed (%s)", type(exc).__name__)
