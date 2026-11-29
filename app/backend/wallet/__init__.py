from fastapi import APIRouter
from . import auth, profile, inbox, loans, recipients, transfers
from .runtime import WalletContext


def create_router(wallet, *, application=None):
    router = APIRouter(prefix="/api/khach")
    for feature in (auth, profile, inbox, loans, recipients, transfers):
        feature.register(router, wallet)
    if application is not None:
        from app.backend.chat.routes import register as register_chat
        register_chat(router, wallet, application)
    return router


__all__ = ["WalletContext", "create_router"]
