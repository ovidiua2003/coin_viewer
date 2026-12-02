"""Items are stored one folder each: admin/data/items/<id>/item.json plus its photos.

Plain JSON files keep things simple to back up (just copy admin/data) and easy to inspect.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import threading
import time

from . import config

_lock = threading.Lock()

NEW_ITEM = {
    "kind": "coin",
    "public": False,          # included in the public site on next publish
    "published_hash": "",     # fingerprint of what was last published
    "fields": {
        "name": "", "country": "", "year": "", "denom": "", "comp": "", "diam": "", "weight": "",
        "thickness": "", "edge": "", "mintage": "", "issuer": "", "size": "", "serial": "",
        "catalogue": "", "numista_id": "", "numista_url": "", "notes": "",
    },
    "history": {"paragraphs": [], "sources": []},
    "render": {"relief": 1.0, "metal": "silver", "edge": "reeded", "thick": 0.14, "align": "medal", "curl": 0.12, "edgeColor": "#bdbdbd", "exposure": 1.0},
    "photos": {},     # side -> {"file": "orig_front.jpg", "w":..., "h":...}
    "crop": {},       # side -> crop spec
    "images": {},     # side -> {"full","small","normal"} file names in out/
    "aspect": None,
    "ai": {},
}


def item_dir(item_id: str) -> str:
    return os.path.join(config.ITEMS_DIR, item_id)


def new_id() -> str:
    return time.strftime("%y%m%d") + "-" + secrets.token_hex(3)


def create(kind: str) -> dict:
    item = json.loads(json.dumps(NEW_ITEM))
    item["id"] = new_id()
    item["kind"] = kind
    item["created"] = item["updated"] = time.time()
    if kind == "note":
        item["render"]["metal"] = "paper"
    os.makedirs(os.path.join(item_dir(item["id"]), "out"), exist_ok=True)
    save(item)
    return item


def save(item: dict) -> dict:
    item["updated"] = time.time()
    path = os.path.join(item_dir(item["id"]), "item.json")
    with _lock:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(item, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    return item


def get(item_id: str) -> dict:
    with open(os.path.join(item_dir(item_id), "item.json"), encoding="utf-8") as f:
        return json.load(f)


def all_items() -> list[dict]:
    os.makedirs(config.ITEMS_DIR, exist_ok=True)
    out = []
    for name in os.listdir(config.ITEMS_DIR):
        p = os.path.join(config.ITEMS_DIR, name, "item.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                out.append(json.load(f))
    out.sort(key=lambda i: -i.get("updated", 0))
    return out


def trash(item_id: str) -> None:
    """Moves the item to admin/data/trash instead of deleting it."""
    dst = os.path.join(config.DATA_DIR, "trash")
    os.makedirs(dst, exist_ok=True)
    shutil.move(item_dir(item_id), os.path.join(dst, f"{item_id}-{int(time.time())}"))
