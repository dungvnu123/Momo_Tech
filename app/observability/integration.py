"""Application-local lifecycle for optional usage metadata persistence."""
import asyncio
import logging
from contextlib import asynccontextmanager

from app.services.llm_usage import _safe_log


def install_usage_lifespan(application):
    previous = application.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        store = app.state.ai_usage_store
        if store is not None:
            try:
                await asyncio.to_thread(store.start)
            except Exception:
                _safe_log(logging.WARNING, {"event": "llm_usage_storage_start_failed"})
        try:
            async with previous(app) as state:
                yield state
        finally:
            if store is not None:
                try:
                    await asyncio.to_thread(store.close)
                except Exception:
                    _safe_log(logging.WARNING, {"event": "llm_usage_storage_close_failed"})

    application.router.lifespan_context = lifespan
