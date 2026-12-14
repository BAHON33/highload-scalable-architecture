"""Optional control-plane authentication; localhost demo works without a token."""
import hmac
import os

from fastapi import HTTPException

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")


def validate_environment():
    if os.getenv("APP_ENV", "development") == "production" and len(ADMIN_TOKEN) < 24:
        raise RuntimeError("Production requires ADMIN_TOKEN with at least 24 characters")


def require_admin(request):
    if ADMIN_TOKEN and not hmac.compare_digest(request.headers.get("x-admin-token", ""), ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Требуется токен администратора")


def admin_headers():
    return {"X-Admin-Token": ADMIN_TOKEN} if ADMIN_TOKEN else {}
