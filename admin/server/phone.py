"""Phone capture: lets a phone on your home Wi-Fi photograph coins straight into the admin.

Safety:
- Requests from this PC itself are always allowed (the full admin).
- Requests from other devices may ONLY use the capture page: upload a new item, list recent
  captures, and undo a capture made in the last hour. Everything else (editing, publishing, settings) answers 403.
- Other devices must enter a PIN once; they then get a cookie. After 8 wrong PINs from one
  device, it is locked out for 10 minutes.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import socket
import time

from fastapi import APIRouter, Body, Request
from fastapi.responses import FileResponse, JSONResponse

from . import config, store

LOCAL = {"127.0.0.1", "::1", "localhost"}
COOKIE = "cv_phone"
router = APIRouter()
_fails: dict[str, list] = {}

# Paths another device may open without the PIN, and with it.
OPEN = [r"^/capture/?$", r"^/ui/capture[\w-]*\.(css|js)$", r"^/api/phone/unlock$", r"^/api/phone/me$", r"^/favicon\.ico$"]
WITH_PIN = [r"^/api/items$", r"^/api/items/[\w-]+$", r"^/api/phone/recent$", r"^/media/"]


def _read_or_create(name: str, make) -> str:
    path = os.path.join(config.DATA_DIR, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            v = f.read().strip()
            if v:
                return v
    os.makedirs(config.DATA_DIR, exist_ok=True)
    v = make()
    with open(path, "w", encoding="utf-8") as f:
        f.write(v)
    return v


def pin() -> str:
    p = str(config.load().get("phone", {}).get("pin", "") or "").strip()
    return p or _read_or_create("phone_pin.txt", lambda: f"{secrets.randbelow(900000) + 100000}")


def _token() -> str:
    salt = _read_or_create("phone_secret.txt", lambda: secrets.token_hex(16))
    return hashlib.sha256((salt + pin()).encode()).hexdigest()


def lan_ip() -> str:
    """This PC's address on the home network (no traffic is sent)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return socket.gethostbyname(socket.gethostname())


def is_local(request: Request) -> bool:
    return (request.client.host if request.client else "") in LOCAL


def install(app) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next):
        if is_local(request):
            return await call_next(request)
        path, method = request.url.path, request.method
        if any(re.match(p, path) for p in OPEN):
            return await call_next(request)
        if any(re.match(p, path) for p in WITH_PIN):
            # From the phone: create items, read media, delete only items it just made.
            if re.match(r"^/api/items/[\w-]+$", path) and method != "DELETE":
                return JSONResponse({"detail": "Not available from the phone"}, status_code=403)
            if re.match(r"^/api/items$", path) and method != "POST":
                return JSONResponse({"detail": "Not available from the phone"}, status_code=403)
            if secrets.compare_digest(request.cookies.get(COOKIE, ""), _token()):
                m = re.match(r"^/api/items/([\w-]+)$", path)
                if m:  # the phone may only undo a fresh capture that is not on the site
                    try:
                        it = store.get(m.group(1))
                    except FileNotFoundError:
                        return JSONResponse({"detail": "No such item"}, status_code=404)
                    if it.get("public") or time.time() - it.get("created", 0) > 3600:
                        return JSONResponse({"detail": "Only fresh captures can be undone from the phone"}, status_code=403)
                return await call_next(request)
            return JSONResponse({"detail": "PIN needed"}, status_code=401)
        return JSONResponse({"detail": "The full admin only opens on the PC itself. Use /capture on the phone."}, status_code=403)

    app.include_router(router)


@router.get("/capture")
def capture_page():
    return FileResponse(os.path.join(config.UI_DIR, "capture.html"))


@router.post("/api/phone/unlock")
def unlock(request: Request, body: dict = Body(...)):
    ip = request.client.host if request.client else "?"
    n, until = _fails.get(ip, [0, 0])
    if time.time() < until:
        return JSONResponse({"detail": "Too many wrong PINs. Try again in a few minutes."}, status_code=429)
    if not secrets.compare_digest(str(body.get("pin", "")).strip(), pin()):
        n += 1
        _fails[ip] = [0, time.time() + 600] if n >= 8 else [n, 0]
        return JSONResponse({"detail": "Wrong PIN"}, status_code=401)
    _fails.pop(ip, None)
    res = JSONResponse({"ok": True})
    res.set_cookie(COOKIE, _token(), max_age=60 * 60 * 24 * 180, httponly=True, samesite="strict")
    return res


@router.get("/api/phone/me")
def me(request: Request):
    ok = is_local(request) or secrets.compare_digest(request.cookies.get(COOKIE, ""), _token())
    return {"unlocked": ok}


@router.get("/api/phone/recent")
def recent():
    items = sorted(store.all_items(), key=lambda i: -i.get("created", 0))[:12]
    out = []
    for i in items:
        v = str(int(i.get("updated", 0)))
        out.append({"id": i["id"], "kind": i["kind"], "name": i["fields"].get("name", ""), "created": i.get("created", 0),
                    "crops": {s: f"/media/{i['id']}/crop_{s}.jpg?v={v}" for s in i.get("crop", {})}})
    return out


@router.get("/api/phone/info")
def info(request: Request):
    """For the PC admin: the address and PIN to use on the phone."""
    if not is_local(request):
        return JSONResponse({"detail": "PC only"}, status_code=403)
    return {"url": f"http://{lan_ip()}:8765/capture", "pin": pin()}
