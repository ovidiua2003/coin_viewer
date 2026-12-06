"""CoinViewer admin: local web app. Run with start.bat, then open http://localhost:8765"""
from __future__ import annotations

import json
import mimetypes
import os

# Windows can map .js to text/plain in the registry, which browsers refuse for module scripts.
# Set the types explicitly so the admin and the viewer preview always load.
for _ext, _type in {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
                    ".json": "application/json", ".webp": "image/webp", ".svg": "image/svg+xml",
                    ".html": "text/html"}.items():
    mimetypes.add_type(_type, _ext)
import shutil
import tempfile

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import ai, color, config, crop, history, numista, phone, publish, store, textures

app = FastAPI(title="CoinViewer admin")
phone.install(app)  # phone capture page + PIN guard for other devices
os.makedirs(config.ITEMS_DIR, exist_ok=True)


def cfg():
    return config.load()


@app.exception_handler(RuntimeError)
async def runtime_error(_, exc: RuntimeError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# ---------- helpers ----------
def item_path(item, *parts):
    return os.path.join(store.item_dir(item["id"]), *parts)


def with_urls(item: dict) -> dict:
    """Item plus browser URLs for its files."""
    out = json.loads(json.dumps(item))
    v = str(int(item.get("updated", 0)))
    out["urls"] = {
        "photos": {s: f"/media/{item['id']}/{p['file']}" for s, p in item.get("photos", {}).items()},
        "crops": {s: f"/media/{item['id']}/crop_{s}.jpg?v={v}" for s in item.get("crop", {})},
        "raw": {},
    }
    for s in item.get("crop", {}):
        raw = item_path(item, f"crop_{s}_raw.jpg")
        if not os.path.exists(raw):  # items made before colour correction existed
            try:
                spec = item["crop"][s]
                textures.preview_jpeg(crop.crop(crop.read(item_path(item, item["photos"][spec.get("source", s)]["file"])), spec), raw, 600)
            except Exception:
                continue
        out["urls"]["raw"][s] = f"/media/{item['id']}/crop_{s}_raw.jpg?v={v}"
    out["adjust"] = {s: color.clean(a) for s, a in item.get("adjust", {}).items()}
    out["preview"] = publish.to_viewer(item, publish.local_url)
    out["changed"] = item.get("public") and item.get("published_hash") != publish.fingerprint(item)
    return out


def process_side(item: dict, side: str) -> None:
    """Crop one side with its current spec and regenerate its textures."""
    spec = item["crop"][side]
    img = crop.read(item_path(item, item["photos"][spec.get("source", side)]["file"]))
    cut = crop.crop(img, spec)
    textures.preview_jpeg(cut, item_path(item, f"crop_{side}_raw.jpg"), 600)  # before colour correction, for the live preview
    cut = color.apply(cut, item.get("adjust", {}).get(side))
    out_dir = item_path(item, "out")
    for name in (item.get("images", {}).get(side) or {}).values():  # remove stale local files
        p = os.path.join(out_dir, name)
        if name and os.path.exists(p) and name not in item.get("uploaded", []):
            os.remove(p)
    if item["kind"] == "coin":
        t = textures.coin_textures(cut, out_dir, side, item["render"].get("reliefDetail", "soft"))
        if side == "front":
            item["render"]["edgeColor"] = t.pop("edgeColor")
        else:
            t.pop("edgeColor")
    else:
        t = textures.note_textures(cut, out_dir, side)
        if side == "front":
            item["aspect"] = t["aspect"]
        t.pop("aspect")
    item.setdefault("images", {})[side] = t
    textures.preview_jpeg(cut, item_path(item, f"crop_{side}.jpg"))


def save_upload(up: UploadFile, item: dict, side: str) -> None:
    with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(up.filename or "")[1]) as tmp:
        shutil.copyfileobj(up.file, tmp)
    try:
        name = f"orig_{side}.jpg"
        w, h = crop.load_oriented(tmp.name, item_path(item, name))
    finally:
        os.unlink(tmp.name)
    item["photos"][side] = {"file": name, "w": w, "h": h}


# ---------- status ----------
@app.get("/api/status")
def api_status():
    c = cfg()
    return {"ollama": ai.status(c), "numista": numista.status(c), "bucket": publish.status(c), "git": publish.git_status(),
            "site": c["site"], "models": {"vision": c["ollama"]["vision_model"], "text": c["ollama"]["text_model"]}}


# ---------- items ----------
@app.get("/api/items")
def list_items():
    return [with_urls(i) for i in store.all_items()]


@app.get("/api/items/{item_id}")
def get_item(item_id: str):
    try:
        return with_urls(store.get(item_id))
    except FileNotFoundError:
        raise HTTPException(404, "No such item")


@app.post("/api/items")
def create_item(kind: str = Form(...), front: UploadFile = File(...), back: UploadFile | None = File(None)):
    """Upload one photo (both sides in it) or two photos (one per side). Auto-detects and crops."""
    if kind not in ("coin", "note"):
        raise HTTPException(400, "kind must be coin or note")
    item = store.create(kind)
    try:
        save_upload(front, item, "front")
        if back is not None and back.filename:
            save_upload(back, item, "back")
            for side in ("front", "back"):
                spec = crop.detect(crop.read(item_path(item, item["photos"][side]["file"])), kind, 1)[0]
                spec["source"] = side
                item["crop"][side] = spec
        else:
            found = crop.detect(crop.read(item_path(item, item["photos"]["front"]["file"])), kind, 2)
            item["crop"]["front"] = {**found[0], "source": "front"}
            if len(found) > 1:
                item["crop"]["back"] = {**found[1], "source": "front"}
        for side in list(item["crop"]):
            process_side(item, side)
        store.save(item)
    except Exception:
        store.save(item)
        raise
    return with_urls(item)


@app.post("/api/items/{item_id}/photo/{side}")
def replace_photo(item_id: str, side: str, photo: UploadFile = File(...)):
    item = store.get(item_id)
    save_upload(photo, item, side)
    spec = crop.detect(crop.read(item_path(item, item["photos"][side]["file"])), item["kind"], 1)[0]
    item["crop"][side] = {**spec, "source": side}
    process_side(item, side)
    store.save(item)
    return with_urls(item)


@app.post("/api/items/{item_id}/crop/{side}")
def set_crop(item_id: str, side: str, spec: dict = Body(...)):
    item = store.get(item_id)
    if "source" not in spec:
        spec["source"] = item["crop"].get(side, {}).get("source", side)
    if spec["source"] not in item["photos"]:
        raise HTTPException(400, "No photo for that side yet")
    item["crop"][side] = spec
    process_side(item, side)
    store.save(item)
    return with_urls(item)


@app.post("/api/items/{item_id}/adjust/{side}")
def set_adjust(item_id: str, side: str, body: dict = Body(...)):
    """Colour correction for one side. body: warmth, tint, exposure, contrast, saturation, both (bool)."""
    item = store.get(item_id)
    if side not in item["crop"]:
        raise HTTPException(400, "No photo for that side")
    a = color.clean(body)
    sides = [side] + ([o for o in ("front", "back") if o != side and o in item["crop"]] if body.get("both") else [])
    for s in sides:
        item.setdefault("adjust", {})[s] = a
        process_side(item, s)
    store.save(item)
    return with_urls(item)


@app.post("/api/items/{item_id}/swap")
def swap_sides(item_id: str):
    item = store.get(item_id)
    for key in ("crop", "images", "adjust"):
        d = item.get(key, {})
        d["front"], d["back"] = d.get("back"), d.get("front")
        item[key] = {k: v for k, v in d.items() if v}
    for suffix in ("", "_raw"):
        f, b, tmp = item_path(item, f"crop_front{suffix}.jpg"), item_path(item, f"crop_back{suffix}.jpg"), item_path(item, "crop_tmp.jpg")
        if os.path.exists(f):
            os.replace(f, tmp)
        if os.path.exists(b):
            os.replace(b, f)
        if os.path.exists(tmp):
            os.replace(tmp, b)
    if "front" in item["crop"]:
        process_side(item, "front")  # aspect (notes) and edge colour (coins) come from the front
    store.save(item)
    return with_urls(item)


def regenerate_relief(item: dict, detail: str) -> None:
    """Rebuild the relief (normal) maps of a coin from its colour textures."""
    out_dir = item_path(item, "out")
    for side, imgs in item.get("images", {}).items():
        if not imgs or not imgs.get("full"):
            continue
        bgr = crop.read(os.path.join(out_dir, imgs["full"]))
        old = imgs.get("normal")
        imgs["normal"] = textures.relief_file(bgr, out_dir, side, detail)
        if old and old != imgs["normal"] and old not in item.get("uploaded", []) and os.path.exists(os.path.join(out_dir, old)):
            os.remove(os.path.join(out_dir, old))
    item["render"]["reliefDetail"] = detail


@app.post("/api/items/{item_id}/relief")
def set_relief(item_id: str, body: dict = Body(...)):
    """body: {"detail": "soft"|"medium"|"fine", "resetStrength": bool}"""
    item = store.get(item_id)
    if item["kind"] != "coin":
        raise HTTPException(400, "Only coins have relief")
    detail = body.get("detail", "soft")
    if detail not in textures.RELIEF_DETAIL:
        raise HTTPException(400, "detail must be soft, medium or fine")
    regenerate_relief(item, detail)
    if body.get("resetStrength"):
        item["render"]["relief"] = 1.0
    store.save(item)
    return with_urls(item)


@app.put("/api/items/{item_id}")
def update_item(item_id: str, patch: dict = Body(...)):
    item = store.get(item_id)
    for key in ("fields", "render", "history"):
        if key in patch and isinstance(patch[key], dict):
            item[key].update(patch[key])
    if "public" in patch:
        item["public"] = bool(patch["public"])
    store.save(item)
    return with_urls(item)


@app.delete("/api/items/{item_id}")
def delete_item(item_id: str):
    store.trash(item_id)
    return {"ok": True}


# ---------- AI + catalogue ----------
@app.post("/api/items/{item_id}/identify")
def identify(item_id: str):
    c, item = cfg(), store.get(item_id)
    paths = [item_path(item, "out", item["images"][s]["full"]) for s in ("front", "back") if item.get("images", {}).get(s)]
    if not paths:
        raise HTTPException(400, "Upload a photo first")
    clues = ai.identify(c, item["kind"], paths)
    cands = []
    note = ""
    if c["numista"].get("api_key"):
        try:
            cands = numista.candidates(c, clues, item["kind"])
        except Exception as e:
            note = f"Numista search failed: {e}"
    else:
        note = "Add a Numista API key to get catalogue matches."
    item["ai"] = {"clues": clues, "candidates": cands}
    f = item["fields"]  # pre-fill empty fields from what the AI read
    for k, v in (("country", clues.get("country")), ("denom", clues.get("denomination")), ("year", clues.get("year"))):
        if v and not f.get(k):
            f[k] = str(v)
    if not f.get("name") and clues.get("denomination"):
        f["name"] = str(clues["denomination"])
    m = clues.get("material_guess")
    if item["kind"] == "coin" and m in ("gold", "silver", "bronze", "brass", "cupronickel", "aluminium", "bimetal"):
        item["render"]["metal"] = m
    store.save(item)
    out = with_urls(item)
    out["note"] = note
    return out


@app.get("/api/numista/search")
def numista_search(q: str, kind: str = "coin"):
    return numista.search(cfg(), q, kind)


@app.post("/api/items/{item_id}/numista/{type_id}")
def use_numista(item_id: str, type_id: int):
    c, item = cfg(), store.get(item_id)
    t = numista.get_type(c, type_id)
    fields = numista.fields_from_type(t, item["kind"])
    yr = fields.pop("year_range", "")
    if not item["fields"].get("year"):
        item["fields"]["year"] = yr.split("-")[0] if yr else ""
    item["fields"].update({k: v for k, v in fields.items() if v not in ("", None)})
    if item["kind"] == "coin":
        item["render"].update(numista.render_hints(t))
    store.save(item)
    return with_urls(item)


@app.post("/api/items/{item_id}/history")
def draft_history(item_id: str):
    c, item = cfg(), store.get(item_id)
    item["history"] = history.draft(c, item)
    store.save(item)
    return with_urls(item)


# ---------- publish ----------
@app.post("/api/publish")
def do_publish():
    return {"log": publish.run(cfg())}


@app.get("/api/preview-collection")
def preview_collection():
    c = cfg()
    items = [i for i in store.all_items() if i.get("images")]
    return {"title": c["site"]["title"] + " (preview)", "subtitle": "Local preview of all items, published or not",
            "items": [publish.to_viewer(i, publish.local_url) for i in items]}


# ---------- static ----------
app.mount("/media", StaticFiles(directory=config.ITEMS_DIR), name="media")
app.mount("/viewer", StaticFiles(directory=config.VIEWER_DIR, html=True), name="viewer")
app.mount("/ui", StaticFiles(directory=config.UI_DIR), name="ui")


@app.get("/")
def index():
    return FileResponse(os.path.join(config.UI_DIR, "index.html"))
