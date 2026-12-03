"""Numista catalogue lookups (https://en.numista.com/api/). Needs a free API key in config.toml."""
from __future__ import annotations

import re

import requests

BASE = "https://api.numista.com/v3"


def _get(cfg: dict, path: str, **params) -> dict:
    key = cfg["numista"].get("api_key")
    if not key:
        raise RuntimeError("No Numista API key in config.toml")
    params.setdefault("lang", cfg["numista"].get("lang", "en"))
    r = requests.get(BASE + path, params=params, headers={"Numista-API-Key": key}, timeout=20)
    if r.status_code == 401:
        raise RuntimeError("Numista rejected the API key")
    r.raise_for_status()
    return r.json()


def status(cfg: dict) -> dict:
    if not cfg["numista"].get("api_key"):
        return {"ok": False, "msg": "No Numista key (add it to config.toml)"}
    try:
        _get(cfg, "/types", q="florin", count=1)
        return {"ok": True, "msg": "Numista connected"}
    except Exception as e:
        return {"ok": False, "msg": f"Numista: {e}"}


def search(cfg: dict, q: str, kind: str, count: int = 10) -> list[dict]:
    cat = "banknote" if kind == "note" else "coin"
    data = _get(cfg, "/types", q=q, category=cat, count=count)
    out = []
    for t in data.get("types", []):
        out.append({
            "id": t.get("id"),
            "title": t.get("title", ""),
            "issuer": (t.get("issuer") or {}).get("name", ""),
            "min_year": t.get("min_year"), "max_year": t.get("max_year"),
            "obverse": t.get("obverse_thumbnail", ""), "reverse": t.get("reverse_thumbnail", ""),
        })
    return out


def candidates(cfg: dict, clues: dict, kind: str) -> list[dict]:
    """Run the AI's search strings (plus a composed one), merge, rank by year match."""
    queries = [q for q in clues.get("search_queries", []) if isinstance(q, str) and q.strip()]
    composed = " ".join(x for x in [clues.get("country", ""), clues.get("denomination", "")] if x)
    if composed:
        queries.append(composed)
    seen, merged = set(), []
    for q in queries[:4]:
        try:
            for c in search(cfg, q, kind):
                if c["id"] not in seen:
                    seen.add(c["id"]); merged.append(c)
        except requests.RequestException:
            continue
    year = re.search(r"\d{3,4}", str(clues.get("year", "")))
    if year:
        y = int(year.group(0))
        def fits(c):
            return (c["min_year"] or -9999) <= y <= (c["max_year"] or 9999)
        merged.sort(key=lambda c: (not fits(c)))
    return merged[:8]


def _text(v) -> str:
    if isinstance(v, dict):
        v = v.get("text") or v.get("description") or ""
    return re.sub(r"<[^>]+>", " ", str(v or "")).strip()


def get_type(cfg: dict, type_id: int | str) -> dict:
    return _get(cfg, f"/types/{type_id}")


def fields_from_type(t: dict, kind: str) -> dict:
    """Map a Numista type to our item fields."""
    years = ""
    if t.get("min_year"):
        years = str(t["min_year"]) if t.get("min_year") == t.get("max_year") or not t.get("max_year") else f"{t['min_year']}-{t['max_year']}"
    rulers = ", ".join(r.get("name", "") for r in (t.get("ruler") or []) if isinstance(r, dict))
    refs = t.get("references") or []
    cat = ", ".join(f"{(r.get('catalogue') or {}).get('code', '')}# {r.get('number', '')}".strip() for r in refs[:2] if isinstance(r, dict))
    url = t.get("url") or (f"https://en.numista.com/catalogue/{'note' if kind == 'note' else 'pieces'}{t.get('id')}.html")
    size = t.get("size")
    f = {
        "name": (t.get("value") or {}).get("text") or t.get("title", ""),
        "country": (t.get("issuer") or {}).get("name", ""),
        "denom": (t.get("value") or {}).get("text", ""),
        "comp": _text(t.get("composition")),
        "weight": t.get("weight") or "",
        "thickness": t.get("thickness") or "",
        "edge": _text(t.get("edge")),
        "issuer": rulers,
        "catalogue": cat,
        "numista_id": str(t.get("id", "")),
        "numista_url": url,
        "year_range": years,
    }
    if kind == "note":
        if size and t.get("size2"):
            f["size"] = f"{size} × {t['size2']} mm"
    else:
        f["diam"] = size or ""
    return f


def render_hints(t: dict) -> dict:
    """Suggest 3D look settings from catalogue data."""
    hints = {}
    o = (t.get("orientation") or "").lower()
    if o in ("coin", "medal"):
        hints["align"] = o
    comp = _text(t.get("composition")).lower()
    for key, words in [("bimetal", ["bimetal"]), ("gold", ["gold"]), ("silver", ["silver"]),
                       ("cupronickel", ["nickel", "cupronickel", "copper-nickel"]), ("brass", ["brass", "aluminium-bronze", "nordic gold"]),
                       ("aluminium", ["alumin"]), ("bronze", ["bronze", "copper", "zinc"])]:
        if any(w in comp for w in words):
            hints["metal"] = key
            break
    edge = _text(t.get("edge")).lower()
    if "lettered" in edge or "inscription" in edge:
        hints["edge"] = "lettered"
    elif "segment" in edge or "interrupted" in edge:
        hints["edge"] = "segmented"
    elif "reeded" in edge or "milled" in edge:
        hints["edge"] = "reeded"
    elif "plain" in edge or "smooth" in edge:
        hints["edge"] = "plain"
    try:
        if t.get("thickness") and t.get("size"):
            hints["thick"] = round(2 * float(t["thickness"]) / float(t["size"]), 4)
        if t.get("thickness"):
            hints["thickMm"] = round(min(5.0, float(t["thickness"])), 2)
    except (TypeError, ValueError):
        pass
    return hints


def source_text(t: dict) -> str:
    parts = [f"Numista catalogue entry: {t.get('title', '')}"]
    if t.get("min_year"):
        parts.append(f"Years this type was made: {t['min_year']}" + (f"-{t['max_year']}" if t.get("max_year") else ""))
    if t.get("composition"):
        parts.append(f"Composition: {_text(t['composition'])}")
    for label, key in [("Obverse", "obverse"), ("Reverse", "reverse"), ("Edge", "edge")]:
        side = t.get(key) or {}
        lettering = re.sub(r"\b(1[0-9]{3}|20[0-9]{2})\b", "[year]", _text(side.get("lettering")))  # example year, not this coin's
        bits = [_text(side.get("description")), lettering and f"inscription: {lettering}"]
        bits = [b for b in bits if b]
        if bits:
            parts.append(f"{label}: " + " / ".join(bits))
    for k in ("comments", "series", "commemorated_topic"):
        if t.get(k):
            parts.append(_text(t[k]))
    return "\n".join(parts)
