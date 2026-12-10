"""Wiring of one Realtime server process: Redis, tick loop, building list, drain, routes."""

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI
from redis.asyncio import Redis

from app.campus.buildings import BuildingSlugs, DbSlugLoader, SlugLoader
from app.campus.presence import CampusPresence
from app.campus.router import build_campus_router
from app.golden_bell.hub import GoldenBellHub
from app.golden_bell.router import build_golden_bell_router
from app.logfilter import install_ws_log_filter
from app.settings import RealtimeConfig
from app.ws.lifecycle import install_sigterm_drain, new_instance_id, run_ticker
from app.ws.manager import ConnectionManager
from app.ws.stats import RealtimeStats
from campus_common import create_app, get_settings

logger = logging.getLogger(__name__)

HEALTH_PATH = "/rt/v1/health"
REDIS_SOCKET_TIMEOUT_SEC = 2.0


class Runtime:
    def __init__(
        self,
        config: RealtimeConfig,
        *,
        redis_url: str,
        database_url: str | None,
        slug_loader: SlugLoader | None = None,
        instance_id: str | None = None,
        handle_sigterm: bool = True,
    ) -> None:
        self.config = config
        self.instance_id = instance_id or new_instance_id()
        self.stats = RealtimeStats()
        self.manager = ConnectionManager(config, self.stats)
        self.presence = CampusPresence(
            instance_id=self.instance_id, config=config, manager=self.manager
        )
        self.golden_bell = GoldenBellHub(
            instance_id=self.instance_id, config=config, redis_url=redis_url
        )
        self._redis_url = redis_url
        self._database_url = database_url
        self._slug_loader = slug_loader
        self._db_loader: DbSlugLoader | None = None
        self.slugs = BuildingSlugs(None, load_timeout_sec=config.slug_load_timeout_sec)
        self._handle_sigterm = handle_sigterm
        self._uninstall_sigterm = lambda: None
        self.redis: Redis | None = None
        self.ticker_task: asyncio.Task[None] | None = None
        self._slug_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self.redis = Redis.from_url(
            self._redis_url,
            decode_responses=True,
            socket_timeout=REDIS_SOCKET_TIMEOUT_SEC,
            socket_connect_timeout=REDIS_SOCKET_TIMEOUT_SEC,
        )
        self.presence.bind(self.redis)
        self.golden_bell.bind(self.redis)
        self.golden_bell.start()
        loader = self._slug_loader
        if loader is None and self._database_url:
            self._db_loader = DbSlugLoader(self._database_url)
            loader = self._db_loader
        if loader is None:
            logger.warning("DATABASE_URL is not set: every building_slug counts as outside")
        self.slugs.loader = loader
        await self.slugs.refresh()
        self.ticker_task = asyncio.create_task(
            run_ticker(self.config.tick_sec, [self.presence.tick, self.golden_bell.tick]),
            name="rt-ticker",
        )
        self._slug_task = asyncio.create_task(
            self.slugs.run(self.config.slug_refresh_sec), name="rt-buildings"
        )
        if self._handle_sigterm:
            self._uninstall_sigterm = install_sigterm_drain(asyncio.get_running_loop(), self.drain)
        logger.info(
            "realtime instance %s started (pid=%d, max_connections_per_ip=%d)",
            self.instance_id,
            os.getpid(),
            self.config.max_connections_per_ip,
        )

    async def drain(self) -> None:
        """SIGTERM: refuse new handshakes, close everyone with 1012, then leave the sum."""
        await self.manager.drain()
        await self._stop_loops()
        await self._leave_presence()

    async def stop(self) -> None:
        self._uninstall_sigterm()
        self.manager.draining = True
        await self._stop_loops()
        await self._leave_presence()
        if self.redis is not None:
            await self.redis.aclose()
            self.redis = None
        if self._db_loader is not None:
            await self._db_loader.close()
            self._db_loader = None
        logger.info("realtime instance %s stopped", self.instance_id)

    async def _stop_loops(self) -> None:
        tasks = [task for task in (self.ticker_task, self._slug_task) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.ticker_task = None
        self._slug_task = None
        await self.golden_bell.stop()

    async def _leave_presence(self) -> None:
        try:
            await self.presence.remove_self()
        except Exception as exc:  # the window drops us anyway
            logger.warning("could not remove presence entry (%s)", type(exc).__name__)


_FROM_SETTINGS: Any = object()


def build_app(
    *,
    config: RealtimeConfig | None = None,
    redis_url: str | None = None,
    database_url: str | None = _FROM_SETTINGS,
    slug_loader: SlugLoader | None = None,
    instance_id: str | None = None,
    handle_sigterm: bool = True,
) -> FastAPI:
    """Realtime app. Arguments default to settings; tests pass short timings and test stores."""
    settings = get_settings()
    if database_url is _FROM_SETTINGS:
        configured = settings.database_url
        database_url = configured.get_secret_value() if configured is not None else None
    runtime = Runtime(
        config or RealtimeConfig.from_settings(settings),
        redis_url=redis_url or settings.redis_url.get_secret_value(),
        database_url=database_url,
        slug_loader=slug_loader,
        instance_id=instance_id,
        handle_sigterm=handle_sigterm,
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = create_app(
        "realtime",
        health_path=HEALTH_PATH,
        lifespan=lifespan,
        title="CS Campus Realtime Service",
    )
    install_ws_log_filter()  # after create_app (it resets logging)
    app.include_router(build_campus_router(runtime.manager, runtime.presence, runtime.slugs))
    app.include_router(build_golden_bell_router(runtime.manager, runtime.golden_bell))
    app.state.rt = runtime
    return app
