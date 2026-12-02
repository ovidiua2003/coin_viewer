"""Gather background text (Numista + Wikipedia) and have the local AI draft a museum label.

Safeguards against the AI mixing up different coins of the same name:
- the object's own facts are given separately and marked as certain;
- sources are labelled by trust: the Numista entry describes this exact type, Wikipedia is background;
- catalogue inscriptions have their example years masked, so they are not taken as this coin's year;
- Wikipedia list pages are skipped, and at most two background pages are used;
- a second AI pass fact-checks the draft, and any year in the final text that no source or fact
  mentions is flagged for you to check.
"""
from __future__ import annotations

import re

import requests

from . import ai, numista

UA = {"User-Agent": "CoinViewer-admin/1.0 (personal coin collection catalogue)"}
YEAR = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def wiki_search(q: str, lang: str = "en", n: int = 4) -> list[dict]:
    api = f"https://{lang}.wikipedia.org/w/api.php"
    r = requests.get(api, params={"action": "query", "list": "search", "srsearch": q, "srlimit": n, "format": "json"}, headers=UA, timeout=15)
    r.raise_for_status()
    titles = [h["title"] for h in r.json().get("query", {}).get("search", [])
              if not h["title"].lower().startswith(("list of", "lists of"))]
    if not titles:
        return []
    r = requests.get(api, params={"action": "query", "prop": "extracts", "explaintext": 1, "exchars": 3000,
                                  "titles": "|".join(titles), "format": "json"}, headers=UA, timeout=15)
    r.raise_for_status()
    pages = {p["title"]: p.get("extract", "") for p in r.json().get("query", {}).get("pages", {}).values()}
    out = []
    for title in titles:  # keep search ranking
        if pages.get(title):
            out.append({"title": f"Wikipedia: {title}", "url": f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}", "text": pages[title]})
    return out


def _relevant(page: dict, f: dict) -> bool:
    """Keep a background page only if it is about this denomination or this country's currency."""
    title, text = page["title"].lower(), page["text"].lower()
    words = [w for w in re.findall(r"[a-zà-ž]{3,}", (f.get("denom") or "").lower())]
    country = (f.get("country") or "").lower()
    return any(w in title for w in words) or (country and country in title) or (bool(words) and all(w in text[:1500] for w in words))


def draft(cfg: dict, item: dict) -> dict:
    f, kind = item["fields"], item["kind"]
    noun = "banknote" if kind == "note" else "coin"
    sources, blocks = [], []
    type_years = ""

    if f.get("numista_id") and cfg["numista"].get("api_key"):
        try:
            t = numista.get_type(cfg, f["numista_id"])
            if t.get("min_year"):
                type_years = f"{t['min_year']}" + (f"–{t['max_year']}" if t.get("max_year") and t["max_year"] != t["min_year"] else "")
            blocks.append("[SOURCE A: catalogue entry for exactly this type. Most reliable.]\n" + numista.source_text(t))
            sources.append({"title": "Numista catalogue", "url": f.get("numista_url", "")})
        except Exception:
            pass

    lang = cfg["site"].get("language", "en")
    queries = [f"{f.get('denom', '')} {f.get('country', '')} {noun}", f"{f.get('country', '')} {f.get('denom', '')} currency"]
    seen, wiki = set(), []
    for q in queries:
        if len(q.strip()) < 6:
            continue
        try:
            for w in wiki_search(q.strip(), lang):
                if w["url"] not in seen and _relevant(w, f):
                    seen.add(w["url"]); wiki.append(w)
        except requests.RequestException:
            continue
    for n, w in enumerate(wiki[:2]):
        blocks.append(f"[SOURCE {'BC'[n]}: {w['title']}. Background only: may also describe OTHER issues with the same name; "
                      f"use only what applies to a {f.get('year') or ''} {f.get('comp') or ''} {noun}.]\n{w['text']}")
        sources.append({"title": w["title"], "url": w["url"]})

    if not blocks:
        raise RuntimeError("No background sources found. Pick a Numista match (best) or fill in country and denomination first.")

    facts = "\n".join(f"- {k}: {v}" for k, v in [
        ("Name", f.get("name")), ("Country / issuer", f.get("country")),
        ("Year on this object", f.get("year")), ("This type was made in", type_years),
        ("Denomination", f.get("denom")), ("Material", f.get("comp")),
        ("Diameter", f.get("diam") and f"{f['diam']} mm"), ("Weight", f.get("weight") and f"{f['weight']} g"),
        ("Edge", f.get("edge")), ("Ruler / issuing authority", f.get("issuer")), ("Size", f.get("size")),
    ] if v)
    src_text = "\n\n".join(blocks)
    paragraphs, removed = ai.write_history(cfg, kind, facts, src_text)
    if not paragraphs:
        raise RuntimeError("The AI returned no text. Try again, or set a larger text model in config.toml.")

    # Flag years that neither the facts nor any source mention.
    known = set(YEAR.findall(facts + "\n" + src_text))
    if f.get("year"):
        known.update(YEAR.findall(str(f["year"])))
    unknown = sorted({y for p in paragraphs for y in YEAR.findall(p)} - known)
    check = [f"The year {y} is not in any source. Check it or remove it." for y in unknown]
    check += [f"Fact check changed: {r}" for r in removed[:5]]
    return {"paragraphs": paragraphs, "sources": sources, "check": check}
