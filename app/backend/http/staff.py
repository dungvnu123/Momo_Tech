from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app import db
from app.security import COOKIE as WEB_COOKIE, TTL as WEB_TTL, make_token
from app.backend.staff.accounts import authenticate, public_user
from app.backend.staff.sessions import COOKIE, TTL, current_user, make_session


class StaffLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


def register(app, store, adapter, metadata):
    @app.post("/api/staff/login", tags=["staff"])
    def login(body: StaffLogin, request: Request, response: Response):
        if not db.has_table(store.db, "staff_users"):
            raise HTTPException(503, "Chưa nâng cấp schema xác minh")
        user = authenticate(store, body.username, body.password)
        policy = request.app.state.web_security
        secure = request.url.scheme == "https" or policy.behind_proxy
        response.set_cookie(
            COOKIE,
            make_session(user, policy.secret),
            max_age=TTL,
            httponly=True,
            samesite="strict",
            secure=secure,
        )
        response.set_cookie(
            WEB_COOKIE,
            make_token(secret=policy.secret),
            max_age=WEB_TTL,
            httponly=True,
            samesite="strict",
            secure=secure,
        )
        return {"user": public_user(user)}

    @app.get("/api/staff/me", tags=["staff"])
    def me(request: Request):
        try:
            user = current_user(request, store)
        except HTTPException as error:
            if error.status_code == 401:
                return {"user": None}
            raise
        return {"user": public_user(user)}

    @app.post("/api/staff/logout", tags=["staff"])
    def logout(request: Request, response: Response):
        try:
            user = current_user(request, store)
        except HTTPException:
            user = None
        if user:
            store.run(
                "UPDATE staff_users SET session_version=session_version+1 WHERE user_id=?",
                user["user_id"],
            )
        response.delete_cookie(COOKIE)
        response.delete_cookie(WEB_COOKIE)
        return {"ok": True}
