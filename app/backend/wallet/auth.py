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

    @router.get("/demo")
    def demo_accounts():
        """Tài khoản khách dùng thử — CHỈ khi bật DEMO_AUTOFILL=1 (thi/trình diễn, dữ liệu mô phỏng).
        Không bật → 404: không lộ tên, SĐT hay PIN khách nào."""
        import os
        if not security.DEMO_AUTOFILL:
            raise HTTPException(404, "Not Found")
        pin = os.environ.get("DEMO_PIN", "")
        rows = wallet.tools.q("SELECT * FROM khach_accounts ORDER BY balance")
        return [{"phone": r["phone"], "name": r["display_name"], "scenario": r.get("scenario"), **({"pin": pin} if pin else {})}
                for r in rows]

    @router.post("/logout")
    def logout(response: Response):
        response.delete_cookie(security.KHACH_COOKIE)
        return {"ok": True}
