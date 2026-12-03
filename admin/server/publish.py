"""Publish: upload textures to the Google Cloud bucket, write viewer/data/collection.json, git push.

Originals never leave your PC; only the web-ready textures in each item's out/ folder are uploaded.
"""
from __future__ import annotations

import json
import os
import subprocess

from . import config, store

VIEWER_FIELDS = ["name", "country", "year", "denom", "comp", "diam", "weight", "thickness", "edge",
                 "mintage", "issuer", "size", "serial", "catalogue", "numista_url"]


def to_viewer(item: dict, url_for) -> dict:
    """Convert an admin item to the public collection.json shape. url_for(item_id, filename) -> URL."""
    f = item["fields"]
    out = {"id": item["id"], "kind": item["kind"]}
    for k in VIEWER_FIELDS:
        v = f.get(k)
        if v not in (None, ""):
            out[k] = v
    try:
        out["year"] = int(str(f.get("year", "")).strip()[:4])
    except ValueError:
        pass
    out["history"] = item["history"].get("paragraphs", [])
    out["sources"] = [s for s in item["history"].get("sources", []) if s.get("url")]
    if f.get("numista_url"):
        out["sources"] = out["sources"] + ([] if any(s["url"] == f["numista_url"] for s in out["sources"]) else [{"title": "Numista", "url": f["numista_url"]}])
    out["images"] = {side: {k: url_for(item["id"], name) for k, name in imgs.items() if name}
                     for side, imgs in item.get("images", {}).items()}
    if item.get("aspect"):
        out["aspect"] = item["aspect"]
    r = dict(item["render"])
    if item["kind"] == "coin" and r.get("thickMm"):  # 3D thickness from millimetres and the diameter
        try:
            diam = float(str(f.get("diam") or "").replace(",", ".")) or 25.0
        except ValueError:
            diam = 25.0
        r["thick"] = round(2 * float(r["thickMm"]) / diam, 4)
    out["render"] = r
    return out


def local_url(item_id: str, name: str) -> str:
    return f"/media/{item_id}/out/{name}"


def fingerprint(item: dict) -> str:
    return json.dumps(to_viewer(item, local_url), sort_keys=True, ensure_ascii=False)


def status(cfg: dict) -> dict:
    g = cfg["gcs"]
    if not g["bucket"]:
        return {"ok": False, "msg": "No bucket set in config.toml"}
    if not g["credentials_file"] or not os.path.exists(g["credentials_file"]):
        return {"ok": False, "msg": "Service-account key file not found"}
    try:
        from google.cloud import storage  # noqa: F401
    except ImportError:
        return {"ok": False, "msg": "google-cloud-storage not installed (rerun start.bat)"}
    return {"ok": True, "msg": f"Bucket {g['bucket']}"}


def git_status() -> dict:
    if not os.path.isdir(os.path.join(config.REPO_DIR, ".git")):
        return {"ok": False, "msg": "Folder is not a git repo yet (see README)"}
    return {"ok": True, "msg": "Git repo found"}


def _git(*args) -> str:
    r = subprocess.run(["git", *args], cwd=config.REPO_DIR, capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0 and "nothing to commit" not in out:
        raise RuntimeError(f"git {' '.join(args)} failed: {out}")
    return out


def run(cfg: dict) -> list[str]:
    log = []
    g = cfg["gcs"]
    items = [i for i in store.all_items() if i.get("public") and i.get("images")]
    st = status(cfg)
    if not st["ok"]:
        raise RuntimeError(st["msg"])
    from google.cloud import storage
    client = storage.Client.from_service_account_json(g["credentials_file"])
    bucket = client.bucket(g["bucket"])
    base = g["public_base_url"].rstrip("/") + "/" + g["prefix"]

    for item in items:
        uploaded = set(item.get("uploaded", []))
        n = 0
        for imgs in item.get("images", {}).values():
            for name in imgs.values():
                if not name or name in uploaded:
                    continue
                path = os.path.join(store.item_dir(item["id"]), "out", name)
                blob = bucket.blob(f"{g['prefix']}{item['id']}/{name}")
                blob.cache_control = "public, max-age=31536000, immutable"  # names are content-hashed
                blob.upload_from_filename(path, content_type="image/webp")
                uploaded.add(name); n += 1
        item["uploaded"] = sorted(uploaded)
        item["published_hash"] = fingerprint(item)
        store.save(item)
        log.append(f"{item['fields'].get('name') or item['id']}: {n} new image(s) uploaded")

    items.sort(key=lambda i: (str(i["fields"].get("year", "")), i["fields"].get("name", "")))
    collection = {
        "title": cfg["site"]["title"], "subtitle": cfg["site"]["subtitle"],
        "items": [to_viewer(i, lambda iid, name: f"{base}{iid}/{name}") for i in items],
    }
    path = os.path.join(config.VIEWER_DIR, "data", "collection.json")
    # newline="\n": same bytes on Windows and in git, so git only sees real changes
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(collection, f, ensure_ascii=False, indent=1)
        f.write("\n")
    log.append(f"collection.json written with {len(items)} item(s)")
    drafts = [i for i in store.all_items() if not i.get("public")]
    if drafts:
        names = ", ".join((i["fields"].get("name") or "Untitled") + (f" ({i['fields']['year']})" if i["fields"].get("year") else "") for i in drafts)
        log.append(f"Not included, still drafts: {names}. Tick 'Show on the public site' on each, then publish again.")

    if cfg["publish"].get("git_push", True):
        if not git_status()["ok"]:
            log.append("Skipped git push: this folder is not a git repo yet.")
        else:
            _git("add", "viewer/data/collection.json")
            out = _git("commit", "-m", f"Update collection ({len(items)} items)")
            if "nothing to commit" in out:
                log.append("No changes to commit.")
            else:
                _git("push", "origin", cfg["publish"].get("branch", "main"))
                log.append("Pushed to GitHub. The site updates in a minute or two.")
    return log
