from fastapi import HTTPException, Request, Response
from app import security
from .schemas import LoginIn


def register(router, wallet):
    @router.post("/login")
    def login(body: LoginIn, request: Request, response: Response):
        rows = wallet.tools.q(
            "SELECT pin_salt, pin_hash FROM khach_accounts WHERE phone=?", body.phone
        )
        if not rows or not security.check_pin(body.pin, rows[0]["pin_salt"], rows[0]["pin_hash"]):
            raise HTTPException(401, "SĐT hoặc PIN không đúng")
        response.set_cookie(
            security.KHACH_COOKIE,
            security.make_khach_token(body.phone),
            max_age=security.KHACH_TTL,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
        )
        return {"ok": True}

    @router.post("/logout")
    def logout(response: Response):
        response.delete_cookie(security.KHACH_COOKIE)
        return {"ok": True}
