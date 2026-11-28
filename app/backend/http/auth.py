from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.security import COOKIE, DEMO_AUTOFILL, TTL, check_password, make_token


class LoginIn(BaseModel):
    username: str = Field(default="", max_length=40, pattern=r"^[A-Za-z0-9_-]*$")   # trống = mật khẩu chung
    password: str = Field(min_length=1, max_length=200)


def register(app):
    policy = app.state.web_security

    @app.post("/api/login", tags=["auth"])
    def login(body: LoginIn, request: Request, response: Response):
        if body.username:
            from app.backend.staff import authenticate
            who = authenticate(getattr(app.state, "backend_tools", None), body.username, body.password)
            if who is None:
                raise HTTPException(401, "Sai tài khoản hoặc mật khẩu")
            token, out = make_token(secret=policy.secret, user=who["user"], role=who["role"]), who
        else:
            if not check_password(body.password, password=policy.password):
                raise HTTPException(401, "Sai mật khẩu")
            token, out = make_token(secret=policy.secret), {"user": "doi-rui-ro", "role": "admin"}
        response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https" or policy.behind_proxy)
        return {"ok": True, **out}

    @app.post("/api/logout", tags=["auth"])
    def logout(response: Response):
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/me", tags=["auth"])
    def me(request: Request):
        who = policy.actor(request)
        out = {"auth_required": bool(policy.password), "logged_in": policy.valid_session(request)}
        if who:   # ai đang thao tác + vai trò (giao diện ẩn nút không đủ quyền; backend vẫn tự kiểm tra)
            out.update(user=who["user"], role=who["role"])
        if DEMO_AUTOFILL:   # chế độ trình diễn: giao diện tự đăng nhập + ghi chú tài khoản dùng thử (KHÔNG bật khi chạy thật)
            from app.backend.staff import DEMO_STAFF
            out["demo_password"] = policy.password
            out["demo_accounts"] = [{"user": u, "name": n, "role": r} for u, n, r in DEMO_STAFF]
        return out
