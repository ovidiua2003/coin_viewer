"""Gather background text (Numista + Wikipedia) and have the local AI draft a museum label."""
from __future__ import annotations

import requests

from . import ai, numista

UA = {"User-Agent": "CoinViewer-admin/1.0 (personal coin collection catalogue)"}


def wiki_search(q: str, lang: str = "en", n: int = 2) -> list[dict]:
    api = f"https://{lang}.wikipedia.org/w/api.php"
    r = requests.get(api, params={"action": "query", "list": "search", "srsearch": q, "srlimit": n, "format": "json"}, headers=UA, timeout=15)
    r.raise_for_status()
    titles = [h["title"] for h in r.json().get("query", {}).get("search", [])]
    if not titles:
        return []
    r = requests.get(api, params={"action": "query", "prop": "extracts", "explaintext": 1, "exchars": 3500,
                                  "titles": "|".join(titles), "format": "json"}, headers=UA, timeout=15)
    r.raise_for_status()
    out = []
    for p in r.json().get("query", {}).get("pages", {}).values():
        if p.get("extract"):
            title = p["title"]
            out.append({"title": f"Wikipedia: {title}", "url": f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}", "text": p["extract"]})
    return out


def draft(cfg: dict, item: dict) -> dict:
    f, kind = item["fields"], item["kind"]
    sources, texts = [], []
    if f.get("numista_id") and cfg["numista"].get("api_key"):
        try:
            t = numista.get_type(cfg, f["numista_id"])
            texts.append(numista.source_text(t))
            sources.append({"title": "Numista catalogue", "url": f.get("numista_url", "")})
        except Exception:
            pass
    lang = cfg["site"].get("language", "en")
    noun = "banknote" if kind == "note" else "coin"
    queries = [f"{f.get('country', '')} {f.get('denom', '')} {noun}".strip(), f"{f.get('country', '')} currency history {f.get('year', '')}".strip()]
    seen = set()
    for q in queries:
        if len(q) < 6:
            continue
        try:
            for w in wiki_search(q, lang):
                if w["url"] in seen:
                    continue
                seen.add(w["url"]); texts.append(f"{w['title']}\n{w['text']}"); sources.append({"title": w["title"], "url": w["url"]})
        except requests.RequestException:
            continue
    if not texts:
        raise RuntimeError("No background sources found. Fill in country and denomination (or pick a Numista match) first.")
    facts = "\n".join(f"{k}: {v}" for k, v in [("Name", f.get("name")), ("Country", f.get("country")), ("Year", f.get("year")),
                                               ("Denomination", f.get("denom")), ("Material", f.get("comp")), ("Ruler/issuer", f.get("issuer"))] if v)
    paragraphs = ai.write_history(cfg, kind, facts, "\n\n---\n\n".join(texts))
    if not paragraphs:
        raise RuntimeError("The AI returned no text. Try again, or a larger text model.")
    return {"paragraphs": paragraphs, "sources": sources}
